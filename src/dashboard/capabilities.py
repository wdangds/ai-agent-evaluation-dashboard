"""Reviewed task semantics. A joint call score is never presented as argument-only accuracy."""

import json
from functools import lru_cache

from src.config import PROJECT_ROOT

CAPABILITIES = {
    "single_call": {
        "label": "Single Function Calling",
        "description": "One tool: correct function and arguments.",
    },
    "tool_selection": {
        "label": "Tool Selection & Calling",
        "description": "Choose among tools and supply correct arguments.",
    },
    "parallel_call": {
        "label": "Parallel Function Calling",
        "description": "Correct independent calls in one response.",
    },
    "abstention": {
        "label": "Tool Abstention",
        "description": "Return no calls when no available tool applies.",
    },
    "response_choice": {
        "label": "Response Selection",
        "description": "Choose the correct next response in a multiple-choice item.",
    },
}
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


def capability(scorer, task):
    return TASK_MAP.get(scorer, {}).get(task)


@lru_cache(maxsize=1)
def reviewed_datasets():
    sources = json.loads((PROJECT_ROOT / "config/dashboard_sources.json").read_text())
    return {
        row["repository"]: (row["scorer_id"], row["categories"])
        for row in sources
        if row.get("repository")
    }


def dataset_capabilities(repository, categories=(), measurements=()):
    """Only reviewed adapter scopes or exact measured task IDs; never guess from Hub tags."""
    ids = set()
    if repository in reviewed_datasets():
        scorer, supported = reviewed_datasets()[repository]
        ids.update(capability(scorer, c) for c in categories or supported)
    for edge in measurements:
        if edge.get("complete") and edge.get("protocol_verified"):
            ids.update(capability(edge.get("scorer_id"), c) for c in edge.get("categories", []))
    return [key for key in CAPABILITIES if key in ids]
