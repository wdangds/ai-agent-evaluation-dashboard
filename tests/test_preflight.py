"""Development fixtures and protocol boundaries; no model downloads in tests."""

import json

from src.evaluation.preflight import json_object_output, load_inputs, messages_for


def test_preflight_inputs_are_pinned_and_separate_from_benchmark():
    manifest, fixtures, _ = load_inputs()
    assert len({model["family_group"] for model in manifest["models"]}) == 3
    assert manifest["interface"] == "prompted"
    assert manifest["max_new_tokens"] == 128
    assert all(task["id"].startswith("dev_") for task in fixtures["tasks"])
    assert all(model["status"] == "development_preflight_candidate" for model in manifest["models"])


def test_prompt_keeps_available_tools_and_request_together():
    _, fixtures, _ = load_inputs()
    task = fixtures["tasks"][1]
    messages = messages_for(task)
    user = json.loads(messages[1]["content"])
    assert user["tools"] == task["tools"]
    assert user["request"] == task["request"]


def test_parseability_does_not_imply_correctness():
    assert json_object_output('{"wrong_key": "wrong answer"}')
    assert not json_object_output('```json\n{"calls": []}\n```')
    assert not json_object_output("[]")
