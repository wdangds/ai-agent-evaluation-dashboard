"""Shared read-only analytical model. No queries, downloads or model execution on interaction."""

import math
from collections import Counter, defaultdict

from src.catalog.dataset_metadata import dataset_taxonomy
from src.dashboard.capabilities import CAPABILITIES, METRICS, capability
from src.dashboard.names import names_for


def model_identity(row):
    return row["model_id"], row["model_revision"]


def panel_identity(row):
    return tuple(row[k] for k in ("dataset_id", "dataset_revision", "freeze_id", "protocol_id"))


def valid_edge(edge):
    if str(edge.get("dataset_id", "")).startswith("unmapped-source:"):
        return False
    if (
        not edge.get("complete")
        or not edge.get("protocol_verified")
        or edge.get("scorer_id") not in METRICS
    ):
        return False
    groups = edge.get("category_metrics") or {}
    categories = edge.get("categories") or []
    if not categories or len(categories) != len(set(categories)) or set(categories) != set(groups):
        return False
    for category in categories:
        g = groups[category]
        if (
            not capability(edge["scorer_id"], category)
            or type(g.get("expected")) is not int
            or g["expected"] <= 0
            or type(g.get("captured")) is not int
            or g["captured"] != g["expected"]
            or type(g.get("passed")) is not int
            or not 0 <= g["passed"] <= g["expected"]
        ):
            return False
    n = sum(g["expected"] for g in groups.values())
    p = sum(g["passed"] for g in groups.values())
    return (
        type(edge.get("accuracy")) in (int, float)
        and math.isfinite(edge["accuracy"])
        and math.isclose(edge["accuracy"], p / n)
        and edge.get("captured_cases") == n
    )


def deduplicate(edges):
    """Identical reruns count once. Disagreeing repeats are withheld, never cherry-picked."""
    grouped = defaultdict(list)
    for edge in edges:
        if valid_edge(edge):
            grouped[(model_identity(edge), panel_identity(edge))].append(edge)
    selected, conflicts = [], 0
    for values in grouped.values():

        def signature(e):
            return tuple(
                sorted((c, g["expected"], g["passed"]) for c, g in e["category_metrics"].items())
            )

        if len({signature(e) for e in values}) != 1:
            conflicts += 1
            continue
        selected.append(min(values, key=lambda e: e["collection_id"]))
    return selected, conflicts


def comparison_panels(edges):
    """One frozen panel per source/metric: most common models, then largest sample. No score-based selection."""
    panels = defaultdict(list)
    for edge in edges:
        if METRICS[edge["scorer_id"]]["purpose"] == "evaluation":
            panels[panel_identity(edge)].append(edge)
    candidates = defaultdict(list)
    for identity, values in panels.items():
        counts = {
            tuple(sorted((c, g["expected"]) for c, g in e["category_metrics"].items()))
            for e in values
        }
        if len(counts) != 1 or len({e["scorer_id"] for e in values}) != 1:
            continue
        candidates[(identity[0], values[0]["scorer_id"])].append((identity, values))
    chosen = []
    for values in candidates.values():
        _, panel = max(values, key=lambda p: (len(p[1]), p[1][0]["captured_cases"], p[0]))
        chosen.extend(panel)
    # An explicitly reviewed protocol replacement is independent of its scores.
    # Retain old history; prefer the new track only with at least the same models
    # and sample coverage for the exact same source revision.
    superseded = set()
    for edge in chosen:
        for old_metric in METRICS[edge["scorer_id"]].get("supersedes", []):
            newer = [
                e
                for e in chosen
                if e["scorer_id"] == edge["scorer_id"]
                and (e["dataset_id"], e["dataset_revision"])
                == (edge["dataset_id"], edge["dataset_revision"])
            ]
            older = [
                e
                for e in chosen
                if e["scorer_id"] == old_metric
                and (e["dataset_id"], e["dataset_revision"])
                == (edge["dataset_id"], edge["dataset_revision"])
            ]
            if (
                older
                and {model_identity(e) for e in older} <= {model_identity(e) for e in newer}
                and min(e["captured_cases"] for e in newer)
                >= max(e["captured_cases"] for e in older)
            ):
                superseded.update((model_identity(e), panel_identity(e)) for e in older)
    return [e for e in chosen if (model_identity(e), panel_identity(e)) not in superseded]


def profile_results(snapshot, kind, identities):
    """Exact-version profile history, including diagnostics, without cross-run averaging."""
    if kind not in {"model", "dataset"}:
        raise ValueError("Unknown profile kind")
    if snapshot.get("evaluation_evidence_state") != "ready":
        return {"state": "unavailable", "edges": [], "conflicts": 0, "attempted": False}
    edges = snapshot.get("dataset_coverage", snapshot.get("coverage", []))
    relevant = [
        edge
        for edge in edges
        if (edge.get(f"{kind}_id"), edge.get(f"{kind}_revision")) in identities
    ]
    selected, conflicts = deduplicate(relevant)
    return {
        "state": "ready",
        "edges": selected,
        "conflicts": conflicts,
        "attempted": bool(relevant),
    }


def build_analysis(snapshot):
    edges, conflicts = deduplicate(
        snapshot.get("coverage", []) if snapshot.get("evaluation_evidence_state") == "ready" else []
    )
    selected = comparison_panels(edges)
    names = names_for(snapshot)
    metadata = {
        (r["repository"], r["revision"]): r
        for r in snapshot.get("records", [])
        if r["kind"] == "model"
    }
    active = [
        key
        for key in CAPABILITIES
        if any(capability(e["scorer_id"], c) == key for e in selected for c in e["categories"])
    ]
    models = []
    for identity in sorted({model_identity(e) for e in edges}):
        mine = [e for e in selected if model_identity(e) == identity]
        all_mine = [e for e in edges if model_identity(e) == identity]
        row = {
            "identity": identity,
            "benchmark_evaluated": any(
                METRICS[e["scorer_id"]]["purpose"] == "evaluation" for e in all_mine
            ),
            "name": names.artifact("model", *identity),
            "family": metadata.get(identity, {}).get("family_group") or "Unreviewed",
            "parameters": metadata.get(identity, {}).get("parameter_count_reported"),
            "completed_datasets": len({(e["dataset_id"], e["dataset_revision"]) for e in all_mine}),
            "scores": {},
            "measurements": {},
        }
        for cap in active:
            measurements = []
            for edge in mine:
                groups = [
                    g
                    for c, g in edge["category_metrics"].items()
                    if capability(edge["scorer_id"], c) == cap
                ]
                if groups:
                    n, p = sum(g["expected"] for g in groups), sum(g["passed"] for g in groups)
                    measurements.append(
                        {
                            "passed": p,
                            "expected": n,
                            "score": 100 * p / n,
                            "dataset": names.artifact(
                                "dataset", edge["dataset_id"], edge["dataset_revision"]
                            ),
                            "metric": METRICS[edge["scorer_id"]]["label"],
                            "panel": panel_identity(edge),
                        }
                    )
            # No cross-source or cross-metric pooling without an explicit independent-population design.
            row["scores"][cap] = measurements[0]["score"] if len(measurements) == 1 else None
            row["measurements"][cap] = measurements
        row["covered"] = sum(v is not None for v in row["scores"].values())
        row["coverage"] = f"{row['covered']} / {len(active)}" if active else "N/A"
        row["complete_coverage"] = bool(active) and row["covered"] == len(active)
        # A source-specific model score is meaningful only when it is one shared panel.
        row["evaluation_score"] = (
            100 * mine[0]["accuracy"]
            if len(mine) == 1 and len({panel_identity(e) for e in selected}) == 1
            else None
        )
        models.append(row)
    bases = sorted(
        {names.artifact("dataset", e["dataset_id"], e["dataset_revision"]) for e in selected}
    )
    return {
        "models": models,
        "capabilities": active,
        "edges": edges,
        "selected": selected,
        "conflicts": conflicts,
        "bases": bases,
        "summary": {
            "models": len({model_identity(e) for e in selected}),
            "datasets": len({(e["dataset_id"], e["dataset_revision"]) for e in selected}),
            "capabilities": len(active),
            "records": sum(e["captured_cases"] for e in selected),
        },
    }


def filter_models(analysis, family="all", coverage="all", search="", max_parameters=None):
    text = (search or "").casefold()
    return [
        r
        for r in analysis["models"]
        if r["benchmark_evaluated"]
        and (family == "all" or r["family"] == family)
        and (coverage == "all" or r["complete_coverage"] == (coverage == "complete"))
        and text in (r["name"] + " " + r["identity"][0]).casefold()
        and (
            max_parameters is None
            or (r["parameters"] is not None and r["parameters"] <= max_parameters * 1e9)
        )
    ]


def select_category(analysis, category="all"):
    """Scope display coverage without pooling scores or promoting dataset metadata."""
    if category == "all":
        return analysis
    taxonomy = dataset_taxonomy()
    capabilities = [
        key for key in analysis["capabilities"] if taxonomy.by_capability[key] == category
    ]
    models = []
    for original in analysis["models"] if capabilities else []:
        scores = {key: original["scores"][key] for key in capabilities}
        covered = sum(value is not None for value in scores.values())
        models.append(
            {
                **original,
                "scores": scores,
                "measurements": {key: original["measurements"][key] for key in capabilities},
                "covered": covered,
                "coverage": f"{covered} / {len(capabilities)}",
                "complete_coverage": covered == len(capabilities),
            }
        )
    selected = [
        edge
        for edge in analysis["selected"]
        if any(capability(edge["scorer_id"], task) in capabilities for task in edge["categories"])
    ]
    return {
        **analysis,
        "capabilities": capabilities,
        "models": models,
        "selected": selected,
        "bases": sorted(
            {
                item["dataset"]
                for row in models
                for items in row["measurements"].values()
                for item in items
            }
        ),
        "summary": {
            "models": len({model_identity(edge) for edge in selected}),
            "datasets": len({(edge["dataset_id"], edge["dataset_revision"]) for edge in selected}),
            "capabilities": len(capabilities),
            "records": sum(
                group["expected"]
                for edge in selected
                for task, group in edge["category_metrics"].items()
                if capability(edge["scorer_id"], task) in capabilities
            ),
        },
    }


def top_counts(values, limit=8):
    counts = Counter(v or "N/A" for v in values)
    top = counts.most_common(limit)
    rest = sum(counts.values()) - sum(n for _, n in top)
    return top + ([("Other", rest)] if rest else [])
