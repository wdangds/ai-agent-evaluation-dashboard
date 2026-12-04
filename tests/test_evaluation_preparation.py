"""Offline tests for held-out selection, strict scoring and immutable preparation."""

import hashlib
import json
from copy import deepcopy

import pytest

from src.evaluation import bfcl_scorer
from src.evaluation import prepare as workflow
from src.evaluation.adapter import messages_for, parse_output
from src.evaluation.frozen_bundle import json_lines, json_text, verify_frozen, write_frozen
from src.evaluation.sampling import candidate, select_shared
from src.evaluation.validate_scorer import validate_scorer


class Tokenizer:
    def __init__(self, long=False):
        self.long = long

    def apply_chat_template(self, messages, **kwargs):
        assert kwargs["tokenize"] is False and kwargs["add_generation_prompt"] is True
        assert "ground_truth" not in json.dumps(messages)
        return json.dumps(messages)

    def __call__(self, text, **kwargs):
        assert kwargs == {"add_special_tokens": False}
        return {"input_ids": [1] * (9000 if self.long and "LONG" in text else 20)}


def pool(per_category=51):
    result = []
    for category in ("simple_python", "multiple", "parallel", "irrelevance"):
        for i in range(per_category):
            row = {
                "id": f"{category}_{i}",
                "question": [[{"role": "user", "content": f"Synthetic {category} request {i}"}]],
                "function": [
                    {
                        "name": "add",
                        "parameters": {
                            "type": "dict",
                            "properties": {"a": {"type": "integer"}},
                            "required": ["a"],
                        },
                    }
                ],
            }
            result.append(candidate(row, category, [{"add": {"a": [1]}}]))
    return result


@pytest.fixture
def design():
    protocol, models, _ = workflow.read_protocol(workflow.PROTOCOL)
    return protocol, models, {m["key"]: Tokenizer() for m in models}


def test_synthetic_scorer_cases_and_upstream_bytes():
    result = validate_scorer()
    assert result["status"] == "passed" and result["cases_passed"] == result["cases_total"] == 27
    assert result["upstream"]["revision"] == "f7cf7359b7ac615a0b294831c5ba2bc95ee4a000"
    assert "differs" in result["abstention_rule"]


@pytest.mark.parametrize(
    "output",
    [
        "[]",
        '{"calls":[],"calls":[]}',
        '{"calls":[{"name":"x","arguments":{"x":NaN}}]}',
        '{"calls":[{"name":"x","arguments":{"x":1e999}}]}',
        '```json\n{"calls":[]}\n```',
        '{"calls":[],"other":0}',
    ],
)
def test_ambiguous_or_repaired_outputs_are_rejected(output):
    with pytest.raises(ValueError):
        parse_output(output)


def test_checker_infrastructure_errors_are_not_model_failures(monkeypatch):
    def broken(*_args):
        raise RuntimeError("scorer bug")

    monkeypatch.setattr(bfcl_scorer, "load_checker", lambda: (broken, "python"))
    with pytest.raises(RuntimeError, match="scorer bug"):
        bfcl_scorer.score_output(pool()[0], '{"calls":[]}')


def test_shared_selection_is_order_invariant_and_matches_declared_seed(design):
    protocol, models, tokenizers = design
    candidates = pool()
    selected, prompts, _, stats = select_shared(candidates, models, tokenizers, protocol)
    reversed_selected = select_shared(list(reversed(candidates)), models, tokenizers, protocol)[0]
    assert [r["id"] for r in selected] == [r["id"] for r in reversed_selected]
    assert stats["selected_by_category"] == {c: 50 for c in protocol["categories"]}
    assert stats["planned_generations"] == 400
    expected = sorted(
        [r["id"] for r in candidates if r["category"] == "simple_python"],
        key=lambda key: (hashlib.sha256(f"42:simple_python:{key}".encode()).hexdigest(), key),
    )[:50]
    assert [r["id"] for r in selected[:50]] == expected
    assert [r["id"] for r in prompts["smollm2"]] == [r["id"] for r in prompts["granite33"]]


def test_context_exclusion_uses_both_models_before_selection(design):
    protocol, models, tokenizers = design
    candidates = pool()
    candidates[0]["messages"][0]["content"] = "LONG"
    tokenizers["granite33"] = Tokenizer(long=True)
    selected, _, excluded, _ = select_shared(candidates, models, tokenizers, protocol)
    assert candidates[0]["id"] not in {r["id"] for r in selected}
    assert excluded[0]["reason"] == "shared_context_budget"
    assert excluded[0]["input_tokens"] == {"smollm2": 20, "granite33": 9000}


def test_duplicate_inputs_and_insufficient_pool_fail_deterministically(design):
    protocol, models, tokenizers = design
    candidates = pool()
    duplicate = deepcopy(candidates[0])
    duplicate["id"] = "duplicate-extra"
    selected, _, excluded, stats = select_shared(
        candidates + [duplicate], models, tokenizers, protocol
    )
    assert stats["eligible_rows"] == 204 and len(selected) == 200
    assert any(r["reason"] == "duplicate_input" for r in excluded)
    with pytest.raises(ValueError, match="Insufficient common pool"):
        select_shared(pool(49), models, tokenizers, protocol)
    with pytest.raises(ValueError, match="Duplicate native IDs"):
        select_shared(candidates + [candidates[0]], models, tokenizers, protocol)


def test_gold_and_role_integrity_checks():
    row = {"id": "dev", "question": [[{"role": "assistant", "content": "leak"}]], "function": []}
    with pytest.raises(ValueError):
        candidate(row, "simple_python", [])
    item = pool()[0]
    item["messages"][0]["role"] = "assistant"
    with pytest.raises(ValueError):
        messages_for(item)


def synthetic_artifacts(design):
    protocol, models, tokenizers = design
    selected, prompts, excluded, stats = select_shared(pool(), models, tokenizers, protocol)
    artifacts = {
        "items.jsonl": json_lines([{k: v for k, v in r.items() if k != "gold"} for r in selected]),
        "gold.jsonl": json_lines(
            [{"id": r["id"], "category": r["category"], "gold": r["gold"]} for r in selected]
        ),
        "exclusions.jsonl": json_lines(excluded),
        "preparation_report.json": json_text(stats),
        "scorer_validation.json": json_text(validate_scorer()),
        **{f"prompts-{key}.jsonl": json_lines(rows) for key, rows in prompts.items()},
    }
    payload = {
        "protocol": protocol,
        "models": models,
        "selected_ids": [r["id"] for r in selected],
        "selection": stats,
    }
    return payload, artifacts


def test_frozen_write_replay_and_tamper_detection(tmp_path, design):
    payload, artifacts = synthetic_artifacts(design)
    directory = write_frozen(tmp_path, payload, artifacts)
    assert verify_frozen(directory)["planned_generations"] == 400
    assert write_frozen(tmp_path, payload, artifacts) == directory
    (directory / "gold.jsonl").write_text("{}\n")
    with pytest.raises(ValueError, match="integrity"):
        verify_frozen(directory)
    with pytest.raises(ValueError):
        write_frozen(tmp_path, payload, artifacts)


def test_semantically_bad_bundle_is_not_promoted(tmp_path, design):
    payload, artifacts = synthetic_artifacts(design)
    items = [json.loads(line) for line in artifacts["items.jsonl"].splitlines()]
    items[0]["gold"] = "should not be present"
    artifacts["items.jsonl"] = json_lines(items)
    with pytest.raises(ValueError, match="leaked"):
        write_frozen(tmp_path, payload, artifacts)
    assert list(tmp_path.iterdir()) == []


def test_pipeline_does_not_promote_on_preparation_failure(tmp_path, monkeypatch):
    output = tmp_path / "output"
    output.mkdir()
    pointer = output / "latest_prepared.json"
    pointer.write_text("previous successful preparation")

    def broken(*_args, **_kwargs):
        raise RuntimeError("tokenizer failed")

    monkeypatch.setattr(workflow, "tokenizer_bundle", broken)
    monkeypatch.setattr(workflow, "source_pool", lambda *_args: (pool(), [], {"units": []}))
    with pytest.raises(RuntimeError, match="tokenizer failed"):
        workflow.prepare(output_dir=output, cache_dir=tmp_path / "cache")
    assert pointer.read_text() == "previous successful preparation"


def test_vendor_hash_mismatch_is_detected(tmp_path):
    from shutil import copytree

    copytree(bfcl_scorer.VENDOR, tmp_path / "vendor")
    (tmp_path / "vendor/ast_checker.py").write_text("changed")
    with pytest.raises(ValueError, match="integrity"):
        bfcl_scorer.upstream_provenance(tmp_path / "vendor")


def test_protocol_settings_and_artifact_inventory_cannot_drift(tmp_path, design):
    protocol, _, _ = design
    changed = deepcopy(protocol)
    changed["generation"]["max_new_tokens"] = 1024
    path = tmp_path / "protocol.json"
    path.write_text(json.dumps(changed))
    with pytest.raises(ValueError, match="generation settings"):
        workflow.read_protocol(path)
    payload, artifacts = synthetic_artifacts(design)
    del artifacts["gold.jsonl"]
    with pytest.raises(ValueError, match="inventory"):
        write_frozen(tmp_path / "output", payload, artifacts)
