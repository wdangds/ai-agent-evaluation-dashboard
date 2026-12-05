"""Readable profiles preserve exact-version evidence across discovery and file browsing."""

import json
from copy import deepcopy
from datetime import UTC, datetime
from types import SimpleNamespace

from src.app import create_app
from src.catalog.dataset_metadata import dataset_metadata
from src.catalog.discovery import curated_entries, dataset_record, entry
from src.dashboard.data import filtered_units
from src.dashboard.datasets import catalog_data, dataset_profile, identity, merge_snapshot
from tests.test_dashboard import encoded, post_callback, unit

OLD, NEW = "a" * 40, "b" * 40


def snapshots():
    pin = next(r for r in curated_entries() if r.get("profile_source_key") == "bfcl_github_v4")
    verified = unit("simple", "bfcl", 25)
    verified["spec"].update(source_key="bfcl_github_v4", revision=pin["revision"])
    training = unit("training", "toolace", 50, training=True)
    training_pin = next(r for r in curated_entries() if r.get("profile_source_key") == "toolace")
    training["spec"].update(revision=training_pin["revision"])
    records = [
        entry(
            "dataset",
            "first/AAA",
            NEW,
            origin="search",
            description_reported="A dataset for tool selection.",
            languages_reported=["en"],
            tasks_reported=["text-generation"],
            evaluation_status="not_evaluated",
            completed_counterparts=0,
        ),
        {**pin, "evaluation_status": "evaluated", "completed_counterparts": 1},
        entry(
            "dataset",
            pin["repository"],
            NEW,
            origin="head",
            evaluation_status="not_evaluated",
            completed_counterparts=0,
        ),
        entry(
            "dataset",
            "gorilla-llm/Berkeley-Function-Calling-Leaderboard",
            pin["revision"],
            origin="search",
            evaluation_status="not_evaluated",
            completed_counterparts=0,
        ),
        {**training_pin, "evaluation_status": "not_evaluated", "completed_counterparts": 0},
    ]
    snapshot = {"state": "ready", "units": [verified, training]}
    catalog = {"state": "ready", "records": records, "coverage": []}
    return snapshot, catalog


def test_verified_first_exact_revision_no_mirror_or_head_leakage_and_no_mutation():
    snapshot, catalog = snapshots()
    originals = deepcopy((snapshot, catalog))
    merged = merge_snapshot(snapshot, catalog)
    rows = merged["dataset_records"]
    assert rows[0]["structure_status"] == "Structure validated"
    assert rows[1]["structure_status"] == "Profiled · findings to review"
    assert all(r["selected_file_count"] == 0 for r in rows[2:])
    assert filtered_units(merged, rows[0]["entry_id"])[0]["unit_key"] == "simple"
    assert all(filtered_units(merged, r["entry_id"]) == [] for r in rows[2:])
    assert (snapshot, catalog) == originals


def test_unverified_profile_is_readable_and_unknowns_do_not_become_measured_values():
    merged = merge_snapshot(*snapshots())
    row = next(r for r in merged["dataset_records"] if r["repository"] == "first/AAA")
    text = encoded(dataset_profile(merged, row["entry_id"]))
    for phrase in (
        "A dataset for tool selection.",
        "English",
        "Text generation",
        "Not reported",
        "unverified",
        "Unavailable measurements remain unknown",
        "0 model versions",
    ):
        assert phrase in text
    assert "25 rows" not in text
    assert "<script>" not in text


def test_current_profile_shows_measured_counts_but_not_benchmark_approval():
    merged = merge_snapshot(*snapshots())
    row = merged["dataset_records"][0]
    text = encoded(dataset_profile(merged, row["entry_id"]))
    from src.dashboard.dataset_evidence import explorer_units
    from src.dashboard.dataset_profile_facts import profile_facts

    assert profile_facts(merged, explorer_units(merged, row["entry_id"])[0])["rows"] == 25
    assert "do not establish evaluation approval" in text
    assert "1 model version has" in text
    assert row["revision"] in text


def test_catalog_failure_keeps_file_profiles_and_missing_score_evidence_explicit():
    snapshot, _ = snapshots()
    merged = merge_snapshot(snapshot, {"state": "unavailable"})
    data, options, note = catalog_data(merged)
    assert len(data) == 2 and len(options) == 5
    assert "unavailable" in note
    text = encoded(dataset_profile(merged, data[0]["id"]))
    assert "Evaluated model versions" in text
    assert "—" in text or "\\u2014" in text
    assert "0 model versions" not in text


def test_profile_click_uses_stable_row_id_after_client_sort_or_filter():
    merged = merge_snapshot(*snapshots())
    app = create_app()
    selected = merged["dataset_records"][-1]["entry_id"]
    response = post_callback(
        app, "dataset-catalog-table", [{"row": 0, "column": 1, "row_id": selected}], [merged]
    )
    assert response["dataset-filter"]["value"] == selected
    key, config = next(
        (k, v)
        for k, v in app.callback_map.items()
        if any(
            o.component_id == "dataset-profile"
            for o in (v["output"] if isinstance(v["output"], list) else [v["output"]])
        )
    )
    response = app.server.test_client().post(
        "/_dash-update-component",
        json={
            "output": key,
            "outputs": [o.to_dict() for o in config["output"]],
            "inputs": [
                dict(spec, value=value)
                for spec, value in zip(config["inputs"], [selected, merged], strict=True)
            ],
            "state": [],
            "changedPropIds": ["dataset-filter.value"],
        },
    )
    assert response.status_code == 200
    result = response.get_json()["response"]
    assert result["file-evidence"]["style"]["display"] == "block"
    assert "Metadata only" in json.dumps(result["dataset-profile"])


def test_publisher_metadata_is_bounded_plain_text_and_split_counts_are_not_summed():
    info = SimpleNamespace(
        id="test/data",
        sha=OLD,
        last_modified=datetime(2026, 12, 4, tzinfo=UTC),
        gated=False,
        card_data={
            "pretty_name": "Tool data",
            "description": "# About\n**Tool** [calls](https://example.org).\n```python\nsecret_code\n```",
            "language": ["en", "zh"],
            "task_categories": "text-generation",
            "dataset_info": [
                {
                    "config_name": "a",
                    "splits": [{"name": "train", "num_examples": 10}],
                    "features": [{"name": "tools"}],
                },
                {"config_name": "b", "splits": [{"name": "train", "num_examples": 10}]},
            ],
        },
    )
    metadata = dataset_metadata(info)
    assert metadata["description_reported"] == "About Tool calls."
    assert metadata["tasks_reported"] == ["text-generation"]
    assert len(metadata["splits_reported"]) == 2 and "total_rows" not in metadata
    assert metadata["fields_reported"] == ["tools"]
    record = dataset_record(info, "search")
    assert record["revision"] == OLD and record["title_reported"] == "Tool data"
    info.description = "x" * 5000
    info.card_data = {}
    assert len(dataset_metadata(info)["description_reported"]) <= 1801


def test_identity_matches_catalog_identity():
    assert (
        identity("test/data", OLD) == entry("dataset", "test/data", OLD, origin="test")["entry_id"]
    )


def test_pinned_metadata_is_requested_by_revision_and_never_copied_from_head(tmp_path, monkeypatch):
    from src.catalog import discovery

    pin = entry("dataset", "test/data", OLD, origin="profile_pin")
    monkeypatch.setattr(discovery, "curated_entries", lambda: [pin])
    monkeypatch.setattr("src.models.discovery.collect_catalog", lambda *args: ([], [], []))
    calls = []

    class API:
        def list_datasets(self, **params):
            assert "description" in params["expand"]
            return []

        def dataset_info(self, repository, *, revision=None, **kwargs):
            calls.append(revision)
            return SimpleNamespace(
                id=repository,
                sha=revision or NEW,
                gated=False,
                card_data={"description": "Pinned description" if revision else "Head description"},
            )

    config = json.loads(discovery.CONFIG.read_text())
    path = tmp_path / "config.json"
    path.write_text(json.dumps(config))
    result = discovery.collect(path, api=API())
    assert result["status"] == "complete" and calls == [None, OLD]
    versions = {r["revision"]: r for r in result["records"]}
    assert versions[OLD]["description_reported"] == "Pinned description"
    assert versions[NEW]["description_reported"] == "Head description"


def test_malformed_optional_publisher_fields_do_not_break_catalog_refresh():
    info = SimpleNamespace(
        card_data={
            "dataset_info": {"splits": {"train": 10}, "features": "unknown"},
            "language": {"en": True},
        }
    )
    result = dataset_metadata(info)
    assert (
        result["splits_reported"] == result["fields_reported"] == result["languages_reported"] == []
    )
