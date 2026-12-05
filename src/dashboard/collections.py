"""Publisher collections are a display grouping, never a new dataset identity."""

from collections import Counter, defaultdict


def publisher(row):
    repository = row["repository"]
    provider = "GitHub" if repository.startswith("github:") else "Hugging Face"
    owner = repository.removeprefix("github:").split("/")[0]
    # Keep providers distinct; a shared account name is not evidence of shared authorship.
    return provider, owner


def publisher_collections(snapshot):
    grouped = {}
    for row in snapshot.get("dataset_records", []):
        provider, owner = publisher(row)
        key = "publisher:" + provider.lower().replace(" ", "-") + ":" + owner.casefold()
        group = grouped.setdefault(
            key, {"group_id": key, "provider": provider, "owner": owner, "members": []}
        )
        group["members"].append(row)
    # Input order is already verified first, so collections preserve that priority.
    return list(grouped.values())


def find_collection(snapshot, selected):
    if not selected or not selected.startswith("publisher:"):
        return None
    return next((g for g in publisher_collections(snapshot) if g["group_id"] == selected), None)


def evidence_rank(row):
    if row.get("selected_file_count"):
        return 0 if row.get("structure_status") == "Structure validated" else 1
    preview = row.get("content_preview") or {}
    if preview.get("complete_scan") is True and preview.get("metrics"):
        return 2
    if preview.get("metrics"):
        return 3 if preview.get("status") == "sample_profiled" else 4
    return 5


def representatives(group):
    """One exact revision per repository, preferring reviewed/full evidence.

    Ties use the most recently observed metadata, then immutable identity. This is
    an evidence preference, not a claim about the order of upstream commit hashes.
    """
    repositories = defaultdict(list)
    for row in group["members"]:
        repositories[row["repository"]].append(row)
    chosen = []
    for rows in repositories.values():
        ordered = sorted(
            rows,
            key=lambda r: (
                r.get("last_seen_at") or "",
                r.get("source_modified_at") or "",
                r["entry_id"],
            ),
            reverse=True,
        )
        chosen.append(min(ordered, key=evidence_rank))
    return sorted(chosen, key=lambda r: (evidence_rank(r), r["repository"].casefold()))


def selection_ids(snapshot):
    return {r["entry_id"] for r in snapshot.get("dataset_records", [])} | {
        g["group_id"] for g in publisher_collections(snapshot)
    }


def analyze_collection(snapshot, group):
    from src.dashboard.profiles import duplicate_denominator, explorer_units

    selected = representatives(group)
    units = explorer_units(snapshot, group["group_id"])
    buckets = {}
    for unit in units:
        generic = "discovery_row" in unit
        key = (
            "Generic discovery" if generic else "Reviewed files",
            unit.get("coverage") or "Unknown scope",
            unit.get("purpose") or "unreviewed",
        )
        bucket = buckets.setdefault(
            key,
            {
                "kind": key[0],
                "scope": key[1],
                "purpose": key[2],
                "profiles": 0,
                "rows": None,
                "measured_profiles": 0,
                "repeat_profiles": 0,
                "repeated_inputs": None,
                "eligible_inputs": None,
            },
        )
        bucket["profiles"] += 1
        metrics = unit["metrics"]
        if metrics.get("rows_seen") is not None:
            bucket["rows"] = (bucket["rows"] or 0) + metrics["rows_seen"]
            bucket["measured_profiles"] += 1
        numerator, denominator = (
            metrics.get("duplicate_initial_input_rows"),
            duplicate_denominator(unit),
        )
        if numerator is not None and denominator is not None:
            bucket["repeated_inputs"] = (bucket["repeated_inputs"] or 0) + numerator
            bucket["eligible_inputs"] = (bucket["eligible_inputs"] or 0) + denominator
            bucket["repeat_profiles"] += 1
    for bucket in buckets.values():
        denominator = bucket["eligible_inputs"]
        bucket["repeat_rate"] = bucket["repeated_inputs"] / denominator if denominator else None
    identities = {(r["repository"], r["revision"]) for r in group["members"]}
    coverage = [
        r
        for r in snapshot.get("dataset_coverage", [])
        if (r["dataset_id"], r["dataset_revision"]) in identities
    ]
    models = {(r["model_id"], r["model_revision"]) for r in coverage if r["complete"]}
    known = all(r.get("completed_counterparts") is not None for r in group["members"])
    # A summed count cannot establish unique models when exact run details are absent.
    positive = {
        (r["repository"], r["revision"])
        for r in group["members"]
        if r.get("completed_counterparts")
    }
    covered = {(r["dataset_id"], r["dataset_revision"]) for r in coverage if r["complete"]}
    models_by_version = defaultdict(set)
    for row in coverage:
        if row["complete"]:
            models_by_version[(row["dataset_id"], row["dataset_revision"])].add(
                (row["model_id"], row["model_revision"])
            )
    consistent = all(
        r.get("completed_counterparts") == len(models_by_version[(r["repository"], r["revision"])])
        for r in group["members"]
    )
    model_count = len(models) if known and consistent else None
    return {
        "representatives": selected,
        "repositories": len(selected),
        "versions": len(group["members"]),
        "quality_counts": dict(Counter(evidence_rank(r) for r in selected)),
        "scopes": list(buckets.values()),
        "units": units,
        "coverage": coverage,
        "complete_model_versions": model_count,
        "evaluated_repositories": len({repository for repository, _ in positive | covered})
        if known
        else None,
    }
