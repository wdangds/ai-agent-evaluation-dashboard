"""Scoped publisher rollups from cached evidence; no pooled quantiles or model scores."""

from collections import Counter, defaultdict

from src.dashboard.dataset_evidence import duplicate_denominator, explorer_units
from src.dashboard.dataset_groups import evidence_rank, representatives


def analyze_collection(snapshot, group):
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
