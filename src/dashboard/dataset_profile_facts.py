"""One presentation schema for all stored dataset profiling methods."""

from src.dashboard.dataset_evidence import FULL_COVERAGE, duplicate_denominator

DISTRIBUTIONS = (
    "initial_input_characters",
    "conversation_characters",
    "tool_count",
    "message_count",
    "required_arguments_per_tool",
    "initial_input_tokens",
)
REFERENCE_KINDS = {
    "training_assistant_response": "Assistant-response presence",
    "upstream_gold_alternatives": "Linked upstream answer alternatives",
    "category_no_call_rule": "Explicit no-call reference rule",
}


def profile_facts(snapshot, unit):
    row = unit.get("discovery_row") or next(
        (
            r
            for r in snapshot.get("dataset_records", [])
            if r["entry_id"] == unit.get("catalog_entry_id")
        ),
        {},
    )
    preview = row.get("content_preview") or {}
    spec, metrics = unit["spec"], unit["metrics"]
    generic = "discovery_row" in unit
    observed = (preview.get("metrics") or {}) if generic else metrics
    full = preview.get("coverage") in FULL_COVERAGE
    all_files = preview.get("files", [])
    scanned_files = preview.get("scanned_file_count")
    if (
        scanned_files is None
        and "files" in preview
        and preview.get("file_outcome_count", len(all_files)) == len(all_files)
    ):
        scanned_files = sum(f.get("entire_file_scanned") is True for f in all_files)
    files = (
        preview.get("files", [])[:50]
        if generic
        else [
            {
                "path": spec.get("category", unit["unit_key"]),
                "url": spec.get("url"),
                "rows_scanned": metrics.get("rows_seen"),
                "status": unit.get("status"),
            }
        ]
    )
    return {
        "row": row,
        "method": "Generic file diagnostics" if generic else "Schema-specific file checks",
        "scope": unit.get("coverage"),
        "purpose": unit.get("purpose"),
        "revision": spec.get("revision"),
        "source_url": spec.get("url") or row.get("source_url"),
        "observed_at": preview.get("evidence_observed_at", row.get("preview_observed_at"))
        if generic
        else snapshot.get("completed_at"),
        "profile_id": unit.get("profile_id"),
        "run_id": preview.get("evidence_run_id", row.get("preview_run_id"))
        if generic
        else snapshot.get("run_id"),
        "input_sha256": unit.get("input_sha256"),
        "gold_sha256": unit.get("gold_sha256"),
        "manifest_sha256": preview.get("manifest_sha256") if generic else None,
        "rows": metrics.get("rows_seen"),
        "object_rows": observed.get("object_rows"),
        "valid_rows": metrics.get("valid_rows"),
        "invalid_rows": metrics.get("invalid_rows"),
        "parse_errors": observed.get("parse_errors" if full else "parse_errors_in_prefix")
        if generic
        else None,
        "non_object_rows": observed.get("non_object_rows"),
        "duplicate_inputs": metrics.get("duplicate_initial_input_rows"),
        "eligible_inputs": duplicate_denominator(unit),
        "duplicate_records": metrics.get("duplicate_record_rows"),
        "issues": metrics.get("issues") if not generic else None,
        "reference_kind": REFERENCE_KINDS.get(spec.get("reference_kind"), "Not measured"),
        "reference_present_rows": metrics.get("reference_present_rows"),
        "reference_checked_rows": metrics.get("valid_rows"),
        "reference_coverage": metrics.get("reference_coverage"),
        "distributions": metrics.get("distributions", {}),
        "columns": observed.get("columns", []),
        "files": files,
        "file_count": preview.get("file_outcome_count", len(preview.get("files", [])))
        if generic
        else 1,
        "manifest_files": preview.get("manifest_file_count") if generic else None,
        "scanned_files": scanned_files if generic else None,
        "excluded_files": preview.get("excluded_file_count") if generic else None,
        "unsupported_files": preview.get("unsupported_file_count") if generic else None,
        "reason": preview.get("reason") if generic else None,
        "latest_attempt": preview.get("latest_attempt"),
        "full_mode": full,
    }
