"""Publisher collections preserve revision identities and compatible denominators."""

import gzip
import json
from copy import deepcopy
from pathlib import Path

import pytest

from src.app import create_app
from src.catalog.discovery import entry
from src.dashboard.collections import (
    analyze_collection,
    find_collection,
    publisher_collections,
    representatives,
)
from src.dashboard.datasets import catalog_data, dataset_profile, merge_snapshot
from src.dashboard.profiles import explorer_units
from src.dashboard.views import comparison_figure, profile_details
from tests.test_dashboard import encoded, post_callback, unit


def row(
    repository,
    revision="a",
    *,
    rows=None,
    recognized=None,
    repeats=None,
    status="full_profiled",
    complete=True,
):
    record = entry(
        "dataset",
        repository,
        revision * 40,
        origin="test",
        evaluation_status="not_evaluated",
        completed_counterparts=0,
    )
    if rows is not None:
        record["content_preview"] = {
            "status": status,
            "coverage": "all_rows_all_supported_manifest_files"
            if complete
            else "bounded_nonrandom_preview"
            if status == "sample_profiled"
            else "full_manifest_attempt",
            "complete_scan": complete,
            "metrics": {
                "rows_scanned" if status != "sample_profiled" else "sample_rows": rows,
                "recognized_input_rows": recognized,
                "duplicate_initial_input_rows": repeats,
                "initial_input_tokens": {
                    "n": recognized or 0,
                    "p95": 900 if revision == "b" else 100,
                },
            },
        }
    return record


def snapshot_with(*records):
    previews = [
        {
            "entry_id": r["entry_id"],
            "repository": r["repository"],
            "revision": r["revision"],
            **r["content_preview"],
        }
        for r in records
        if r.get("content_preview")
    ]
    snapshot = merge_snapshot(
        {"state": "ready", "units": []},
        {"state": "ready", "records": list(records), "dataset_previews": {"records": previews}},
    )
    return snapshot


def test_owner_grouping_is_provider_specific_and_catalog_has_one_row_per_owner():
    snapshot = snapshot_with(
        row("Team/data-a"), row("Team/data-b"), row("Other/data-a"), row("github:Team/repository")
    )
    groups = publisher_collections(snapshot)
    assert len(groups) == 3
    group = next(g for g in groups if g["owner"] == "Team" and g["provider"] == "Hugging Face")
    assert len(group["members"]) == 2
    data, options, note = catalog_data(snapshot)
    assert len(data) == 4
    assert sum(r["publisher"] == "Team" for r in data) == 3
    assert {r["entry_id"] for r in snapshot["dataset_records"]} <= {r["value"] for r in options}
    assert "4 datasets" in note and "4 recorded versions" in note
    assert find_collection(snapshot, group["group_id"]) == group


def test_one_revision_per_repository_prefers_evidence_and_never_adds_historical_rows_twice():
    old = row("Team/data", "a", rows=100, recognized=80, repeats=8)
    newer = row(
        "Team/data",
        "b",
        rows=50,
        recognized=50,
        repeats=1,
        status="sample_profiled",
        complete=False,
    )
    newer["last_seen_at"] = "2099-01-01"
    other = row("Team/other", rows=200, recognized=100, repeats=20)
    snapshot = snapshot_with(old, newer, other)
    original = deepcopy(snapshot)
    group = publisher_collections(snapshot)[0]
    assert {r["entry_id"] for r in representatives(group)} == {old["entry_id"], other["entry_id"]}
    analysis = analyze_collection(snapshot, group)
    assert analysis["repositories"] == 2 and analysis["versions"] == 3
    scope = analysis["scopes"][0]
    assert scope["rows"] == 300 and scope["eligible_inputs"] == 180
    assert scope["repeat_rate"] == pytest.approx(28 / 180)
    assert len(analysis["units"]) == 2
    assert snapshot == original
    assert len(explorer_units(snapshot, newer["entry_id"])) == 1


def test_full_sample_partial_and_unknown_measurements_are_not_pooled():
    snapshot = snapshot_with(
        row("Team/full", rows=100, recognized=80, repeats=8),
        row(
            "Team/sample",
            rows=10,
            recognized=5,
            repeats=1,
            status="sample_profiled",
            complete=False,
        ),
        row("Team/partial", rows=50, recognized=30, repeats=3, status="error", complete=False),
        row("Team/pending"),
    )
    analysis = analyze_collection(snapshot, publisher_collections(snapshot)[0])
    scopes = {b["scope"]: b for b in analysis["scopes"]}
    assert scopes["Full supported-file manifest"]["rows"] == 100
    assert scopes["Nonrandom content sample"]["rows"] == 10
    assert scopes["Partial supported-file manifest"]["rows"] == 50
    pending = scopes["Metadata only · measurements pending"]
    assert pending["rows"] is pending["repeat_rate"] is None
    assert pending["measured_profiles"] == 0
    figure = comparison_figure(analysis["units"], "tokens")
    assert len(figure.data) == 3
    assert "p95" not in analysis  # Quantiles stay in each member profile.


def test_reviewed_file_units_win_over_generic_scan_without_double_counting():
    snapshot = snapshot_with(
        row("Team/data", rows=100, recognized=80, repeats=8), row("Team/pending")
    )
    source = next(r for r in snapshot["dataset_records"] if r["repository"] == "Team/data")
    reviewed = unit("file-a", "canonical", 12)
    reviewed.update(catalog_entry_id=source["entry_id"])
    snapshot["units"] = [reviewed]
    source.update(selected_file_count=1, structure_status="Structure validated")
    analysis = analyze_collection(snapshot, publisher_collections(snapshot)[0])
    assert [u["unit_key"] for u in analysis["units"]].count("file-a") == 1
    measured = [s for s in analysis["scopes"] if s["rows"] is not None]
    assert measured[0]["rows"] == 12 and measured[0]["kind"] == "Reviewed files"
    assert len(explorer_units(snapshot, "all")) == 2
    assert sum(u["metrics"].get("rows_seen") or 0 for u in explorer_units(snapshot, "all")) == 12


def test_exact_version_scores_count_unique_models_without_marking_siblings_evaluated():
    records = [row("Team/a"), row("Team/b"), row("Team/c")]
    records[0]["completed_counterparts"] = records[1]["completed_counterparts"] = 1
    snapshot = snapshot_with(*records)
    snapshot["dataset_coverage"] = [
        {
            "dataset_id": r["repository"],
            "dataset_revision": r["revision"],
            "model_id": "Model/one",
            "model_revision": "model-pin",
            "complete": True,
            "accuracy": 0.5,
        }
        for r in records[:2]
    ] + [
        {
            "dataset_id": "Other/a",
            "dataset_revision": "a",
            "model_id": "Model/two",
            "model_revision": "pin",
            "complete": True,
            "accuracy": 1,
        }
    ]
    group = publisher_collections(snapshot)[0]
    analysis = analyze_collection(snapshot, group)
    assert analysis["complete_model_versions"] == 1 and analysis["evaluated_repositories"] == 2
    assert len(analysis["coverage"]) == 2
    assert records[2]["completed_counterparts"] == 0
    snapshot["dataset_records"][0]["completed_counterparts"] = None
    analysis = analyze_collection(snapshot, group)
    assert (
        analysis["complete_model_versions"] is None and analysis["evaluated_repositories"] is None
    )


def test_actual_callback_selects_collection_and_retains_exact_member_rows():
    snapshot = snapshot_with(
        row("Team/a", rows=100, recognized=80, repeats=8),
        row("Team/b", rows=200, recognized=100, repeats=20),
    )
    selected = publisher_collections(snapshot)[0]["group_id"]
    app = create_app()
    comparison = post_callback(app, "dataset-filter", [snapshot, selected], [None])
    assert len(comparison["profile-choice"]["options"]) == 2
    assert {o["value"] for o in comparison["profile-choice"]["options"]} == {
        r["entry_id"] for r in snapshot["dataset_records"]
    }
    units = explorer_units(snapshot, selected)
    assert {u["member_repository"] for u in units} == {"Team/a", "Team/b"}
    assert "Aggregate analysis" in encoded(dataset_profile(snapshot, selected))


def test_every_saved_collection_is_complete_and_renders_offline():
    sections = json.loads(
        gzip.decompress(Path("data/sample/dashboard_snapshot.json.gz").read_bytes())
    )["sections"]
    snapshot = merge_snapshot(sections["snapshot"]["value"], sections["catalog"]["value"])
    original = deepcopy(snapshot)
    groups = publisher_collections(snapshot)
    data, options, _ = catalog_data(snapshot)
    assert len(data) == len({r["repository"] for r in snapshot["dataset_records"]})
    assert sum(len(g["members"]) for g in groups) == len(snapshot["dataset_records"])
    assert len({r["value"] for r in options}) == len(options)
    assert "BFCL" in data[0]["name"] or "Function" in data[0]["name"]
    assert data[0]["structure"] == "Structure validated"
    for group in groups:
        analysis = analyze_collection(snapshot, group)
        assert (
            len({r["repository"] for r in analysis["representatives"]}) == analysis["repositories"]
        )
        if group["members"]:
            text = encoded(dataset_profile(snapshot, group["group_id"]))
            assert "Aggregate analysis" in text and "Evaluation coverage" in text
            for unit in analysis["units"]:
                assert "Provenance" in encoded(profile_details(snapshot, unit["unit_key"]))
            for metric in ("rows", "duplicates", "tokens"):
                comparison_figure(analysis["units"], metric).to_json()
    assert snapshot == original


def test_dataset_selection_limits_measurements_and_resets_cross_publisher_selection():
    snapshot = snapshot_with(row("Team/a", rows=100), row("Team/b"), row("Other/c", rows=200))
    groups = publisher_collections(snapshot)
    team = next(g for g in groups if g["owner"] == "Team")
    other = next(g for g in groups if g["owner"] == "Other")
    app = create_app()
    first = post_callback(app, "dataset-filter", [snapshot, team["group_id"]], [None])
    options = first["profile-choice"]["options"]
    assert {o["value"] for o in options} == {r["entry_id"] for r in team["members"]}
    selected = options[1]["value"]
    exact = post_callback(app, "dataset-filter", [snapshot, selected], [options[0]["value"]])
    assert exact["profile-choice"]["options"] == [options[1]]
    assert exact["profile-choice"]["value"] == selected
    # Even an unmeasured member has a selectable profile with explicit missing measurements.
    details = post_callback(app, "profile-choice", [snapshot, selected])
    assert "measurements pending" in encoded(details)
    table = exact["dataset-selected-summary"]["children"]["props"]["children"]
    assert table["props"]["id"] == "dataset-profile-summary"
    body = table["props"]["children"][1]
    assert body["type"] == "Tbody" and body["props"]["children"]["type"] == "Tr"
    moved = post_callback(app, "dataset-filter", [snapshot, other["group_id"]], [selected])
    assert len(moved["profile-choice"]["options"]) == 1
    assert moved["profile-choice"]["value"] == other["members"][0]["entry_id"]


def test_hierarchical_options_indent_children_below_their_publisher():
    snapshot = snapshot_with(row("Team/a"), row("Team/b"), row("Other/c"))
    _, options, _ = catalog_data(snapshot)
    current = None
    expected = {
        g["group_id"]: {r["entry_id"] for r in g["members"]}
        for g in publisher_collections(snapshot)
    }
    for option in options[1:]:
        if option["value"].startswith("publisher:"):
            current = option["value"]
        else:
            assert option["value"] in expected[current]
            assert option["label"].startswith("\u00a0\u00a0\u00a0↳ ")
