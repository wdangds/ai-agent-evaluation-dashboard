"""Streaming source adapters and descriptive statistics; never execute dataset tools."""

import hashlib
import json
import math
import re
import unicodedata
from collections import Counter


def canonical(value):
    if isinstance(value, str):
        return " ".join(unicodedata.normalize("NFC", value).split())
    if isinstance(value, list):
        return [canonical(item) for item in value]
    if isinstance(value, dict):
        return {key: canonical(item) for key, item in sorted(value.items())}
    return value


def fingerprint(value):
    return hashlib.sha256(
        json.dumps(canonical(value), ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def distribution(values):
    values = sorted(values)

    def percentile(fraction):
        index = (len(values) - 1) * fraction
        low, high = math.floor(index), math.ceil(index)
        return values[low] + (values[high] - values[low]) * (index - low)

    return {
        "n": len(values),
        **(
            {
                "p50": percentile(0.5),
                "p90": percentile(0.9),
                "p95": percentile(0.95),
                "max": values[-1],
            }
            if values
            else {"p50": None, "p90": None, "p95": None, "max": None}
        ),
    }


def iter_rows(path, file_format):
    """Yield (1-based position, parsed value, error). JSON arrays are streamed."""
    with path.open(encoding="utf-8") as stream:
        if file_format == "jsonl":
            for position, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                try:
                    yield position, json.loads(line), None
                except ValueError:
                    yield position, None, "malformed_json"
            return
        if file_format != "json_array":
            raise ValueError(f"Unsupported file format: {file_format}")
        decoder = json.JSONDecoder()
        buffer, eof, position = "", False, 0

        def refill():
            nonlocal buffer, eof
            chunk = stream.read(65536)
            buffer += chunk
            eof = not chunk

        refill()
        buffer = buffer.lstrip()
        if not buffer.startswith("["):
            raise ValueError("Expected a top-level JSON array")
        buffer = buffer[1:]
        need_comma = False
        after_comma = False
        while True:
            buffer = buffer.lstrip()
            if not buffer and not eof:
                refill()
                continue
            if buffer.startswith("]"):
                if after_comma:
                    raise ValueError("Trailing comma in JSON array")
                tail = buffer[1:] + stream.read()
                if tail.strip():
                    raise ValueError("Trailing content after JSON array")
                return
            if need_comma:
                if not buffer.startswith(","):
                    raise ValueError("Missing comma in JSON array")
                buffer = buffer[1:]
                need_comma, after_comma = False, True
                continue
            try:
                value, end = decoder.raw_decode(buffer)
                # Numbers can be split at a chunk boundary; wait for their delimiter.
                if end == len(buffer) and not eof:
                    refill()
                    continue
            except ValueError:
                if eof or len(buffer) > 16 * 1024 * 1024:
                    raise ValueError("Malformed, incomplete or oversized JSON array item") from None
                refill()
                continue
            position += 1
            yield position, value, None
            buffer = buffer[end:]
            need_comma, after_comma = True, False


def embedded_tools(text):
    """Read JSON tool objects embedded in system text; no eval or code execution."""
    decoder = json.JSONDecoder()
    tools, cursor = [], 0
    for match in re.finditer(r"[\[{]", text):
        if match.start() < cursor:
            continue
        try:
            value, end = decoder.raw_decode(text[match.start() :])
        except ValueError:
            continue
        cursor = match.start() + end
        candidates = value if isinstance(value, list) else [value]
        tools.extend(item for item in candidates if isinstance(item, dict) and "name" in item)
    return tools


def normalize_row(row, adapter):
    if not isinstance(row, dict):
        raise ValueError("row_not_object")
    if adapter == "bfcl":
        identifier = row.get("id")
        if not isinstance(identifier, str) or not identifier:
            raise ValueError("missing_native_id")
        question, tools = row.get("question"), row.get("function")
        if not isinstance(question, list) or not isinstance(tools, list):
            raise ValueError("missing_question_or_functions")
        messages = []
        for turn in question:
            if not isinstance(turn, list):
                raise ValueError("invalid_question_turn")
            messages.extend(turn)
        system, reference = "", False
    elif adapter == "toolace":
        system, messages = row.get("system"), row.get("conversations")
        if not isinstance(system, str) or not isinstance(messages, list):
            raise ValueError("missing_system_or_conversations")
        if not all(isinstance(item, dict) for item in messages):
            raise ValueError("invalid_message")
        messages = [
            {"role": item.get("from"), "content": item.get("value")}
            for item in messages
            if isinstance(item, dict)
        ]
        tools, identifier = embedded_tools(system), None
        reference = any(item["role"] == "assistant" and item["content"] for item in messages)
    elif adapter == "glaive":
        system, chat = row.get("system"), row.get("chat")
        if not isinstance(system, str) or not isinstance(chat, str):
            raise ValueError("missing_system_or_chat")
        parts = re.split(r"(?:^|\n\s*\n)(USER|ASSISTANT|FUNCTION RESPONSE):\s*", chat)
        messages = [
            {
                "role": {"USER": "user", "ASSISTANT": "assistant", "FUNCTION RESPONSE": "tool"}[
                    parts[i]
                ],
                "content": parts[i + 1],
            }
            for i in range(1, len(parts) - 1, 2)
        ]
        tools, identifier = embedded_tools(system), None
        reference = any(item["role"] == "assistant" and item["content"] for item in messages)
    else:
        raise ValueError(f"Unknown adapter: {adapter}")
    if any(
        not isinstance(item, dict)
        or not isinstance(item.get("content"), str)
        or not isinstance(item.get("role"), str)
        for item in messages
    ):
        raise ValueError("invalid_message")
    initial = []
    for item in messages:
        if item["role"] == "assistant":
            break
        initial.append(item)
    if not any(item["role"] == "user" and item["content"].strip() for item in initial):
        raise ValueError("missing_initial_user_request")
    if any(
        not isinstance(tool, dict)
        or not isinstance(tool.get("name"), str)
        or not isinstance(tool.get("parameters"), dict)
        for tool in tools
    ):
        raise ValueError("invalid_tool_structure")
    return {
        "id": identifier,
        "initial": initial,
        "messages": messages,
        "tools": tools,
        "system": system,
        "reference": bool(reference),
    }


def profile_file(path, unit, output, tokenizer=None, gold=None):
    counts, schema, issue_counts = Counter(), Counter(), Counter()
    lengths = {
        key: []
        for key in (
            "initial_input_characters",
            "conversation_characters",
            "tool_count",
            "message_count",
            "required_arguments_per_tool",
            "initial_input_tokens",
        )
    }
    ids, inputs, records, observed_gold = set(), set(), set(), set()
    output.mkdir(parents=True, exist_ok=True)
    with (
        (output / "issues.jsonl").open("w") as issues,
        (output / "row_index.jsonl").open("w") as index,
    ):

        def issue(position, reason):
            issue_counts[reason] += 1
            issues.write(json.dumps({"position": position, "reason": reason}) + "\n")

        for position, row, error in iter_rows(path, unit["format"]):
            counts["rows_seen"] += 1
            if error:
                issue(position, error)
                counts["invalid_rows"] += 1
                continue
            counts["json_parsed_rows"] += 1
            if isinstance(row, dict):
                schema.update(f"{key}:{type(value).__name__}" for key, value in row.items())
            try:
                item = normalize_row(row, unit["adapter"])
            except ValueError as error:
                issue(position, str(error))
                counts["invalid_rows"] += 1
                continue
            counts["valid_rows"] += 1
            identifier = item["id"] or f"row:{position}"
            if identifier in ids:
                counts["duplicate_id_rows"] += 1
                issue(position, "duplicate_id")
            ids.add(identifier)
            payload = {"messages": item["initial"], "tools": item["tools"]}
            text = json.dumps(payload, sort_keys=True, ensure_ascii=False)
            input_hash = fingerprint(payload)
            record_hash = fingerprint({key: value for key, value in row.items() if key != "id"})
            counts["duplicate_initial_input_rows"] += int(input_hash in inputs)
            counts["duplicate_record_rows"] += int(record_hash in records)
            inputs.add(input_hash)
            records.add(record_hash)
            if gold is not None:
                reference = identifier in gold
                if reference:
                    observed_gold.add(identifier)
                else:
                    issue(position, "missing_gold_id")
            else:
                reference = (
                    item["reference"] or unit.get("reference_kind") == "category_no_call_rule"
                )
            counts["reference_present_rows"] += int(reference)
            lengths["initial_input_characters"].append(len(text))
            lengths["conversation_characters"].append(
                len(item["system"]) + sum(len(message["content"]) for message in item["messages"])
            )
            lengths["tool_count"].append(len(item["tools"]))
            lengths["message_count"].append(len(item["messages"]))
            counts["empty_tool_rows"] += int(not item["tools"])
            for tool in item["tools"]:
                parameters = tool["parameters"]
                required, properties = (
                    parameters.get("required", []),
                    parameters.get("properties", {}),
                )
                if (
                    not isinstance(required, list)
                    or not all(isinstance(key, str) for key in required)
                    or not isinstance(properties, dict)
                ):
                    issue(position, "invalid_required_argument_schema")
                else:
                    lengths["required_arguments_per_tool"].append(len(required))
                    if set(required) - set(properties):
                        issue(position, "required_argument_not_in_properties")
            if tokenizer:
                lengths["initial_input_tokens"].append(
                    len(tokenizer.encode(text, add_special_tokens=False).ids)
                )
            index.write(
                json.dumps(
                    {
                        "position": position,
                        "id": identifier,
                        "id_kind": "native" if item["id"] else "source_row_position",
                        "initial_input_sha256": input_hash,
                        "record_sha256": record_hash,
                    }
                )
                + "\n"
            )
    valid = counts["valid_rows"]
    stats = {
        key: counts[key]
        for key in (
            "rows_seen",
            "json_parsed_rows",
            "valid_rows",
            "invalid_rows",
            "duplicate_id_rows",
            "duplicate_initial_input_rows",
            "duplicate_record_rows",
            "reference_present_rows",
            "empty_tool_rows",
        )
    }
    stats.update(
        {
            "reference_coverage": counts["reference_present_rows"] / valid if valid else None,
            "reference_kind": unit["reference_kind"],
            "orphan_gold_ids": len(set(gold) - observed_gold) if gold is not None else None,
            "distributions": {key: distribution(value) for key, value in lengths.items()},
            "top_level_field_types": dict(sorted(schema.items())),
            "issues": dict(sorted(issue_counts.items())),
            "id_kind": "native" if unit["adapter"] == "bfcl" else "source_row_position",
        }
    )
    if counts["rows_seen"] != valid + counts["invalid_rows"]:
        raise ValueError("Row-count reconciliation failed")
    if valid == 0:
        raise ValueError("No structurally valid rows")
    return stats, inputs


def load_gold(path):
    gold = {}
    for _, row, error in iter_rows(path, "jsonl"):
        if (
            error
            or not isinstance(row, dict)
            or not isinstance(row.get("id"), str)
            or not isinstance(row.get("ground_truth"), list)
            or not row["ground_truth"]
        ):
            raise ValueError("Invalid gold row")
        if row["id"] in gold:
            raise ValueError("Duplicate gold ID")
        gold[row["id"]] = row["ground_truth"]
    return gold
