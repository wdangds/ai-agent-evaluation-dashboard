"""Focused source-reference and frozen-suite checks; no model generation or network."""

import json

import pytest

from src.evaluation.suite_datasets import candidate, python_reference, score_reference

TOOLS = [
    {
        "name": "Tool with spaces",
        "parameters": {
            "type": "object",
            "properties": {"value": {"type": "string"}},
            "required": ["value"],
        },
    }
]


def test_toolace_literal_reference_and_strict_score():
    calls = python_reference('[Tool with spaces(value="a(b)")]', TOOLS)
    assert calls == [{"name": "Tool with spaces", "arguments": {"value": "a(b)"}}]
    item = {"gold": calls}
    assert score_reference(item, json.dumps({"calls": calls}), "exact_reference_call_multiset")[
        "passed"
    ]
    assert not score_reference(
        item, json.dumps({"calls": calls * 2}), "exact_reference_call_multiset"
    )["passed"]
    assert not score_reference(
        item, '```json\n{"calls": []}\n```', "exact_reference_call_multiset"
    )["parseable"]
    with pytest.raises((ValueError, SyntaxError)):
        python_reference('[Tool with spaces(value=__import__("os"))]', TOOLS)


def test_when2call_choice_mapping_does_not_leak_correct_label():
    row = {
        "uuid": "test",
        "question": "Need help",
        "tools": [],
        "correct_answer": "request_for_info",
        "answers": {
            "direct": "Done",
            "tool_call": "Call it",
            "request_for_info": "Which date?",
            "cannot_answer": "Unavailable",
        },
    }
    item = candidate("when2call", row, 1)
    prompt = item["messages"][0]["content"]
    assert '"correct_answer"' not in prompt
    assert '"target_tool"' not in prompt
    option = item["gold"][0]["arguments"]["choice"]
    assert json.loads(prompt.split("\n", 1)[1])["options"][option] == "Which date?"
    assert item["category"] == "decision_request_for_info"


def test_apigen_preserves_policy_and_prior_dialogue_but_not_target_or_future():
    tools = [
        {
            "name": "get",
            "parameters": {"properties": {"id": {"type": "string"}}, "required": ["id"]},
        }
    ]
    row = {
        "tools": json.dumps(tools),
        "system": "Use the user's identifier",
        "conversations": [
            {"from": "human", "value": "Look up"},
            {"from": "gpt", "value": "Which ID?"},
            {"from": "human", "value": "abc"},
            {"from": "function_call", "value": '{"name":"get","arguments":{"id":"abc"}}'},
            {"from": "observation", "value": "FUTURE RESULT"},
        ],
    }
    item = candidate("apigen", row, 2)
    text = item["messages"][0]["content"]
    assert "Which ID?" in text and "Use the user's identifier" in text
    assert "FUTURE RESULT" not in text and "function_call" not in text
    assert item["gold"] == [{"name": "get", "arguments": {"id": "abc"}}]


def test_glaive_decodes_publisher_literal_and_json_argument_encoding():
    row = {
        "system": "Functions: " + json.dumps(TOOLS),
        "chat": 'USER: Get value abc\n\nASSISTANT: <functioncall> {"name": "Tool with spaces", "arguments": \'{"value": "abc"}\'} <|endoftext|>',
    }
    item = candidate("glaive", row, 1)
    assert item["gold"] == [{"name": "Tool with spaces", "arguments": {"value": "abc"}}]


def test_suite_result_store_uses_frozen_variable_category_denominators():
    from collections import Counter
    from copy import deepcopy

    from src.evaluation.execution_bundle import digest
    from src.evaluation.result_store import validate
    from src.evaluation.score_results import wilson
    from tests.test_result_collection import reseal

    # Reuse only the public shape of a case, with synthetic complete zero scores.
    template = {
        "model_key": "m0",
        "item_id": "item0",
        "category": "simple_python",
        "state": "completed",
        "passed": False,
        "parseable": True,
        "error_type": "synthetic",
        "attempt_count": 1,
        "record_sha256": "a" * 64,
        "output_sha256": "b" * 64,
        "input_tokens": 10,
        "output_tokens": 10,
        "generation_seconds": 1.0,
        "first_generation_in_process": False,
        "peak_cuda_allocated_bytes": 1,
        "peak_cuda_reserved_bytes": 1,
    }
    base = [
        {**template, "item_id": f"item{i}", "category": "simple_python" if i < 300 else "multiple"}
        for i in range(500)
    ]
    counts = dict(Counter(r["category"] for r in base))
    groups = {
        c: {
            "expected": n,
            "captured": n,
            "passed": 0,
            "parseable": n,
            "accuracy": 0.0,
            "wilson_95_interval": wilson(0, n),
        }
        for c, n in counts.items()
    }
    keys = [f"m{i}" for i in range(10)]
    report = {
        "schema": "agent-scored-collection-v1",
        "sample": {
            "design": "five-dataset-ten-checkpoint-v1",
            "categories": list(counts),
            "category_counts": counts,
            "selected_ids_sha256": digest([r["item_id"] for r in base]),
            "selected_categories_sha256": digest(
                [{"id": r["item_id"], "category": r["category"]} for r in base]
            ),
        },
        "scorer_id": "training-reference-call-multiset-v1",
        "models": [
            {
                "model_key": k,
                "execution_id": "execution",
                "summary": {
                    "status": "complete",
                    "accuracy": 0.0,
                    "coverage": 1.0,
                    "states": {"completed": 500},
                    "categories": deepcopy(groups),
                },
            }
            for k in keys
        ],
        "sources": [{"execution_id": "execution", "model_keys": keys}],
        "expected_cases": 5000,
        "captured_cases": 5000,
        "complete": True,
    }
    bundle = reseal(
        {"report": report, "cases": [{**r, "model_key": k} for k in keys for r in base]}
    )
    assert validate(bundle)[0]["expected_cases"] == 5000
    report["sample"]["category_counts"]["multiple"] = 201
    reseal(bundle)
    with pytest.raises(ValueError, match="suite sample design"):
        validate(bundle)
