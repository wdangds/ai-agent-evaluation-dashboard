"""One explorer template preserves distinct scopes and unknown validation evidence."""

import csv
import gzip
import io
import json
from copy import deepcopy
from pathlib import Path

import pytest

from src.app import comparison_csv, create_app
from src.dashboard.data import summary
from src.dashboard.datasets import dataset_profile, merge_snapshot
from src.dashboard.profiles import discovery_profile, explorer_units
from src.dashboard.views import comparison_figure, comparison_table, profile_details
from src.datasets.preview_metrics import profile_rows
from tests.test_dashboard import encoded, post_callback
from tests.test_dataset_explorer import snapshots


def discovered(status="full_profiled", *, complete=True, metrics=True):
    snapshot, catalog = snapshots()
    row = catalog["records"][0]
    measurements = profile_rows(
        [{"query": "hello"}, {"query": "hello"}, {"other": "unknown input"}]
    )
    if status.startswith("full_") or status == "error":
        measurements["rows_scanned"] = measurements.pop("sample_rows")
        measurements["parse_errors"] = measurements.pop("parse_errors_in_prefix")
    preview = {
        **row,
        "status": status,
        "coverage": "all_rows_all_supported_manifest_files"
        if complete
        else "full_manifest_attempt",
        "complete_scan": complete,
        "metrics": measurements if metrics else None,
        "files": [],
        "manifest_file_count": 1,
    }
    if status in {"sample_profiled", "schema_preview"}:
        preview["coverage"] = "bounded_nonrandom_preview"
        preview["complete_scan"] = None
    catalog["dataset_previews"] = {"state": "ready", "records": [preview]}
    return merge_snapshot(snapshot, catalog), row["entry_id"]


def test_generic_metrics_do_not_become_schema_or_gold_validation_and_use_recognized_denominator():
    snapshot, selected = discovered()
    original = deepcopy(snapshot)
    unit = explorer_units(snapshot, selected)[0]
    assert unit["metrics"]["rows_seen"] == 3
    assert unit["metrics"]["duplicate_input_denominator"] == 2
    assert "valid_rows" not in unit["metrics"] and "reference_coverage" not in unit["metrics"]
    figure = comparison_figure([unit], "duplicates")
    assert dict(zip(figure.data[0].x, figure.data[0].y))["50–<55%"] == 1
    text = encoded(profile_details(snapshot, unit["unit_key"]))
    assert "Not measured" in text and "task-specific schema" in text
    row = list(csv.DictReader(io.StringIO(comparison_csv([unit]))))[0]
    assert row["invalid_rows"] == row["reference_coverage"] == ""
    assert row["profile_kind"] == "generic_discovery"
    assert row["duplicate_input_denominator"] == "2"
    assert row["measurement_scope"] == "Full supported-file manifest"
    assert summary(snapshot) == summary(original)
    assert snapshot == original
    assert any(u["catalog_entry_id"] == selected for u in explorer_units(snapshot))


@pytest.mark.parametrize(
    "status,complete,metrics,scope",
    [
        ("full_profiled", True, True, "Full supported-file manifest"),
        ("full_profiled_with_findings", True, True, "Full supported-file manifest"),
        ("error", False, True, "Partial supported-file manifest"),
        ("sample_profiled", False, True, "Nonrandom content sample"),
        ("schema_preview", False, False, "Metadata only"),
        ("deferred", False, False, "Partial supported-file manifest"),
    ],
)
def test_all_evidence_states_share_bfcl_sections_without_promoting_coverage(
    status, complete, metrics, scope
):
    snapshot, selected = discovered(status, complete=complete, metrics=metrics)
    unit = explorer_units(snapshot, selected)[0]
    text = encoded(profile_details(snapshot, unit["unit_key"]))
    assert scope in text
    for heading in (
        "Provenance",
        "Validation findings",
        "Reference coverage",
        "Measured distributions",
    ):
        assert heading in text
        assert heading in encoded(profile_details(snapshot, "simple"))
    assert "No structural or schema issues reported" not in text
    assert explorer_units(snapshot, selected, status="validated") == []
    if not metrics:
        assert unit["metrics"]["rows_seen"] is None
        assert not comparison_figure([unit], "rows").data


def test_metadata_only_and_new_revision_have_pending_profiles_not_inherited_measurements():
    snapshot, selected = discovered()
    row = deepcopy(next(r for r in snapshot["dataset_records"] if r["entry_id"] == selected))
    row.pop("content_preview")
    row.update(
        entry_id="new", revision="new-revision", structure_status="Metadata only · unverified"
    )
    snapshot["dataset_records"].append(row)
    unit = explorer_units(snapshot, "new")[0]
    assert unit["metrics"]["rows_seen"] is None
    assert unit["profile_id"] is None
    assert unit["coverage"] == "Metadata only · measurements pending"
    assert "a zero is an observed count" in encoded(profile_details(snapshot, unit["unit_key"]))
    assert not comparison_figure([unit], "duplicates").data


def test_real_dash_callbacks_select_and_export_generic_evidence():
    snapshot, selected = discovered("sample_profiled", complete=False)
    app = create_app()
    result = post_callback(
        app, "dataset-filter", [snapshot, selected, "all", "all", "rows", "rows"], ["simple"]
    )
    key = result["profile-choice"]["value"]
    assert key == "discovery:" + selected
    figure = result["comparison-chart"]["figure"]
    assert figure["layout"]["meta"]["profiles"] == len(explorer_units(snapshot))
    sample = next(t for t in figure["data"] if t["name"] == "Nonrandom content sample")
    assert dict(zip(sample["x"], sample["y"]))[">0–<10"] == 1
    text = encoded(post_callback(app, "profile-choice", [snapshot, key]))
    assert "Measured distributions" in text and "Nonrandom content sample" in text
    exported = post_callback(app, "download", [1], [snapshot, selected, "all", "all", "rows"])
    row = list(csv.DictReader(io.StringIO(exported["csv-download"]["data"]["content"])))[0]
    assert row["rows_seen"] == "3" and row["reference_kind"] == "unverified"


def test_every_shipped_dataset_renders_offline_in_the_shared_template():
    path = Path("data/sample/dashboard_snapshot.json.gz")
    sections = json.loads(gzip.decompress(path.read_bytes()))["sections"]
    snapshot = merge_snapshot(sections["snapshot"]["value"], sections["catalog"]["value"])
    before = summary(snapshot)
    for row in snapshot["dataset_records"]:
        assert "dataset-profile-card" in encoded(dataset_profile(snapshot, row["entry_id"]))
        units = explorer_units(snapshot, row["entry_id"])
        assert units
        for unit in units:
            text = encoded(profile_details(snapshot, unit["unit_key"]))
            assert all(
                h in text for h in ("Provenance", "Reference coverage", "Measured distributions")
            )
        encoded(comparison_table(units))
        for metric in ("rows", "tokens", "duplicates"):
            comparison_figure(units, metric).to_json()
        comparison_csv(units)
    assert summary(snapshot) == before


def test_no_recognized_inputs_does_not_display_zero_duplicate_rate():
    snapshot, selected = discovered()
    row = next(r for r in snapshot["dataset_records"] if r["entry_id"] == selected)
    row["content_preview"]["metrics"].update(
        recognized_input_rows=0, duplicate_initial_input_rows=None
    )
    profile = discovery_profile(row)
    assert not comparison_figure([profile], "duplicates").data
