"""Conservative source adapters for five-dataset offline evaluation. Never execute calls."""

import ast
import json
from collections import Counter

from src.datasets.profiling import fingerprint, normalize_row
from src.evaluation.adapter import messages_for, parse_output
from src.evaluation.bfcl_scorer import score_output
from src.evaluation.execution_bundle import digest


def call_category(calls, tools):
    return "parallel" if len(calls) > 1 else "multiple" if len(tools) > 1 else "simple_python"


def valid_tools(tools):
    if not isinstance(tools, list) or not tools:
        raise ValueError("missing_tools")
    tools = [t.get("function", t) for t in tools]
    names = [t.get("name") for t in tools]
    if any(not isinstance(n, str) or not n for n in names) or len(names) != len(set(names)):
        raise ValueError("invalid_tool_names")
    for tool in tools:
        p = tool.get("parameters")
        if not isinstance(p, dict) or not isinstance(p.get("properties"), dict):
            raise ValueError("invalid_tool_parameters")
        if not isinstance(p.get("required", []), list) or not set(p.get("required", [])).issubset(
            p["properties"]
        ):
            raise ValueError("invalid_required_parameters")
    return tools


def validate_calls(calls, tools):
    if not isinstance(calls, list) or not calls:
        raise ValueError("no_reference_call")
    by_name = {t["name"]: t for t in tools}
    for call in calls:
        if not isinstance(call, dict) or set(call) != {"name", "arguments"}:
            raise ValueError("invalid_reference_call")
        args = call["arguments"]
        tool = by_name.get(call["name"])
        if tool is None or not isinstance(args, dict):
            raise ValueError("unknown_reference_tool")
        params = tool["parameters"]
        if not set(params.get("required", [])).issubset(args) or not set(args).issubset(
            params["properties"]
        ):
            raise ValueError("reference_argument_binding")
    json.dumps(calls, allow_nan=False)
    return calls


def python_reference(text, tools):
    """ToolACE permits spaces in names; scan known names then parse literal kwargs only."""
    text = text.strip()
    if not text.startswith("[") or not text.endswith("]"):
        raise ValueError("unsupported_reference_format")
    remaining, calls = text[1:-1].strip(), []
    names = sorted((t["name"] for t in tools), key=len, reverse=True)
    while remaining:
        name = next(
            (
                n
                for n in names
                if remaining.startswith(n) and remaining[len(n) :].lstrip().startswith("(")
            ),
            None,
        )
        if name is None:
            raise ValueError("unknown_reference_name")
        body = remaining[len(name) :].lstrip()
        quote, escaped, depth, end = None, False, 0, None
        for index, char in enumerate(body):
            if quote:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == quote:
                    quote = None
            elif char in "\"'":
                quote = char
            elif char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
                if depth == 0:
                    end = index + 1
                    break
        if end is None:
            raise ValueError("unclosed_reference_call")
        node = ast.parse("f" + body[:end], mode="eval").body
        if not isinstance(node, ast.Call) or node.args or any(k.arg is None for k in node.keywords):
            raise ValueError("nonliteral_reference_call")
        args = {k.arg: ast.literal_eval(k.value) for k in node.keywords}
        if len(args) != len(node.keywords):
            raise ValueError("duplicate_reference_argument")
        calls.append({"name": name, "arguments": args})
        remaining = body[end:].strip()
        if remaining:
            if not remaining.startswith(","):
                raise ValueError("reference_call_separator")
            remaining = remaining[1:].strip()
            if not remaining:
                raise ValueError("trailing_reference_comma")
    return validate_calls(calls, tools)


def candidate(key, row, position):
    if key in {"glaive", "toolace"}:
        normalized = normalize_row(row, key)
        tools = valid_tools(normalized["tools"])
        turns = normalized["messages"]
        if len(turns) < 2 or turns[0]["role"] != "user" or turns[1]["role"] != "assistant":
            raise ValueError("unsupported_first_turn")
        request, answer = turns[0]["content"], turns[1]["content"].strip()
        if key == "glaive":
            if not answer.startswith("<functioncall>"):
                raise ValueError("no_reference_call")
            answer = answer[len("<functioncall>") :].strip()
            for suffix in ("<|endoftext|>", "</functioncall>"):
                if answer.endswith(suffix):
                    answer = answer[: -len(suffix)].strip()
            try:
                value = json.loads(answer)
            except json.JSONDecodeError:
                # Publisher format is a Python-literal outer dictionary whose arguments
                # are a JSON string. Decode that reference encoding only; no execution.
                value = ast.literal_eval(answer)
            if isinstance(value, dict) and isinstance(value.get("arguments"), str):
                value["arguments"] = json.loads(value["arguments"])
            calls = validate_calls([value], tools)
        else:
            calls = python_reference(answer, tools)
        category = call_category(calls, tools)
    elif key == "apigen":
        tools = valid_tools(
            json.loads(row["tools"]) if isinstance(row["tools"], str) else row["tools"]
        )
        history, calls = [], []
        for turn in row["conversations"]:
            if turn["from"] == "function_call":
                value = json.loads(turn["value"])
                calls = validate_calls(value if isinstance(value, list) else [value], tools)
                break
            if turn["from"] not in {"human", "gpt"}:
                raise ValueError("unexpected_pre_call_observation")
            history.append(
                {
                    "role": "user" if turn["from"] == "human" else "assistant",
                    "content": turn["value"],
                }
            )
        if (
            not calls
            or not history
            or history[-1]["role"] != "user"
            or any(c["name"] == "think" for c in calls)
        ):
            raise ValueError("unsupported_first_tool_action")
        request = (
            "Predict the next tool action for this dialogue. Prior assistant turns are context, not a new response.\n"
            + json.dumps({"policy": row.get("system", ""), "dialogue": history}, ensure_ascii=False)
        )
        category = call_category(calls, tools)
    elif key == "when2call":
        choices = ("direct", "tool_call", "request_for_info", "cannot_answer")
        if set(row["answers"]) != set(choices) or row["correct_answer"] not in choices:
            raise ValueError("invalid_mcq_labels")
        # Rotate option order independently of the correct answer to avoid position bias.
        choices = sorted(choices, key=lambda c: digest([42, row["uuid"], c]))
        letters = dict(zip("ABCD", choices, strict=True))
        original_tools = [json.loads(t) if isinstance(t, str) else t for t in row["tools"]]
        request = (
            "Choose the best next response to the original user's question. Use select_response with the corresponding letter. Do not call the original tools.\n"
            + json.dumps(
                {
                    "question": row["question"],
                    "original_tools": original_tools,
                    "options": {
                        letter: row["answers"][choice] for letter, choice in letters.items()
                    },
                },
                ensure_ascii=False,
            )
        )
        tools = [
            {
                "name": "select_response",
                "description": "Record the best next response option.",
                "parameters": {
                    "type": "object",
                    "properties": {"choice": {"type": "string", "enum": list(letters)}},
                    "required": ["choice"],
                },
            }
        ]
        letter = next(k for k, v in letters.items() if v == row["correct_answer"])
        calls = [{"name": "select_response", "arguments": {"choice": letter}}]
        category = "decision_" + row["correct_answer"]
    else:
        raise ValueError("unknown_source_adapter")
    if not isinstance(request, str) or not request.strip():
        raise ValueError("empty_request")
    item = {
        "id": f"{key}:{position}",
        "category": category,
        "messages": [{"role": "user", "content": request}],
        "tools": tools,
        "gold": calls,
    }
    messages_for(item)
    item["input_fingerprint"] = fingerprint({"messages": item["messages"], "tools": tools})
    return item


def score_reference(item, output, metric):
    if metric == "bfcl_ast_strict_json":
        return score_output(item, output)
    try:
        calls = parse_output(output)
    except ValueError:
        return {
            "passed": False,
            "parseable": False,
            "has_call": None,
            "error_type": "output_format",
        }
    expected = [{c["name"]: c["arguments"]} for c in item["gold"]]

    # Sorted canonical JSON preserves types, duplicate calls and list argument order.
    def encode(values):
        return Counter(
            json.dumps(v, sort_keys=True, ensure_ascii=False, allow_nan=False) for v in values
        )

    passed = encode(calls) == encode(expected)
    return {
        "passed": passed,
        "parseable": True,
        "has_call": bool(calls),
        "error_type": None if passed else "reference_mismatch",
    }
