"""Review cached candidate evidence and map declared lineage without executing models."""

import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from src.config import PROJECT_ROOT
from src.models.evidence import EVIDENCE_DIR, evidence_path

OUTPUT_DIR = PROJECT_ROOT / "data/processed/model_reviews"
REPO_ID = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def strings(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [s for item in value for s in strings(item)]
    return []


def card_metadata(text):
    if not text.startswith("---"):
        return {}
    from huggingface_hub import ModelCard

    try:
        return ModelCard(text, ignore_metadata_errors=True).data.to_dict()
    except (ValueError, TypeError):
        return {}


def declared_parents(record, card):
    """Prefer structured card lineage; retain tags as fallback, not arbitrary links."""
    raw = card.get("base_model", record.get("base_model_reported"))
    parents = [p for p in strings(raw) if REPO_ID.fullmatch(p)]
    source = "card.base_model" if parents else "tags.base_model"
    if not parents:
        for tag in record.get("tags", []):
            if tag.startswith("base_model:"):
                candidate = tag.split(":")[-1]
                if REPO_ID.fullmatch(candidate):
                    parents.append(candidate)
    return sorted(set(parents)), source


def make_node(record, evidence=None, overrides=None):
    documents = (evidence or {}).get("documents", {})
    card_text = documents.get("card", {}).get("text", "")
    card = card_metadata(card_text) or record.get("review_card_metadata", {})
    config = documents.get("config", {}).get("json") or record.get("config_metadata") or {}
    parents, parent_source = declared_parents(record, card)
    reported_parents = list(parents)
    override = (overrides or {}).get((record["model_id"], record.get("sha")))
    if override and (
        override["card_sha256"] != documents.get("card", {}).get("sha256")
        or override["required_card_text"] not in card_text
    ):
        override = None
    if override and override.get("parents"):
        parents, parent_source = override["parents"], "source_review_override"
    return {
        "record": record,
        "config": config,
        "card": card,
        "card_text": card_text,
        "documents": documents,
        "parents": parents,
        "reported_parents": reported_parents,
        "parent_source": parent_source,
        "override": override,
    }


def map_family(model_id, nodes, anchors, path=()):
    """Keep unknown parents, merges and cycles visible; never map llama architecture to Llama."""
    if model_id in path:
        return {
            "families": [],
            "status": "unresolved",
            "roots": [],
            "issues": ["lineage_cycle"],
            "paths": [list(path) + [model_id]],
        }
    node = nodes.get(model_id)
    if node is None:
        return {
            "families": [],
            "status": "unresolved",
            "roots": [],
            "issues": ["parent_not_in_snapshot"],
            "paths": [list(path) + [model_id]],
        }
    if len(path) >= 12:
        return {
            "families": [],
            "status": "unresolved",
            "roots": [],
            "issues": ["lineage_depth_limit"],
            "paths": [list(path) + [model_id]],
        }
    override = node.get("override")
    if override and override.get("family_group"):
        return {
            "families": [override["family_group"]],
            "status": "supported_family_only",
            "roots": [],
            "issues": ["exact_parent_unspecified"],
            "paths": [list(path) + [model_id]],
        }
    anchor = next(
        (
            a["family_group"]
            for a in anchors
            if re.search(a["publisher_id_pattern"], model_id, re.I)
        ),
        None,
    )
    parents = [p for p in node["parents"] if p != model_id]
    self_reference = model_id in node["parents"]
    if parents:
        branches = [map_family(parent, nodes, anchors, (*path, model_id)) for parent in parents]
        families = sorted({f for b in branches for f in b["families"]})
        issues = sorted({issue for b in branches for issue in b["issues"]})
        if len(families) > 1:
            status = "mixed_family"
        elif families and all(b["status"].startswith("supported") for b in branches):
            status = "supported_declared_lineage"
        elif anchor and (not families or families == [anchor]):
            # A publisher anchor can establish broad family when its historical parent is absent.
            families, status = [anchor], "supported_publisher_anchor"
        else:
            status = "partial_lineage" if families else "unresolved"
        return {
            "families": families,
            "status": status,
            "roots": sorted({root for b in branches for root in b["roots"]}),
            "issues": issues,
            "paths": [p for b in branches for p in b["paths"]],
        }
    if anchor:
        return {
            "families": [anchor],
            "status": "supported_publisher_anchor",
            "roots": [model_id],
            "issues": ["self_parent_reference"] if self_reference else [],
            "paths": [list(path) + [model_id]],
        }
    return {
        "families": [],
        "status": "unresolved",
        "roots": [],
        "issues": [
            "self_parent_reference" if self_reference else "no_declared_parent_or_publisher_anchor"
        ],
        "paths": [list(path) + [model_id]],
    }


def numeric_values(value, names):
    found = []
    if isinstance(value, dict):
        for key, child in value.items():
            if key in names and isinstance(child, (int, float)) and not isinstance(child, bool):
                found.append(child)
            found.extend(numeric_values(child, names))
    elif isinstance(value, list):
        for child in value:
            found.extend(numeric_values(child, names))
    return found


def classify_artifact(node):
    config, record = node["config"], node["record"]
    files = [
        f.get("rfilename", "")
        for f in node["documents"].get("repository", {}).get("json", {}).get("siblings", [])
    ]
    model_type = str(config.get("model_type", "")).lower()
    architectures = " ".join(strings(config.get("architectures")))
    full_weights = any(
        re.search(
            r"(?:^|/)(?:model(?:-\d+-of-\d+)?\.safetensors|pytorch_model(?:-\d+-of-\d+)?\.bin)$", f
        )
        for f in files
    )
    quant = any(
        config.get(key) for key in ["quantization_config", "quantization", "compression_config"]
    )
    # Optional quantized exports/tags do not prove the main weights are quantized.
    adapter = "adapter_config.json" in files or any(
        Path(f).name.startswith("adapter_model.") for f in files
    )
    adapter = (
        adapter
        or record.get("base_model_relation_reported") == "adapter"
        or record.get("library_name") == "peft"
    )
    moe = (
        "moe" in model_type
        or max(
            numeric_values(config, {"num_experts", "num_local_experts", "n_routed_experts"}) or [0]
        )
        > 1
    )
    multimodal = any(
        config.get(k) for k in ["vision_config", "audio_config", "vision_tower", "mm_vision_tower"]
    )
    multimodal = multimodal or bool(
        re.search(
            r"vision|llava|_vl|h2ovl|fastvlm|multimodal|ConditionalGeneration",
            model_type + " " + architectures,
            re.I,
        )
    )
    unsupported_task = bool(
        re.search(
            r"ForSequenceClassification|ForTokenClassification|ForReward|ForMaskedLM", architectures
        )
    ) or bool(config.get("is_encoder_decoder"))
    if adapter:
        return "adapter_artifact", "M_ADAPTER_ONLY_DEFERRED", full_weights
    if quant or (any(f.endswith(".gguf") for f in files) and not full_weights):
        return "quantized_artifact", "M_QUANTIZED_TRACK_DEFERRED", full_weights
    if moe:
        return "mixture_of_experts", "M_MOE_TRACK_DEFERRED", full_weights
    if multimodal:
        return "multimodal_or_conditional", "M_MODALITY_OUTSIDE_PILOT", full_weights
    if unsupported_task:
        return "non_causal_task", "M_TASK_OUTSIDE_PILOT", full_weights
    return (
        "full_weight_candidate" if full_weights else "unconfirmed_weight_layout",
        None,
        full_weights,
    )


def review_candidate(node, mapping, policy):
    record, config, text = node["record"], node["config"], node["card_text"]
    model_id = record["model_id"]
    artifact, artifact_reason, weights = classify_artifact(node)
    # Separate metadata training-purpose evidence from mere template availability.
    name = model_id.split("/")[-1].lower()
    body = re.sub(r"\A---\s*\n.*?\n---", "", text, count=1, flags=re.S)
    signals = []
    if re.search(r"(?:^|[-_.])(instruct|chat|sft|dpo)(?:[-_.]|$)", name):
        signals.append("checkpoint_instruction_name")
    if re.search(
        r"instruction[- ](?:tuned|finetuned|following)|supervised fine[- ]tuning|fine[- ]tuned (?:for|on) (?:chat|instruction)|post[- ]trained checkpoints",
        body,
        re.I,
    ):
        signals.append("card_instruction_or_posttraining_description")
    if re.search(r"tokenizer\.apply_chat_template|apply_chat_template\(", body):
        signals.append("card_chat_usage_example")
    listing_config = record.get("config_metadata") or {}
    template = (listing_config.get("tokenizer_config") or {}).get(
        "chat_template"
    ) or listing_config.get("chat_template_jinja")
    if template:
        signals.append("listing_chat_template")
    base_name = bool(re.search(r"(?:^|[-_.])base(?:[-_.]|$)", name))
    base_tag = "pretrained" in record.get("tags", []) and not re.search(r"instruct|chat", name)
    instruction = "needs_purpose_review"
    if base_name:
        instruction = "base_checkpoint"
    elif "checkpoint_instruction_name" in signals and len(signals) >= 2:
        instruction = "documented_candidate"
    elif "card_instruction_or_posttraining_description" in signals and template:
        instruction = "documented_candidate"
    override = node.get("override") or {}
    if override.get("instruction_status"):
        instruction = override["instruction_status"]
    if (
        (base_tag or re.search(r"This repo contains [^.]*base language model", body, re.I))
        and "checkpoint_instruction_name" not in signals
        and not override.get("instruction_status")
    ):
        instruction = "base_checkpoint"
    if (
        model_id.startswith("Qwen/")
        and re.search(r"(?:Qwen[12]|CodeQwen1)", name, re.I)
        and "checkpoint_instruction_name" not in signals
        and re.search(
            r"not recommend using base language models|not advise you to use base language models",
            body,
            re.I,
        )
    ):
        instruction = "base_checkpoint"
    thinking_switch = bool(
        re.search(r"enable_thinking\s*=\s*False|/no_think", str(template) + body)
    )
    only_thinking = bool(
        re.search(
            r"supports? only thinking|only supports? thinking|does not support[^.\n]*non.thinking|no longer supports?[^.\n]*non.thinking",
            body,
            re.I,
        )
    )
    if only_thinking:
        thinking_switch = False
    reasoning_named = only_thinking or bool(
        re.search(r"think|reasoning|(?:^|[-_.])(?:r1|h1r)(?:[-_.]|$)", name)
    )
    reasoning = (
        "documented_switch_to_verify"
        if thinking_switch
        else ("reasoning_track_review" if reasoning_named else "no_special_mode_identified")
    )
    context = config.get(
        "max_position_embeddings",
        config.get("n_positions", config.get("max_seq_len", config.get("seq_length"))),
    )
    context = context if isinstance(context, int) and context > 0 else None
    reasons = []
    tag_quant = any(
        t.startswith("base_model:quantized:")
        or t.lower() in ("quantized", "gptq", "awq", "fp8", "4-bit", "8-bit")
        for t in record.get("tags", [])
    )
    if (
        tag_quant
        and artifact == "full_weight_candidate"
        and not override.get("float_main_weights_source_review")
    ):
        reasons.append("M_QUANTIZATION_EVIDENCE_CONFLICT")
    if artifact_reason:
        reasons.append(artifact_reason)
    if instruction == "base_checkpoint":
        reasons.append("M_NOT_INSTRUCTION_CAPABLE")
    if context is None:
        reasons.append("M_CONTEXT_UNKNOWN")
    elif context < policy["pilot"]["context_tokens"]:
        reasons.append("M_CONTEXT_TOO_SHORT")
    if reasoning == "reasoning_track_review":
        reasons.append("M_REASONING_MODE_INCOMPATIBLE")
    if not mapping["status"].startswith("supported"):
        reasons.append("M_LINEAGE_REVIEW_PENDING")
    if instruction == "needs_purpose_review":
        reasons.append("M_INSTRUCTION_EVIDENCE_PENDING")
    if not weights:
        reasons.append("M_WEIGHT_LAYOUT_UNCONFIRMED")
    unavailable = [
        key
        for key, doc in node["documents"].items()
        if key in ("repository", "config", "card") and doc["status"] != "available"
    ]
    if len(node["documents"]) < 3 or unavailable:
        reasons.append("M_EVIDENCE_INCOMPLETE")
    custom_code = bool(config.get("auto_map"))
    if custom_code:
        reasons.append("M_CUSTOM_CODE_REVIEW_PENDING")
    deferred = (
        artifact_reason
        or instruction == "base_checkpoint"
        or (context is not None and context < policy["pilot"]["context_tokens"])
        or reasoning == "reasoning_track_review"
    )
    status = "deferred" if deferred else ("needs_review" if reasons else "priority_review")
    license_value = node["card"].get("license", record.get("license_reported"))
    license_class = (
        "standard_license_declared"
        if license_value in ("apache-2.0", "mit", "bsd-3-clause", "bsd-2-clause")
        else "custom_or_restricted_terms_review"
    )
    return {
        "model_id": model_id,
        "sha": record["sha"],
        "parameter_count_reported": record["parameter_count_reported"],
        "size_band": "0.5–<2B"
        if record["parameter_count_reported"] < 2000000000
        else "2–<4B"
        if record["parameter_count_reported"] < 4000000000
        else "4–8B",
        "architecture_model_type": config.get("model_type"),
        "architecture_classes": strings(config.get("architectures")),
        "family_groups": mapping["families"],
        "family_mapping_status": mapping["status"],
        "declared_parents": node["parents"],
        "reported_parents": node.get("reported_parents", node["parents"]),
        "parent_source": node["parent_source"],
        "lineage_roots": mapping["roots"],
        "lineage_paths": mapping["paths"],
        "lineage_issues": mapping["issues"],
        "historical_parent_revision_verified": False,
        "publisher_anchor": mapping["status"] == "supported_publisher_anchor",
        "languages_reported": node["card"].get("language"),
        "artifact_type": artifact,
        "full_weight_files_present": weights,
        "instruction_evidence_status": instruction,
        "instruction_signals": signals,
        "tool_documentation_present": bool(
            re.search(r"function.calling|tool.calling|tool.use|<tool_call>", body, re.I)
        ),
        "reasoning_mode_review": reasoning,
        "context_tokens_configured": context,
        "custom_code_declared": custom_code,
        "quantization_tag_conflict": tag_quant and artifact == "full_weight_candidate",
        "license_reported": license_value,
        "license_review_class": license_class,
        "license_text_available": node["documents"].get("license", {}).get("status") == "available",
        "metadata_review_status": status,
        "reason_codes": sorted(set(reasons)),
        "evaluation_status": "deferred" if deferred else "needs_review",
        "pending_checks": [
            "license_terms_and_upstream_terms",
            "adapter_and_template_validation",
            "parameter_total_verification",
            "runtime_and_non_thinking_smoke_test",
        ],
        "reviewer": "automated_metadata_review_v1",
        "policy_id": policy["policy_id"],
        "reviewed_at": datetime.now(timezone.utc).isoformat(),
        "evidence": {
            key: {k: v for k, v in doc.items() if k not in ("json", "text")}
            for key, doc in node["documents"].items()
        },
        "source_review_override": node.get("override"),
    }


def review_shortlist(rows, target=48, seed=42):
    """Balanced review queue, not the final statistically selected evaluation cohort."""
    eligible = [
        r
        for r in rows
        if r["metadata_review_status"] == "priority_review" and len(r["family_groups"]) == 1
    ]
    grouped = defaultdict(list)
    for row in eligible:
        grouped[row["family_groups"][0]].append(row)
    for family in grouped:
        grouped[family].sort(
            key=lambda r: hashlib.sha256(
                f"{seed}:{r['size_band']}:{r['model_id']}".encode()
            ).hexdigest()
        )
    selected, parent_counts, size_counts, family_counts = [], Counter(), Counter(), Counter()
    while len(selected) < target:
        progress = False
        for family in sorted(grouped, key=lambda f: (family_counts[f], f)):
            if family_counts[family] >= max(1, target // 4):
                continue
            choices = sorted(
                grouped[family],
                key=lambda r: (
                    size_counts[r["size_band"]],
                    not r.get("publisher_anchor", False),
                    r["license_review_class"] != "standard_license_declared",
                ),
            )
            for row in choices:
                parent = (
                    tuple(row.get("lineage_roots", []))
                    or tuple(row["declared_parents"])
                    or (row["model_id"],)
                )
                if parent_counts[parent] >= 3:
                    continue
                selected.append(row)
                grouped[family].remove(row)
                parent_counts[parent] += 1
                family_counts[family] += 1
                size_counts[row["size_band"]] += 1
                progress = True
                break
            if len(selected) == target:
                break
        if not progress:
            break
    return selected


def write_csv(path, rows):
    if not rows:
        return
    flat = [
        {
            key: json.dumps(value, ensure_ascii=False) if isinstance(value, (list, dict)) else value
            for key, value in row.items()
        }
        for row in rows
    ]
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(flat[0]))
        writer.writeheader()
        writer.writerows(flat)


def main():
    catalog_path = PROJECT_ROOT / "data/processed/hf_model_catalog_latest.json"
    catalog = json.loads(catalog_path.read_text())
    policy = json.loads((PROJECT_ROOT / "config/evaluation_policy.json").read_text())
    anchors = json.loads((PROJECT_ROOT / "config/model_family_rules.json").read_text())["anchors"]
    overrides = json.loads((PROJECT_ROOT / "config/model_lineage_overrides.json").read_text())[
        "overrides"
    ]
    override_index = {(r["model_id"], r["sha"]): r for r in overrides}
    nodes = {}
    for record in catalog:
        path = evidence_path(record["model_id"], record["sha"], EVIDENCE_DIR)
        evidence = json.loads(path.read_text()) if path.exists() else None
        nodes[record["model_id"]] = make_node(record, evidence, override_index)
    # Parent metadata fetched separately is part of the graph, not the candidate population.
    parent_path = PROJECT_ROOT / "data/raw/huggingface/model_review_parents.json"
    if parent_path.exists():
        for record in json.loads(parent_path.read_text())["records"]:
            if record["model_id"] not in nodes:
                nodes[record["model_id"]] = make_node(record)
    edges = []
    for model_id, node in nodes.items():
        for parent in node["parents"]:
            parent_node = nodes.get(parent)
            edges.append(
                {
                    "child_model_id": model_id,
                    "child_revision_observed": node["record"].get("sha"),
                    "parent_model_id": parent,
                    "parent_revision_observed": parent_node["record"].get("sha")
                    if parent_node
                    else None,
                    "parent_reference_source": node["parent_source"],
                    "parent_metadata_available": parent_node is not None,
                    "historical_training_parent_revision_verified": False,
                }
            )
    reviews = []
    for record in catalog:
        if record["preliminary_screen"]["status"] == "reported_size_access_match":
            mapping = map_family(record["model_id"], nodes, anchors)
            reviews.append(review_candidate(nodes[record["model_id"]], mapping, policy))
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUTPUT_DIR / "model_candidate_reviews.json").write_text(
        json.dumps(reviews, indent=2, ensure_ascii=False) + "\n"
    )
    write_csv(OUTPUT_DIR / "model_candidate_reviews.csv", reviews)
    write_csv(OUTPUT_DIR / "model_lineage_edges.csv", edges)
    shortlist = review_shortlist(reviews)
    write_csv(OUTPUT_DIR / "model_review_shortlist.csv", shortlist)
    families = []
    for family in sorted({f for r in reviews for f in r["family_groups"]}):
        subset = [r for r in reviews if family in r["family_groups"]]
        families.append(
            {
                "family_group": family,
                "candidates": len(subset),
                "supported_single_family": sum(
                    len(r["family_groups"]) == 1
                    and r["family_mapping_status"].startswith("supported")
                    for r in subset
                ),
                "priority_review": sum(
                    r["metadata_review_status"] == "priority_review" for r in subset
                ),
                "deferred": sum(r["metadata_review_status"] == "deferred" for r in subset),
                "in_review_shortlist": sum(family in r["family_groups"] for r in shortlist),
            }
        )
    write_csv(OUTPUT_DIR / "model_family_summary.csv", families)
    summary = {
        "candidate_count": len(reviews),
        "review_implementation_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "family_rules_sha256": hashlib.sha256(
            (PROJECT_ROOT / "config/model_family_rules.json").read_bytes()
        ).hexdigest(),
        "lineage_overrides_sha256": hashlib.sha256(
            (PROJECT_ROOT / "config/model_lineage_overrides.json").read_bytes()
        ).hexdigest(),
        "policy_sha256": hashlib.sha256(
            (PROJECT_ROOT / "config/evaluation_policy.json").read_bytes()
        ).hexdigest(),
        "parent_metadata_sha256": hashlib.sha256(parent_path.read_bytes()).hexdigest()
        if parent_path.exists()
        else None,
        "evidence_record_count": sum(len(r["evidence"]) >= 3 for r in reviews),
        "lineage_edge_count": len(edges),
        "source_catalog_sha256": hashlib.sha256(catalog_path.read_bytes()).hexdigest(),
        "metadata_review_status": dict(Counter(r["metadata_review_status"] for r in reviews)),
        "artifact_type": dict(Counter(r["artifact_type"] for r in reviews)),
        "family_mapping_status": dict(Counter(r["family_mapping_status"] for r in reviews)),
        "supported_single_family_count": sum(
            len(r["family_groups"]) == 1 and r["family_mapping_status"].startswith("supported")
            for r in reviews
        ),
        "family_group_count": len(families),
        "priority_review_family_count": sum(f["priority_review"] > 0 for f in families),
        "review_shortlist_count": len(shortlist),
        "shortlist_family_count": len({f for r in shortlist for f in r["family_groups"]}),
        "shortlist_size_bands": dict(Counter(r["size_band"] for r in shortlist)),
        "reason_counts": dict(Counter(reason for r in reviews for reason in r["reason_codes"])),
        "evaluation_approved": 0,
        "limitation": "Source-based metadata review, not runtime validation, historical parent-SHA proof, license clearance or evaluation approval.",
    }
    (OUTPUT_DIR / "review_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
