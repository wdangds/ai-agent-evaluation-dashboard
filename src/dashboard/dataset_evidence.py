"""View-only adapters for the shared explorer; stored validation evidence stays intact."""

from src.dashboard.data import filtered_units
from src.dashboard.dataset_groups import find_collection, publisher_collections, representatives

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
