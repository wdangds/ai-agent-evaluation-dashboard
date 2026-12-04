"""Deterministic shared-pool BFCL selection after integrity and context checks."""

import hashlib
from collections import Counter

from src.datasets.profiling import fingerprint, normalize_row
from src.evaluation.adapter import messages_for


def candidate(row, category, gold):
    normalized = normalize_row(row, "bfcl")
    if len(row["question"]) != 1 or len(normalized["initial"]) != 1:
        raise ValueError("Only one user message in one turn is supported")
    tools = normalized["tools"]
    names = [tool["name"] for tool in tools]
    if not names or len(names) != len(set(names)):
        raise ValueError("Missing or duplicate function names")
    for tool in tools:
        params = tool["parameters"]
        if (
            not isinstance(params.get("properties"), dict)
            or not isinstance(params.get("required"), list)
            or not set(params["required"]).issubset(params["properties"])
        ):
            raise ValueError("Invalid function parameter schema")
    if category != "irrelevance":
        if not isinstance(gold, list) or not gold:
            raise ValueError("Missing gold alternatives")
        for call in gold:
            if not isinstance(call, dict) or len(call) != 1 or next(iter(call)) not in names:
                raise ValueError("Invalid gold function binding")
            arguments = next(iter(call.values()))
            if not isinstance(arguments, dict) or any(
                not isinstance(v, list) or not v for v in arguments.values()
            ):
                raise ValueError("Invalid gold argument alternatives")
    item = {
        "id": normalized["id"],
        "category": category,
        "messages": normalized["initial"],
        "tools": tools,
        "gold": gold if category != "irrelevance" else [],
    }
    messages_for(item)
    item["input_fingerprint"] = fingerprint({"messages": item["messages"], "tools": tools})
    return item


def select_shared(candidates, models, tokenizers, protocol):
    if len({r["id"] for r in candidates}) != len(candidates):
        raise ValueError("Duplicate native IDs in source pool")
    if set(tokenizers) != {m["key"] for m in models}:
        raise ValueError("Every selected model needs a tokenizer")
    limits = protocol["generation"]
    seen, eligible, exclusions, prompts = {}, [], [], {}
    for item in sorted(candidates, key=lambda i: (i["category"], i["id"])):
        digest = item["input_fingerprint"]
        if digest in seen:
            exclusions.append(
                {
                    "id": item["id"],
                    "category": item["category"],
                    "reason": "duplicate_input",
                    "representative": seen[digest],
                }
            )
            continue
        seen[digest] = item["id"]
        rendered = {}
        for model in models:
            tokenizer = tokenizers[model["key"]]
            text = tokenizer.apply_chat_template(
                messages_for(item),
                tokenize=False,
                add_generation_prompt=True,
                **model["template_kwargs"],
            )
            count = len(tokenizer(text, add_special_tokens=False)["input_ids"])
            rendered[model["key"]] = {
                "id": item["id"],
                "rendered_prompt": text,
                "input_tokens": count,
                "rendered_prompt_sha256": hashlib.sha256(text.encode()).hexdigest(),
            }
        counts = {key: r["input_tokens"] for key, r in rendered.items()}
        if any(
            n > limits["max_rendered_input_tokens"]
            or n + limits["max_new_tokens"] > limits["context_tokens"]
            for n in counts.values()
        ):
            exclusions.append(
                {
                    "id": item["id"],
                    "category": item["category"],
                    "reason": "shared_context_budget",
                    "input_tokens": counts,
                }
            )
            continue
        eligible.append(item)
        prompts[item["id"]] = rendered
    selected = []
    quota, seed = protocol["examples_per_category"], protocol["sample_seed"]
    for category in protocol["categories"]:
        pool = [r for r in eligible if r["category"] == category]
        if len(pool) < quota:
            raise ValueError(
                f"Insufficient common pool in {category}; revise protocol before inference"
            )
        selected.extend(
            sorted(
                pool,
                key=lambda r: (
                    hashlib.sha256(f"{seed}:{category}:{r['id']}".encode()).hexdigest(),
                    r["id"],
                ),
            )[:quota]
        )
    stats = {
        "candidate_rows": len(candidates),
        "eligible_rows": len(eligible),
        "eligible_by_category": dict(Counter(r["category"] for r in eligible)),
        "selected_by_category": dict(Counter(r["category"] for r in selected)),
        "exclusions_by_reason": dict(Counter(r["reason"] for r in exclusions)),
        "selected_rows": len(selected),
        "planned_generations": len(selected) * len(models),
    }
    return (
        selected,
        {m["key"]: [prompts[r["id"]][m["key"]] for r in selected] for m in models},
        exclusions,
        stats,
    )
