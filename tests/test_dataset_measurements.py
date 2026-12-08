"""Missing-value reasons reconcile to stored evidence without rewriting measurements."""

from collections import Counter
from copy import deepcopy

import pytest

from src.dashboard.profiles import discovery_profile
from src.datasets.measurements import measurement_availability, scan_diagnosis
from src.datasets.reporting import DatasetReport
from tests.test_dataset_groups import row


@pytest.mark.parametrize(
    "reason,category",
    [
        ("Gated source; anonymous full scan unavailable.", "access_restriction"),
        ("RepositoryNotFoundError", "source_unavailable"),
        ("No supported non-metadata data files in the complete pinned tree.", "unsupported_source"),
        ("unsupported_json_container", "unsupported_source"),
        ("dataset_size_limit", "resource_limit"),
        ("record_size_limit", "resource_limit"),
        ("IncompleteJSONError", "scan_failure"),
        ("UnicodeEncodeError", "scan_failure"),
        ("HTTPError", "source_error"),
        (None, "pending_review"),
    ],
)
def test_failure_classes_do_not_conflate_limits_access_and_parsing(reason, category):
    assert scan_diagnosis({"status": "error", "reason": reason})["category"] == category


def test_rows_and_zero_repeats_survive_failed_latest_attempt():
    record = row("Team/data", rows=50, recognized=30, repeats=0)
    record["content_preview"]["latest_attempt"] = {"status": "error", "reason": "HTTPError"}
    original = deepcopy(record)
    result = measurement_availability(discovery_profile(record))
    assert all(v["available"] for v in result.values())
    assert record == original


def test_no_recognized_inputs_requires_review_unless_documented_outside_scope():
    record = row("Team/data", rows=10, recognized=0)
    record["content_preview"]["metrics"]["initial_input_tokens"] = {"n": 0, "p95": None}
    result = measurement_availability(discovery_profile(record))
    assert result["rows"]["available"]
    assert result["tokens"]["category"] == result["duplicates"]["category"] == "unsupported_input"
    record["documentation_review"] = {"decision": "artifact_only"}
    assert (
        measurement_availability(discovery_profile(record))["tokens"]["category"]
        == "not_applicable"
    )


def test_schema_preview_uses_file_bound_not_a_generic_parent_reason():
    record = row("Team/data")
    record["content_preview"] = {
        "status": "schema_preview",
        "files": [{"reason": "parquet_row_group_memory_limit"}],
    }
    result = measurement_availability(discovery_profile(record))
    assert all(v["code"] == "parquet_row_group_memory_limit" for v in result.values())


def test_zero_rows_is_measured_but_zero_input_denominator_is_unavailable():
    record = row("Team/data", rows=0, recognized=0, repeats=0)
    result = measurement_availability(discovery_profile(record))
    assert result["rows"]["available"]
    assert not result["duplicates"]["available"]
    assert result["duplicates"]["category"] == "no_observations"


def test_success_label_without_metrics_does_not_claim_availability():
    record = row("Team/data")
    record["content_preview"] = {"status": "full_profiled"}
    result = measurement_availability(discovery_profile(record))
    assert all(not v["available"] and v["category"] == "not_measured" for v in result.values())


def test_token_skip_does_not_infer_length_limit_without_proof():
    record = row("Team/data", rows=1, recognized=1, repeats=0)
    metrics = record["content_preview"]["metrics"]
    metrics.update(initial_input_tokens={"n": 0, "p95": None}, token_measurement_skipped_rows=1)
    assert (
        measurement_availability(discovery_profile(record))["tokens"]["category"]
        == "token_measurement_skipped"
    )
    metrics["initial_input_characters"] = {"n": 1, "max": 2373434}
    result = measurement_availability(discovery_profile(record))
    assert result["tokens"]["code"] == "input_character_limit"
    assert result["duplicates"]["available"]


def test_entire_saved_inventory_reconciles_to_completeness_and_investigation():
    report = DatasetReport.from_file("tests/fixtures/dashboard_reviewed_2026_12_07.json.gz")
    original = deepcopy(report.input)
    missing = report.summary["missing_measurements"]
    total = Counter()
    for r in missing:
        total[r["metric"]] += r["profiles"]
    assert total == {"rows": 40, "tokens": 162, "duplicates": 161}
    rows = Counter()
    for r in missing:
        if r["metric"] == "rows":
            rows[r["category"]] += r["profiles"]
    assert rows == dict(
        access_restriction=16,
        source_unavailable=5,
        resource_limit=8,
        unsupported_source=10,
        pending_review=1,
    )
    assert (
        sum(
            r["profiles"]
            for r in missing
            if r["metric"] == "tokens" and r["category"] == "unsupported_input"
        )
        == 51
    )
    attempts = report.summary["scan_attempts"]
    assert len(attempts) == 312
    errors = Counter(a["code"] for a in attempts if a["status"] == "error")
    assert errors == dict(RepositoryNotFoundError=5, IncompleteJSONError=1, UnicodeEncodeError=1)
    files = report.files()
    assert b"Why measurements are unavailable" in files["DATASET_PROFILE_REPORT.md"]
    assert files["missing_measurements.csv"] and files["scan_attempts.csv"]
    assert report.input == original


def test_audit_coverage_never_turns_missing_denominators_into_passes_or_nonapplicability():
    from src.datasets.measurements import audit_checks

    legacy = {"audit_status": "complete", "counts": {"rows": 100, "tool_schema_checked_rows": 50}}
    checks = audit_checks(legacy)
    assert checks["duplicates"]["status"] == "unavailable"
    assert checks["references"]["eligible_rows"] is None
    assert checks["references"]["status"] == "unavailable"
    current = {
        "counts": {
            "rows": 20,
            "tool_definition_present_rows": 20,
            "call_reference_present_rows": 0,
            "reference_format_unsupported_rows": 20,
        }
    }
    assert audit_checks(current)["references"]["status"] == "unavailable"
    assert all(c["status"] == "not_measured" for c in audit_checks({}).values())
