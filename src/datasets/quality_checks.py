"""Shape-based CPU checks; never execute tools or equate references with correct answers."""

import hashlib
import json
import re
import unicodedata
from collections import Counter
from functools import lru_cache

from jsonschema import SchemaError, validators

from src.datasets.preview_metrics import parsed
from src.datasets.profiling import embedded_tools, fingerprint, normalize_row

SPLITS = {
    "train": "train",
    "training": "train",
    "test": "test",
    "testing": "test",
    "validation": "validation",
    "valid": "validation",
    "val": "validation",
    "dev": "validation",
}
ROLES = {"human": "user", "gpt": "assistant", "function": "tool", "function_call": "assistant"}


def split_label(value):
    return SPLITS.get(str(value).lower())


def file_split(path, declarations):
    """Distinguish inferred filename labels from publisher declarations."""
    labels = {SPLITS[p] for p in re.split(r"[/_.\-]+", path.lower()) if p in SPLITS}
    if len(labels) == 1:
        return next(iter(labels)), "filename_inferred"
    declared = {split_label(s.get("split")) for s in declarations if isinstance(s, dict)} - {None}
    if len(declared) == 1:
        return next(iter(declared)), "single_declared_split"
    return "unknown", "not_established"


def contains_reference(value):
    if isinstance(value, dict):
        return "$ref" in value or any(contains_reference(v) for v in value.values())
    return isinstance(value, list) and any(contains_reference(v) for v in value)


def unsupported_schema_dialect(schema):
    """Native tool dialects are not malformed merely for using dict/float/tuple."""
    if not isinstance(schema, dict):
        return False
    types = schema.get("type")
    types = types if isinstance(types, list) else [types] if types is not None else []
    if any(
        t not in {"object", "array", "string", "number", "integer", "boolean", "null"}
        for t in types
        if isinstance(t, str)
    ):
        return True
    for key in ("properties", "patternProperties", "definitions", "$defs"):
        if isinstance(schema.get(key), dict) and any(
            unsupported_schema_dialect(v) for v in schema[key].values()
        ):
            return True
    for key in (
        "items",
        "additionalProperties",
        "contains",
        "not",
        "if",
        "then",
        "else",
        "propertyNames",
    ):
        value = schema.get(key)
        if unsupported_schema_dialect(value) or (
            isinstance(value, list) and any(unsupported_schema_dialect(v) for v in value)
        ):
            return True
    for key in ("allOf", "anyOf", "oneOf"):
        values = schema.get(key)
        if isinstance(values, list) and any(unsupported_schema_dialect(v) for v in values):
            return True
    return False


@lru_cache(maxsize=1024)
def schema_validator(text):
    schema = json.loads(text)
    # Refuse reference resolution, including remote schemas and recursive local refs.
    if contains_reference(schema):
        return None, "schema_reference_unsupported"
    if unsupported_schema_dialect(schema):
        return None, "parameter_schema_dialect_unsupported"
    if "$schema" in schema and not isinstance(schema["$schema"], str):
        return None, "invalid_parameter_schema"
    cls = validators.validator_for(schema, default=None)
    if cls is None:
        if "$schema" in schema:
            return None, "schema_draft_unsupported"
        cls = validators.Draft202012Validator
    try:
        cls.check_schema(schema)
    except SchemaError:
        return None, "invalid_parameter_schema"
    return cls(schema), None


def tool_definitions(value, issues):
    value = parsed(value)
    if value is None:
        return None
    # Accept explicit single-function and named list wrappers without inventing schemas.
    if isinstance(value, dict):
        if "name" in value or value.get("type") == "function":
            value = [value]
        elif isinstance(value.get("tools"), list):
            value = value["tools"]
        elif isinstance(value.get("functions"), list):
            value = value["functions"]
    if not isinstance(value, list):
        issues["unsupported_tools_container"] += 1
        return None
    tools = {}
    for tool in value:
        if isinstance(tool, dict) and tool.get("type") == "function":
            tool = tool.get("function")
        if (
            not isinstance(tool, dict)
            or not isinstance(tool.get("name"), str)
            or not tool["name"].strip()
        ):
            issues["invalid_tool_definition"] += 1
            continue
        name, schema = tool["name"], tool.get("parameters")
        if name in tools:
            issues["duplicate_tool_name"] += 1
        if not isinstance(schema, dict):
            issues["missing_parameter_schema"] += 1
            tools[name] = (None, "missing_parameter_schema")
            continue
        if len(json.dumps(schema)) > 131072:
            tools[name] = (None, "parameter_schema_size_limit")
        else:
            tools[name] = schema_validator(json.dumps(schema, sort_keys=True))
        if tools[name][1]:
            issues[tools[name][1]] += 1
    return tools


def calls_from(value):
    value = parsed(value)
    if isinstance(value, str) and "<functioncall>" in value:
        try:
            value, _ = json.JSONDecoder().raw_decode(value.split("<functioncall>", 1)[1].lstrip())
        except ValueError:
            return None
    if isinstance(value, dict):
        for key in ("tool_calls", "calls", "function_call"):
            if key in value:
                return calls_from(value[key])
        if "function" in value:
            return calls_from(value["function"])
        if isinstance(value.get("name"), str) and "arguments" in value:
            return [value]
    if isinstance(value, list):
        result = []
        for item in value:
            calls = calls_from(item)
            if calls is None:
                return None
            result.extend(calls)
        return result
    return None


def inspect_row(row):
    """Return transient request/context and aggregate findings, never a gold judgment."""
    counts, issues = Counter(rows=1), Counter()
    if not isinstance(row, dict):
        counts["non_object_rows"] += 1
        return None, None, counts, issues
    counts["object_rows"] += 1
    messages = parsed(row.get("messages", row.get("conversations")))
    tools_value = next((row[k] for k in ("tools", "functions", "function") if k in row), None)
    if isinstance(row.get("chat"), str) and isinstance(row.get("system"), str):
        try:
            normalized = normalize_row(row, "role_transcript")
            messages, tools_value = normalized["messages"], normalized["tools"]
        except ValueError:
            issues["unsupported_chat_structure"] += 1
            counts["conversation_present_rows"] += 1
            counts["conversation_unavailable_rows"] += 1
    if tools_value is None and isinstance(row.get("system"), str):
        extracted = embedded_tools(row["system"])
        tools_value = extracted if extracted else None
    initial, references = [], []
    if messages is not None:
        counts["conversation_present_rows"] += 1
        counts["conversation_inspected_rows"] += 1
        if not isinstance(messages, list) or not all(isinstance(m, dict) for m in messages):
            issues["invalid_messages_container"] += 1
        else:
            counts["conversation_checked_rows"] += 1
            prefix = True
            for message in messages:
                role = ROLES.get(
                    message.get("role", message.get("from")),
                    message.get("role", message.get("from")),
                )
                content = message.get("content", message.get("value"))
                if role not in {"system", "developer", "user", "assistant", "tool", "observation"}:
                    issues["unknown_message_role"] += 1
                if role == "assistant":
                    prefix = False
                    reference = message.get("tool_calls", message.get("function_call", content))
                    if reference is not None and reference != "":
                        references.append(reference)
                if prefix and role == "user":
                    if isinstance(content, str) and content.strip():
                        initial.append(content)
                    else:
                        issues["unsupported_user_content"] += 1
                if tools_value is None and role == "system" and isinstance(content, str):
                    extracted = embedded_tools(content)
                    if extracted:
                        tools_value = extracted
    # BFCL-style nested question turns and common instruction/question formats.
    if not initial:
        for field in ("question", "query", "instruction", "prompt", "request"):
            value = parsed(row.get(field))
            if isinstance(value, str) and value.strip():
                initial = [value]
                if (
                    field == "instruction"
                    and isinstance(row.get("input"), str)
                    and row["input"].strip()
                ):
                    initial.append(row["input"])
                break
            if field == "question" and isinstance(value, list):
                turns = [m for turn in value for m in (turn if isinstance(turn, list) else [turn])]
                if all(isinstance(m, dict) for m in turns):
                    for message in turns:
                        if message.get("role") == "assistant":
                            break
                        if message.get("role") == "user" and isinstance(
                            message.get("content"), str
                        ):
                            initial.append(message["content"])
                    if initial:
                        break
    if issues["invalid_messages_container"]:
        counts["conversation_findings_rows"] += 1
    if any(issues[k] for k in ("unknown_message_role", "unsupported_user_content")):
        counts["conversation_unavailable_rows"] += 1
    tools = tool_definitions(tools_value, issues)
    if tools_value is not None:
        counts["tool_definition_present_rows"] += 1
    if any(
        issues[k]
        for k in (
            "invalid_tool_definition",
            "duplicate_tool_name",
            "missing_parameter_schema",
            "invalid_parameter_schema",
        )
    ):
        counts["tool_schema_findings_rows"] += 1
    if tools is not None:
        counts["tool_schema_checked_rows"] += 1
        if any(
            validator is None
            and reason not in {"invalid_parameter_schema", "missing_parameter_schema"}
            for validator, reason in tools.values()
        ):
            counts["tool_schema_unavailable_rows"] += 1
    for field in (
        "expected_tool_calls",
        "tool_calls",
        "function_call",
        "calls",
        "answer",
        "answers",
        "output",
        "response",
        "target",
        "chosen",
    ):
        if field in row and row[field] is not None and row[field] != "":
            references.append(row[field])
    if references:
        counts["reference_present_rows"] += 1
    parsed_calls = [calls_from(v) for v in references]
    calls = [call for group in parsed_calls if group is not None for call in group]
    if any(group is not None for group in parsed_calls):
        counts["call_reference_parseable_rows"] += 1
    if any(group is None for group in parsed_calls):
        counts["reference_format_unsupported_rows"] += 1
    if calls:
        counts["call_reference_present_rows"] += 1
    if calls and tools is not None:
        counts["call_reference_checked_rows"] += 1
        invalid = False
        unavailable = any(group is None for group in parsed_calls)
        for call in calls:
            if call["name"] not in tools:
                issues["reference_tool_not_offered"] += 1
                invalid = True
                continue
            arguments = parsed(call["arguments"])
            validator, _schema_reason = tools[call["name"]]
            if not isinstance(arguments, dict):
                issues["reference_arguments_not_object"] += 1
                invalid = True
            elif validator is None:
                unavailable = True
                counts["reference_argument_check_unavailable_calls"] += 1
            else:
                counts["reference_argument_checked_calls"] += 1
                if next(validator.iter_errors(arguments), None) is not None:
                    issues["reference_arguments_fail_schema"] += 1
                    invalid = True
        if invalid:
            counts["reference_with_structural_findings_rows"] += 1
        if not unavailable:
            counts["call_reference_fully_checked_rows"] += 1
    if not initial:
        counts["input_unrecognized_rows"] += 1
        return None, None, counts, issues
    counts["recognized_request_rows"] += 1
    # Request-only equality is deliberately separate from tool/context equality.
    context = fingerprint({"initial_user_messages": initial, "tools": parsed(tools_value)})
    return initial, context, counts, issues


def shingles(initial, width=5, max_shingles=8192):
    words = re.findall(r"\w+", unicodedata.normalize("NFC", "\n".join(initial)).casefold())
    if len(words) < 20:
        return None, "short_request"
    if len(words) - width + 1 > max_shingles:
        return None, "request_shingle_limit"
    return {
        hashlib.blake2b(" ".join(words[i : i + width]).encode(), digest_size=8).digest()
        for i in range(len(words) - width + 1)
    }, None
