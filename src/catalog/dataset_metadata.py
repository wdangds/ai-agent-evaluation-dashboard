"""Small, plain-language publisher metadata; no dataset contents or inferred quality."""

import json
import re
from functools import lru_cache

from src.config import PROJECT_ROOT

# Shared task vocabulary. Catalog mappings describe content; only the
# scorer-bound keys below can appear in performance comparisons.
CAPABILITY_DEFINITIONS = {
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
    "function_calling": {
        "label": "Function Calling (General)",
        "description": "Tool-call content is documented, but specific call modes are not established.",
    },
    "tool_routing": {
        "label": "Tool Routing",
        "description": "Choose a tool or route; correct arguments and execution are separate tasks.",
    },
    "multi_turn": {
        "label": "Multi-turn Tool Use",
        "description": "Use tools across successive conversation or observation steps.",
    },
    "clarification": {
        "label": "Clarification Before Calling",
        "description": "Ask for missing or ambiguous information before invoking a tool.",
    },
    "agent_workflow": {
        "label": "Agent Workflows",
        "description": "Multi-step agent actions and task trajectories; success needs its own verifier.",
    },
    "coding_agent": {
        "label": "Coding Agent Tasks",
        "description": "Code-writing, editing, debugging or software-engineering task records.",
    },
    "information_retrieval": {
        "label": "Information Retrieval",
        "description": "Find or recover information using tools, browsing or agent memory.",
    },
    "agent_security": {
        "label": "Agent Safety & Security",
        "description": "Agent-security judgments, attack resistance or safety-control tasks.",
    },
    "structured_output": {
        "label": "Structured Output",
        "description": "An explicit target for completing or conforming to an output structure.",
    },
    "agent_planning": {
        "label": "Agent Planning & Orchestration",
        "description": "Design or select plans and coordination patterns for agent systems.",
    },
}
SCORED_CAPABILITIES = (
    "single_call",
    "tool_selection",
    "parallel_call",
    "abstention",
    "response_choice",
    "agent_planning",
    "structured_output",
)


class DatasetTaxonomy:
    """A versioned shared vocabulary; a dataset can have several unique category tags."""

    def __init__(self, document):
        self.taxonomy_id = document["taxonomy_id"]
        self.categories = {}
        self.by_capability = {}
        for category in document["categories"]:
            key = category["id"]
            if (
                key in self.categories
                or not category.get("label")
                or not category.get("description")
            ):
                raise ValueError("Invalid or duplicate dataset category")
            self.categories[key] = category
            for capability in category["capability_ids"]:
                if capability not in CAPABILITY_DEFINITIONS or capability in self.by_capability:
                    raise ValueError("Unknown or duplicate capability in dataset taxonomy")
                self.by_capability[capability] = key
        if set(self.by_capability) != set(CAPABILITY_DEFINITIONS):
            raise ValueError("Every detailed capability needs one shared category")

    def tags(self, capabilities):
        if set(capabilities) - set(self.by_capability):
            raise ValueError("Unknown dataset capability")
        selected = {self.by_capability[key] for key in capabilities}
        return [key for key in self.categories if key in selected]


@lru_cache(maxsize=1)
def dataset_taxonomy():
    return DatasetTaxonomy(json.loads((PROJECT_ROOT / "config/dataset_taxonomy.json").read_text()))


def plain_text(value, limit=1800):
    if not isinstance(value, str):
        return None
    value = re.sub(r"```.*?```|<[^>]*>", " ", value, flags=re.S)
    value = re.sub(
        r"[.…]*\s*See the full description on the dataset page:.*", "", value, flags=re.S
    )
    value = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", value)
    value = re.sub(r"(^|\n)\s*[#>*]+\s*", r"\1", value)
    value = re.sub(r"\s+", " ", value.replace("`", "").replace("**", "")).strip()
    return value[:limit].rstrip() + ("…" if len(value) > limit else "") if value else None


def strings(value):
    values = value if isinstance(value, list) else [value]
    return [v[:150] for v in values[:30] if isinstance(v, str) and v.strip()]


def dataset_metadata(info):
    value = getattr(info, "card_data", None)
    card = value.to_dict() if hasattr(value, "to_dict") else value or {}
    if not isinstance(card, dict):
        card = {}
    configurations = card.get("dataset_info") or []
    configurations = configurations if isinstance(configurations, list) else [configurations]
    splits, fields = [], []
    for config in configurations[:20]:
        if not isinstance(config, dict):
            continue
        declared_splits = config.get("splits")
        for split in (declared_splits if isinstance(declared_splits, list) else [])[:20]:
            if not isinstance(split, dict):
                continue
            count = split.get("num_examples")
            splits.append(
                {
                    "configuration": plain_text(config.get("config_name"), 100) or "default",
                    "split": plain_text(split.get("name"), 100) or "Unnamed",
                    "rows": count
                    if isinstance(count, int) and not isinstance(count, bool) and count >= 0
                    else None,
                }
            )
        declared_features = config.get("features")
        for feature in (declared_features if isinstance(declared_features, list) else [])[:30]:
            if isinstance(feature, dict) and isinstance(feature.get("name"), str):
                fields.append(feature["name"][:100])
    # Some cards declare files/splits without a dataset_info statistics block.
    known_splits = {(s["configuration"], s["split"]) for s in splits}
    configs = card.get("configs")
    for config in (configs if isinstance(configs, list) else [])[:20]:
        if not isinstance(config, dict):
            continue
        name = plain_text(config.get("config_name"), 100) or "default"
        data_files = config.get("data_files")
        for data_file in (data_files if isinstance(data_files, list) else [])[:20]:
            if not isinstance(data_file, dict) or not isinstance(data_file.get("split"), str):
                continue
            split = plain_text(data_file["split"], 100)
            if (name, split) not in known_splits:
                splits.append({"configuration": name, "split": split, "rows": None})
                known_splits.add((name, split))
    modified = getattr(info, "last_modified", None)
    return {
        "title_reported": plain_text(card.get("pretty_name"), 160),
        "description_reported": plain_text(
            card.get("description") or getattr(info, "description", None)
        ),
        "languages_reported": strings(card.get("language")),
        "tasks_reported": strings(card.get("task_categories")),
        "size_categories_reported": strings(card.get("size_categories")),
        "splits_reported": splits[:40],
        "fields_reported": list(dict.fromkeys(fields))[:30],
        "source_modified_at": modified.isoformat() if hasattr(modified, "isoformat") else None,
    }
