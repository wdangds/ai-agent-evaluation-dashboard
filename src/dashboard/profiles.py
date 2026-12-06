"""View-only adapters for the shared explorer; stored validation evidence stays intact."""

from src.dashboard.collections import find_collection, publisher_collections, representatives
from src.dashboard.data import filtered_units
from src.datasets.measurements import measurement_availability, scan_diagnosis

FULL_COVERAGE = {"full_manifest_attempt", "all_rows_all_supported_manifest_files"}


def discovery_profile(row):
    """Expose existing generic diagnostics without claiming schema or gold validation."""
    preview = row.get("content_preview") or {}
    metrics = preview.get("metrics") or {}
    full = preview.get("coverage") in FULL_COVERAGE
    scope = (
        "Full supported-file manifest"
        if full and preview.get("complete_scan") is True
        else "Partial supported-file manifest"
        if full
        else "Nonrandom content sample"
        if metrics
        else "File metadata only"
        if preview.get("files")
        else "Metadata only · measurements pending"
    )
    return {
        "unit_key": "discovery:" + row["entry_id"],
        "canonical_id": row["repository"],
        "display_name": row.get("title_reported") or row["repository"].split("/")[-1],
        "catalog_entry_id": row["entry_id"],
        "profile_id": preview.get("profile_id"),
        "purpose": row.get("purpose"),
        "status": preview.get("status", "metadata_only"),
        "coverage": scope,
        "discovery_row": row,
        "spec": {
            "category": scope,
            "revision": row["revision"],
            "url": row.get("source_url"),
            "reference_kind": "unverified",
        },
        "metrics": {
            "rows_seen": metrics.get("rows_scanned" if full else "sample_rows"),
            "duplicate_record_rows": metrics.get("duplicate_record_rows"),
            "duplicate_initial_input_rows": metrics.get("duplicate_initial_input_rows"),
            "duplicate_input_denominator": metrics.get("recognized_input_rows"),
            "distributions": {
                key: metrics[key]
                for key in ("initial_input_characters", "initial_input_tokens")
                if metrics.get(key)
            },
        },
    }


def explorer_units(snapshot, dataset="all", purpose="all", status="all", sort="dataset"):
    """All publishers and exact member versions share the same evidence selection path."""
    if dataset == "all" and snapshot.get("dataset_records"):
        units = [
            unit
            for group in publisher_collections(snapshot)
            for unit in explorer_units(snapshot, group["group_id"], purpose, status)
        ]
        metric = {"rows": "rows_seen", "duplicates": "duplicate_initial_input_rows"}.get(sort)
        return sorted(
            units,
            key=lambda u: (
                -(u["metrics"].get(metric) or 0) if metric else 0,
                profile_name(u).casefold(),
                u["unit_key"],
            ),
        )
    group = find_collection(snapshot, dataset)
    if group is not None:
        units = []
        for row in representatives(group):
            for unit in explorer_units(snapshot, row["entry_id"], purpose, status):
                units.append(
                    {
                        **unit,
                        "member_repository": row["repository"],
                        "member_revision": row["revision"],
                    }
                )
        metric = {"rows": "rows_seen", "duplicates": "duplicate_initial_input_rows"}.get(sort)
        return sorted(
            units,
            key=lambda u: (
                -(u["metrics"].get(metric) or 0) if metric else 0,
                profile_name(u).casefold(),
                u["unit_key"],
            ),
        )
    reviewed = filtered_units(snapshot, dataset)
    if reviewed or dataset == "all":
        return filtered_units(snapshot, dataset, purpose, status, sort)
    row = next((r for r in snapshot.get("dataset_records", []) if r["entry_id"] == dataset), None)
    if row is None:
        return []
    profile = discovery_profile(row)
    return (
        [profile]
        if (purpose == "all" or profile["purpose"] == purpose)
        and (status == "all" or profile["status"] == status)
        else []
    )


def find_profile(snapshot, key):
    for unit in snapshot.get("units", []):
        if unit["unit_key"] == key:
            return unit
    for row in snapshot.get("dataset_records", []):
        if "discovery:" + row["entry_id"] == key:
            return discovery_profile(row)
    return None


def profile_name(unit):
    from src.dashboard.data import NAMES

    return unit.get("display_name") or NAMES.get(unit["canonical_id"], unit["canonical_id"])


def duplicate_denominator(unit):
    metrics = unit["metrics"]
    return (
        metrics.get("duplicate_input_denominator")
        if "discovery_row" in unit
        else metrics.get("rows_seen")
    )


PREVIEW_LABELS = {
    "full_profiled": "Full manifest profiled · unverified",
    "full_profiled_with_findings": "Full manifest profiled · parse findings",
    "sample_profiled": "Sample profiled · unverified",
    "schema_preview": "Schema preview · rows deferred",
    "deferred": "Preview deferred",
    "error": "Preview failed · retry needed",
    "existing_full_profile": "Existing full-file profile",
}
REASONS = {
    "dataset_size_limit": "The complete manifest exceeds the automatic worker’s per-dataset download limit; no full coverage is claimed.",
    "file_size_limit": "A source file exceeds the automatic worker’s temporary disk limit.",
    "dataset_time_limit": "The full scan did not finish within this dataset’s time budget; it will retry automatically.",
    "run_time_limit": "The weekly worker reached its time budget; incomplete datasets retry automatically.",
    "repository_tree_limit": "The repository tree exceeded the inventory limit; full coverage could not be established.",
    "decompressed_size_limit": "A compressed source exceeded the decompressed-content limit.",
    "unsupported_json_container": "This JSON container is not a root array, row object, or supported split-array container.",
    "dataset_read_budget": "The content exceeded this dataset’s download/time limit.",
    "run_byte_budget": "The bundle’s total download limit was reached.",
    "server_ignored_range": "The server did not honor a bounded byte-range request.",
    "parquet_row_group_memory_limit": "A Parquet row group exceeded the memory limit.",
    "json_object_requires_complete_file": "This JSON container needs a complete download before its rows can be parsed.",
    "ReadTimeout": "The source did not respond within the network timeout.",
    "HfHubHTTPError": "The Hub API returned an HTTP error; a later paced refresh will retry it.",
    "RepositoryNotFoundError": "The repository is no longer anonymously available at this source identity.",
    "HTTPError": "The source returned an HTTP error; a later refresh will retry it.",
    "JSONDecodeError": "The JSON content could not be parsed as a supported row container.",
    "ArrowInvalid": "The Parquet structure could not be parsed.",
    "response_byte_limit": "The response exceeded its requested byte range.",
}

TYPE_LABELS = {
    "str": "Text",
    "int": "Integer",
    "float": "Decimal",
    "bool": "True/false",
    "list": "List",
    "dict": "Object",
    "bytes": "Binary",
}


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
        "measurement_availability": measurement_availability(unit),
        "scan_diagnosis": scan_diagnosis(preview.get("latest_attempt") or preview),
        "full_mode": full,
        "quality_audit": row.get("quality_audit"),
    }
