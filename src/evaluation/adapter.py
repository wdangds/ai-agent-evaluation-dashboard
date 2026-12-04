"""Versioned prompted JSON interface. Never repair or execute generated calls."""

import json

ADAPTER_ID = "prompted-json-calls-v1"
INSTRUCTION = (
    "Choose tools to satisfy the user request. Return only one JSON object with exactly "
    'one key, "calls", containing a list. Each call must have exactly "name" (the exact '
    'available function name) and "arguments" (a JSON object). Preserve function names '
    "including dots. Use JSON values for arguments. If no available tool can satisfy "
    'the request, or required information is missing, return {"calls": []}. '
    "Do not invent tools, execute calls, report results, or include explanations, "
    "markdown fences, or reasoning. Available function definitions:\n"
)


def messages_for(item):
    """Original BFCL user messages plus the same serialized tools/instruction for both models."""
    messages = item["messages"]
    if not messages or any(
        m.get("role") != "user" or not isinstance(m.get("content"), str) for m in messages
    ):
        raise ValueError("This single-turn protocol accepts user messages only")
    return [
        {
            "role": "system",
            "content": INSTRUCTION
            + json.dumps(item["tools"], ensure_ascii=False, sort_keys=True, allow_nan=False),
        },
        *messages,
    ]


def parse_output(output):
    """Strict schema, finite JSON, no duplicate keys, no fallback parser or coercion."""
    if not isinstance(output, str) or len(output) > 65536:
        raise ValueError("Output must be a bounded JSON string")

    def pairs(values):
        result = {}
        for key, value in values:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result

    def nonfinite(_value):
        raise ValueError("Non-finite JSON value")

    try:
        value = json.loads(output, object_pairs_hook=pairs, parse_constant=nonfinite)
        # Reject finite-looking exponents that overflow Python's float as well.
        json.dumps(value, allow_nan=False)
    except (ValueError, TypeError, RecursionError):
        raise ValueError("Invalid or ambiguous JSON") from None
    if (
        not isinstance(value, dict)
        or set(value) != {"calls"}
        or not isinstance(value["calls"], list)
    ):
        raise ValueError("Expected exactly a calls-list envelope")
    if len(value["calls"]) > 128:
        raise ValueError("Too many calls")
    for call in value["calls"]:
        if (
            not isinstance(call, dict)
            or set(call) != {"name", "arguments"}
            or not isinstance(call["name"], str)
            or not call["name"]
            or not isinstance(call["arguments"], dict)
        ):
            raise ValueError("Invalid call schema")
    return [{call["name"]: call["arguments"]} for call in value["calls"]]
