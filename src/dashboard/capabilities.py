"""Reviewed task semantics. A joint call score is never presented as argument-only accuracy."""

import json
from functools import lru_cache

from src.catalog.dataset_metadata import (
    CAPABILITY_DEFINITIONS,
    SCORED_CAPABILITIES,
    dataset_taxonomy,
)
from src.config import PROJECT_ROOT

CAPABILITIES = {key: CAPABILITY_DEFINITIONS[key] for key in SCORED_CAPABILITIES}
BFCL = "bfcl-python-ast-strict-json-abstention-v1"
REFERENCE = "training-reference-call-multiset-v1"
DECISION = "when2call-mcq-generated-json-v1"
METRICS = {
    BFCL: {"label": "Strict call / abstention accuracy", "purpose": "evaluation"},
    REFERENCE: {
        "label": "Exact reference-call accuracy",
        "purpose": "training_reference_diagnostic",
    },
    DECISION: {"label": "Generated response-choice accuracy", "purpose": "evaluation"},
}
CALL_TASKS = {
    "simple_python": "single_call",
    "multiple": "tool_selection",
    "parallel": "parallel_call",
}
TASK_MAP = {
    BFCL: {**CALL_TASKS, "irrelevance": "abstention"},
    REFERENCE: CALL_TASKS,
    DECISION: {
        f"decision_{name}": "response_choice"
        for name in ("direct", "tool_call", "request_for_info", "cannot_answer")
    },
}
for _scorer, _definition in json.loads(
    (PROJECT_ROOT / "config/evaluation_diversity.json").read_text()
)["metrics"].items():
    METRICS[_scorer] = {k: v for k, v in _definition.items() if k != "tasks"}
    TASK_MAP[_scorer] = _definition["tasks"]


def capability(scorer, task):
    return TASK_MAP.get(scorer, {}).get(task)


def capability_category(key):
    """Parent category shared by catalog tags, profiles and scored task displays."""
    taxonomy = dataset_taxonomy()
    return taxonomy.categories[taxonomy.by_capability[key]]


def capability_label(key, *, grouped=False):
    label = CAPABILITY_DEFINITIONS[key]["label"]
    return f"{capability_category(key)['label']} / {label}" if grouped else label


@lru_cache(maxsize=1)
def reviewed_datasets():
    sources = json.loads((PROJECT_ROOT / "config/dashboard_sources.json").read_text())
    return {
        row["repository"]: (row["scorer_id"], row["categories"])
        for row in sources
        if row.get("repository")
    }


def dataset_capabilities(repository, categories=(), measurements=(), *, revision=None):
    """Scorer-bound capabilities; a revision-specific request needs matching scored evidence."""
    ids = set()
    if revision is None and repository in reviewed_datasets():
        scorer, supported = reviewed_datasets()[repository]
        ids.update(capability(scorer, c) for c in categories or supported)
    for edge in measurements:
        if edge.get("dataset_id") != repository:
            continue
        if revision is not None and (edge.get("dataset_id"), edge.get("dataset_revision")) != (
            repository,
            revision,
        ):
            continue
        if edge.get("complete") and edge.get("protocol_verified"):
            ids.update(capability(edge.get("scorer_id"), c) for c in edge.get("categories", []))
    return [key for key in CAPABILITIES if key in ids]


def dataset_task_mapping(row):
    """Read only this version's attached documentation; never infer from a name or tags."""
    review = row.get("documentation_review") or {}
    if (review.get("repository"), review.get("revision")) != (row["repository"], row["revision"]):
        review = {}
    return review.get("capability_mapping") or {
        "status": "pending",
        "capabilities": [],
        "scope": "unknown",
        "rationale": "This exact version needs source documentation before capabilities can be mapped.",
    }


def dataset_capability_text(row):
    mapping = dataset_task_mapping(row)
    if mapping["status"] != "mapped":
        return "Not applicable" if mapping["status"] == "not_applicable" else "Mapping pending"
    scope = {
        "recorded_tasks": "recorded tasks",
        "synthetic_fixtures": "synthetic fixtures",
        "publisher_metadata": "publisher description",
    }.get(mapping["scope"], "documented tasks")
    return (
        ", ".join(CAPABILITY_DEFINITIONS[key]["label"] for key in mapping["capabilities"])
        + f" ({scope})"
    )


def dataset_category_mapping(row):
    mapping = dataset_task_mapping(row)
    taxonomy = dataset_taxonomy()
    return {
        "taxonomy_id": taxonomy.taxonomy_id,
        "status": mapping["status"],
        "categories": taxonomy.tags(mapping["capabilities"]),
    }


def dataset_category_text(row):
    mapping = dataset_category_mapping(row)
    if mapping["status"] != "mapped":
        return "Not applicable" if mapping["status"] == "not_applicable" else "Unclassified"
    taxonomy = dataset_taxonomy()
    return ", ".join(taxonomy.categories[key]["label"] for key in mapping["categories"])
