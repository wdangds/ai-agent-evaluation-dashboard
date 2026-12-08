"""Generic sampled data diagnostics, separate from schema-specific full validation."""

import json
from collections import Counter

from src.datasets.profiling import distribution, fingerprint, normalize_row


def parsed(value):
    if isinstance(value, str) and value.lstrip().startswith(("[", "{")):
        try:
            return json.loads(value)
        except ValueError:
            pass
    return value


def initial_input(row, adapter=None):
    if adapter is not None:
        try:
            item = normalize_row(row, adapter)
        except ValueError:
            return None, None
        return {"messages": item["initial"], "tools": item["tools"]}, "declared_schema"
    messages = parsed(row.get("messages", row.get("conversations")))
    tools = parsed(row.get("tools", row.get("functions")))
    if isinstance(messages, list) and all(isinstance(m, dict) for m in messages):
        initial = []
        for message in messages:
            role = message.get("role", message.get("from"))
            if role in {"assistant", "gpt", "function_call"}:
                break
            if role != "system":
                initial.append(message)
        if initial:
            return {"messages": initial, "tools": tools}, "conversation_prefix"
    for field in ("question", "query", "instruction", "prompt", "request"):
        if row.get(field) is not None:
            return {"input": row[field], "tools": tools}, field
    return None, None


def profile_rows(rows, *, parse_errors=0, tokenizer=None, adapter=None):
    objects = [row for row in rows if isinstance(row, dict)]
    columns = sorted({str(key) for row in objects for key in row})[:100]
    column_stats = []
    for column in columns:
        values = [row.get(column) for row in objects]
        nulls = sum(value is None or value == "" for value in values)
        column_stats.append(
            {
                "name": column,
                "missing_rows": nulls,
                "observed_rows": len(objects),
                "types": dict(Counter(type(v).__name__ for v in values if v is not None)),
            }
        )
    full_hashes, input_hashes, chars, tokens = [], [], [], []
    recognized = Counter()
    skipped_tokens = 0
    for row in objects:
        safe = json.loads(json.dumps(row, default=str, ensure_ascii=False))
        full_hashes.append(fingerprint(safe))
        value, shape = initial_input(safe, adapter)
        if value is None:
            continue
        recognized[shape] += 1
        text = json.dumps(value, sort_keys=True, ensure_ascii=False)
        chars.append(len(text))
        input_hashes.append(fingerprint(value))
        if tokenizer is not None and len(text) <= 100_000:
            tokens.append(len(tokenizer.encode(text, add_special_tokens=False).ids))
        else:
            skipped_tokens += 1
    return {
        "sample_rows": len(rows),
        "object_rows": len(objects),
        "non_object_rows": len(rows) - len(objects),
        "parse_errors_in_prefix": parse_errors,
        "duplicate_record_rows": len(full_hashes) - len(set(full_hashes)),
        "recognized_input_rows": len(input_hashes),
        "duplicate_initial_input_rows": len(input_hashes) - len(set(input_hashes))
        if input_hashes
        else None,
        "recognized_input_shapes": dict(recognized),
        "columns": column_stats,
        "initial_input_characters": distribution(chars),
        "initial_input_tokens": distribution(tokens),
        "token_measurement_skipped_rows": skipped_tokens,
        "reference_semantics": "Not verified; response fields are not assumed to be correct answers.",
    }
