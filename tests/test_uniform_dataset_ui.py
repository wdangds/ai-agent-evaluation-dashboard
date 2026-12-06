"""No publisher or reviewed dataset bypasses the shared explorer presentation."""

import csv
import gzip
import io
import json
from copy import deepcopy
from pathlib import Path

from src.app import comparison_csv, create_app
from src.dashboard.collections import publisher_collections
from src.dashboard.datasets import catalog_data, dataset_profile, merge_snapshot
from src.dashboard.profiles import discovery_profile, explorer_units, profile_facts
from src.dashboard.views import comparison_figure, comparison_value, profile_details
from tests.test_dashboard import encoded, post_callback, unit
from tests.test_dataset_profile_template import discovered


def saved():
    sections = json.loads(
        gzip.decompress(Path("data/sample/dashboard_snapshot.json.gz").read_bytes())
    )["sections"]
    return merge_snapshot(sections["snapshot"]["value"], sections["catalog"]["value"])


def headings(component, tag):
    if not hasattr(component, "to_plotly_json"):
        return []
    node = component.to_plotly_json()
    children = node["props"].get("children", [])
    if node["type"] == tag:
        return [children]
    return [
        heading
        for child in (children if isinstance(children, list) else [children])
        for heading in headings(child, tag)
    ]


def test_every_publisher_including_single_dataset_uses_identical_collection_sections():
    snapshot = saved()
    data, options, _ = catalog_data(snapshot)
    groups = publisher_collections(snapshot)
    assert len(data) == len({r["repository"] for r in snapshot["dataset_records"]})
    assert all(not r["id"].startswith("publisher:") for r in data)
    expected = None
    for group in groups:
        current = headings(dataset_profile(snapshot, group["group_id"]), "H3")
        expected = current if expected is None else expected
        assert current == expected
    assert {"publisher:hugging-face:team-ace", "publisher:hugging-face:glaiveai"} <= {
        r["value"] for r in options
    }
    assert len(options) == 1 + len(groups) + len(snapshot["dataset_records"])
    assert options[0]["label"] == "All Datasets"


def test_all_profiles_share_sections_without_losing_stored_evidence():
    snapshot = saved()
    original = deepcopy(snapshot)
    expected = None
    for profile in explorer_units(snapshot):
        current = headings(profile_details(snapshot, profile["unit_key"]), "H4")
        expected = current if expected is None else expected
        assert current == expected
        facts = profile_facts(snapshot, profile)
        assert facts["rows"] == profile["metrics"].get("rows_seen")
        assert facts["distributions"] == profile["metrics"].get("distributions", {})
        assert facts["reference_coverage"] == profile["metrics"].get("reference_coverage")
        assert "Training collection" not in encoded(profile_details(snapshot, profile["unit_key"]))
    assert snapshot == original


def test_all_catalog_callback_and_csv_include_more_than_the_legacy_bundle():
    snapshot = saved()
    profiles = explorer_units(snapshot)
    assert {u["member_repository"] for u in profiles} == {
        r["repository"] for r in snapshot["dataset_records"]
    }
    app = create_app()
    result = post_callback(
        app, "dataset-filter", [snapshot, "all", "all", "all", "rows", "tokens"], [None]
    )
    assert len(result["profile-choice"]["options"]) == len(profiles)
    figure = result["comparison-chart"]["figure"]
    measured = sum(comparison_value(p, "tokens") is not None for p in profiles)
    assert sum(sum(trace["y"]) for trace in figure["data"]) == measured
    assert figure["layout"]["meta"]["profiles"] == len(profiles)
    assert len(result["comparison"]["children"]["props"]["data"]) == len(profiles)
    assert result["comparison"]["children"]["props"]["page_size"] == 15
    rows = list(csv.DictReader(io.StringIO(comparison_csv(profiles))))
    assert len(rows) == len(profiles)
    assert {r["member_repository"] for r in rows} == {u["member_repository"] for u in profiles}
    assert all(
        trace["marker"]["color"] in {"#222", "#666", "#999", "#ccc"}
        for trace in result["comparison-chart"]["figure"]["data"]
    )


def test_distribution_counts_every_measurement_after_unmeasured_prefix():
    profiles = [unit(str(i), "source", 1, tokens=None if i < 30 else i) for i in range(55)]
    figure = comparison_figure(profiles, "tokens")
    assert sum(sum(trace.y) for trace in figure.data) == 25
    assert figure.layout.meta["measured_profiles"] == 25
    assert figure.layout.meta["missing_profiles"] == 30
    assert dict(zip(figure.data[0].x, figure.data[0].y))["10–<100"] == 25


def test_overview_ignores_table_filters_and_does_not_count_historical_versions():
    snapshot = saved()
    original = deepcopy(snapshot)
    app = create_app()
    all_data = post_callback(
        app, "dataset-filter", [snapshot, "all", "all", "all", "rows", "rows"], [None]
    )
    selected = snapshot["dataset_records"][0]["entry_id"]
    filtered = post_callback(
        app,
        "dataset-filter",
        [snapshot, selected, "training", "error", "duplicates", "rows"],
        [None],
    )
    assert all_data["comparison-chart"] == filtered["comparison-chart"]
    assert all_data["distribution-summary"] == filtered["distribution-summary"]
    meta = all_data["comparison-chart"]["figure"]["layout"]["meta"]
    assert meta["datasets"] == len({r["repository"] for r in snapshot["dataset_records"]})
    assert meta["datasets"] < len(snapshot["dataset_records"])
    assert "No matching profiles" in encoded(filtered["comparison"])
    assert snapshot == original


def test_rate_distribution_preserves_zero_boundaries_and_unknown_denominators():
    profiles = [unit(str(i), "source", 100) for i in range(6)]
    for profile, repeats in zip(profiles, [0, 1, 5, 95, 100, None], strict=True):
        profile["metrics"]["duplicate_initial_input_rows"] = repeats
    figure = comparison_figure(profiles, "duplicates")
    counts = dict(zip(figure.data[0].x, figure.data[0].y))
    assert counts["0%"] == counts[">0–<5%"] == counts["5–<10%"] == 1
    assert counts["95–100%"] == 2
    assert sum(counts.values()) == 5
    assert figure.layout.meta["missing_profiles"] == 1
    profiles[0]["metrics"]["rows_seen"] = 0
    assert comparison_figure(profiles, "duplicates").layout.meta["missing_profiles"] == 2


def test_truncated_file_inventory_never_becomes_a_full_scan_count():
    snapshot, selected = discovered()
    row = next(r for r in snapshot["dataset_records"] if r["entry_id"] == selected)
    row["content_preview"].update(
        files=[{"entire_file_scanned": True}] * 50, file_outcome_count=200, scanned_file_count=180
    )
    assert profile_facts(snapshot, discovery_profile(row))["scanned_files"] == 180
    row["content_preview"].pop("scanned_file_count")
    assert profile_facts(snapshot, discovery_profile(row))["scanned_files"] is None
