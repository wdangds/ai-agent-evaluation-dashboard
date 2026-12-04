"""Family ancestry and artifact-review regressions on small synthetic evidence."""

import pytest

from src.models.review import (
    classify_artifact,
    make_node,
    map_family,
    review_candidate,
    review_shortlist,
)

ANCHORS = [
    {"family_group": "SmolLM", "publisher_id_pattern": r"^HuggingFaceTB/SmolLM"},
    {"family_group": "Llama", "publisher_id_pattern": r"^meta-llama/Llama"},
]
POLICY = {"policy_id": "test", "pilot": {"context_tokens": 8192}}


def node(model_id="example/Model-Instruct", parents=None, config=None, tags=None):
    record = {
        "model_id": model_id,
        "sha": "revision",
        "parameter_count_reported": 1000000000,
        "tags": tags or [],
        "license_reported": "apache-2.0",
        "base_model_reported": parents,
        "config_metadata": {"tokenizer_config": {"chat_template": "assistant message template"}},
    }
    evidence = {
        "documents": {
            "config": {
                "status": "available",
                "json": config
                or {
                    "model_type": "llama",
                    "architectures": ["LlamaForCausalLM"],
                    "max_position_embeddings": 8192,
                },
            },
            "card": {
                "status": "available",
                "sha256": "cardhash",
                "text": "Instruction-tuned model. tokenizer.apply_chat_template(messages)",
            },
            "repository": {
                "status": "available",
                "json": {"siblings": [{"rfilename": "model.safetensors"}]},
            },
        }
    }
    return make_node(record, evidence)


def test_architecture_does_not_override_publisher_lineage():
    base = node("HuggingFaceTB/SmolLM2-1.7B")
    child = node("example/Derivative", [base["record"]["model_id"]])
    graph = {n["record"]["model_id"]: n for n in [base, child]}
    result = map_family("example/Derivative", graph, ANCHORS)
    assert result["families"] == ["SmolLM"]
    assert result["status"] == "supported_declared_lineage"


def test_unknown_parent_is_not_inferred_from_name_or_architecture():
    child = node("community/Llama-Variant", ["missing/Parent"])
    result = map_family("community/Llama-Variant", {"community/Llama-Variant": child}, ANCHORS)
    assert result["families"] == []
    assert "parent_not_in_snapshot" in result["issues"]


def test_merge_preserves_multiple_families():
    nodes = [node("HuggingFaceTB/SmolLM2-1.7B"), node("meta-llama/Llama-3.2-1B")]
    merge = node("example/Merge", [n["record"]["model_id"] for n in nodes])
    graph = {n["record"]["model_id"]: n for n in [*nodes, merge]}
    result = map_family("example/Merge", graph, ANCHORS)
    assert result["status"] == "mixed_family"
    assert result["families"] == ["Llama", "SmolLM"]


def test_cycle_does_not_recurse_forever_or_invent_root():
    graph = {"a/model": node("a/model", ["b/model"]), "b/model": node("b/model", ["a/model"])}
    result = map_family("a/model", graph, ANCHORS)
    assert result["status"] == "unresolved"
    assert "lineage_cycle" in result["issues"]


@pytest.mark.parametrize(
    "config,expected",
    [
        ({"quantization_config": {"bits": 4}}, "quantized_artifact"),
        ({"model_type": "qwen3_moe", "num_experts": 64}, "mixture_of_experts"),
        ({"vision_config": {"hidden_size": 128}}, "multimodal_or_conditional"),
    ],
)
def test_structured_config_overrides_text_generation_tag(config, expected):
    assert classify_artifact(node(config=config))[0] == expected


def test_adapter_inventory_is_not_mistaken_for_full_checkpoint():
    candidate = node()
    candidate["documents"]["repository"]["json"]["siblings"].append(
        {"rfilename": "adapter_config.json"}
    )
    assert classify_artifact(candidate)[0] == "adapter_artifact"


def test_quantized_export_tag_is_a_conflict_not_proof_main_weights_are_quantized():
    candidate = node(
        "HuggingFaceTB/SmolLM2-Instruct", tags=["base_model:quantized:HuggingFaceTB/SmolLM2"]
    )
    assert classify_artifact(candidate)[0] == "full_weight_candidate"
    result = review_candidate(
        candidate,
        map_family(
            candidate["record"]["model_id"], {candidate["record"]["model_id"]: candidate}, ANCHORS
        ),
        POLICY,
    )
    assert result["metadata_review_status"] == "needs_review"
    assert "M_QUANTIZATION_EVIDENCE_CONFLICT" in result["reason_codes"]


def test_base_checkpoint_with_chat_template_is_not_approved_as_instruction_tuned():
    candidate = node("HuggingFaceTB/SmolLM-Base")
    result = review_candidate(
        candidate,
        map_family(
            candidate["record"]["model_id"], {candidate["record"]["model_id"]: candidate}, ANCHORS
        ),
        POLICY,
    )
    assert result["instruction_evidence_status"] == "base_checkpoint"
    assert result["evaluation_status"] == "deferred"


def test_short_context_stays_deferred_and_nothing_gets_evaluation_approval():
    candidate = node("HuggingFaceTB/SmolLM-Instruct", config={"max_position_embeddings": 4096})
    result = review_candidate(
        candidate,
        {
            "families": ["SmolLM"],
            "status": "supported_publisher_anchor",
            "roots": [],
            "paths": [],
            "issues": [],
        },
        POLICY,
    )
    assert "M_CONTEXT_TOO_SHORT" in result["reason_codes"]
    assert result["evaluation_status"] == "deferred"


def test_source_override_requires_matching_revision_and_content_hash():
    original = node()
    record = original["record"]
    evidence = {"documents": original["documents"]}
    override = {
        "card_sha256": "differenthash",
        "required_card_text": "Instruction-tuned",
        "parents": ["meta-llama/Llama-3.2-1B"],
    }
    candidate = make_node(record, evidence, {(record["model_id"], record["sha"]): override})
    assert candidate["override"] is None
    assert candidate["parents"] == []


def test_review_shortlist_caps_shared_parent_and_family():
    rows = []
    for family in ["A", "B", "C", "D"]:
        for number in range(10):
            rows.append(
                {
                    "model_id": f"{family}/{number}",
                    "family_groups": [family],
                    "metadata_review_status": "priority_review",
                    "size_band": "small",
                    "license_review_class": "standard_license_declared",
                    "declared_parents": [f"{family}/parent"],
                }
            )
    selected = review_shortlist(rows, target=16)
    assert len(selected) == 12  # Three per exact parent; no artificial quota filling.
    assert selected == review_shortlist(rows, target=16)


def test_thinking_only_warning_overrides_a_mentioned_thinking_flag():
    candidate = node("HuggingFaceTB/SmolLM-Thinking")
    candidate["card_text"] = (
        "This model supports only thinking mode. enable_thinking=True is no longer required. tokenizer.apply_chat_template(messages)"
    )
    result = review_candidate(
        candidate,
        {
            "families": ["SmolLM"],
            "status": "supported_publisher_anchor",
            "roots": [],
            "paths": [],
            "issues": [],
        },
        POLICY,
    )
    assert result["reasoning_mode_review"] == "reasoning_track_review"
    assert result["metadata_review_status"] == "deferred"
