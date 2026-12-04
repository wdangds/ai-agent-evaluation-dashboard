"""Immutable local evaluation artifacts and independent replay verification."""

import hashlib
import json
from collections import Counter
from pathlib import Path

from src.evaluation.model_bundle import identity
from src.evaluation.preflight import file_hash


def json_text(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2) + "\n"


def json_lines(values):
    return "".join(
        json.dumps(r, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n" for r in values
    )


def verify_frozen(directory):
    directory = Path(directory)
    manifest = json.loads((directory / "manifest.json").read_text())
    payload = {k: v for k, v in manifest.items() if k != "freeze_id"}
    if identity(payload) != manifest["freeze_id"]:
        raise ValueError("Frozen manifest identity mismatch")
    required = {
        "items.jsonl",
        "gold.jsonl",
        "exclusions.jsonl",
        "scorer_validation.json",
        "preparation_report.json",
    }
    keys = [model["key"] for model in manifest["models"]]
    if len(keys) != 2 or len(set(keys)) != 2:
        raise ValueError("Frozen cohort must contain two distinct models")
    required.update(f"prompts-{key}.jsonl" for key in keys)
    if set(manifest["artifacts"]) != required:
        raise ValueError("Frozen artifact inventory is incomplete")
    for name, digest in manifest["artifacts"].items():
        path = (directory / name).resolve()
        if not path.is_relative_to(directory.resolve()) or file_hash(path) != digest:
            raise ValueError("Frozen artifact integrity mismatch")

    def read_lines(name):
        return [json.loads(line) for line in (directory / name).read_text().splitlines()]

    items = read_lines("items.jsonl")
    ids = [r["id"] for r in items]
    if ids != manifest["selected_ids"] or len(ids) != len(set(ids)):
        raise ValueError("Frozen item IDs are inconsistent")
    gold = read_lines("gold.jsonl")
    if [r["id"] for r in gold] != ids:
        raise ValueError("Gold IDs are inconsistent")
    expected_counts = {
        category: manifest["protocol"]["examples_per_category"]
        for category in manifest["protocol"]["categories"]
    }
    if dict(Counter(r["category"] for r in items)) != expected_counts:
        raise ValueError("Frozen category quotas are inconsistent")
    if len({r["input_fingerprint"] for r in items}) != len(items):
        raise ValueError("Duplicate frozen initial inputs")
    if any("gold" in item or "ground_truth" in item for item in items):
        raise ValueError("Gold answers leaked into inference inputs")
    for item, answer in zip(items, gold, strict=True):
        if (
            answer["category"] != item["category"]
            or (item["category"] == "irrelevance" and answer["gold"] != [])
            or (item["category"] != "irrelevance" and not answer["gold"])
        ):
            raise ValueError("Gold category coverage is inconsistent")
    limits = manifest["protocol"]["generation"]
    for model in manifest["models"]:
        rows = read_lines(f"prompts-{model['key']}.jsonl")
        if [r["id"] for r in rows] != ids:
            raise ValueError("Models do not share the same examples")
        for row in rows:
            if (
                hashlib.sha256(row["rendered_prompt"].encode()).hexdigest()
                != row["rendered_prompt_sha256"]
            ):
                raise ValueError("Rendered prompt hash mismatch")
            if (
                not isinstance(row["input_tokens"], int)
                or isinstance(row["input_tokens"], bool)
                or not 0 < row["input_tokens"] <= limits["max_rendered_input_tokens"]
                or row["input_tokens"] + limits["max_new_tokens"] > limits["context_tokens"]
            ):
                raise ValueError("Rendered prompt budget mismatch")
    if sum(manifest["selection"]["selected_by_category"].values()) != len(ids):
        raise ValueError("Frozen selection count mismatch")
    validation = json.loads((directory / "scorer_validation.json").read_text())
    if validation["status"] != "passed":
        raise ValueError("Scorer validation did not pass")
    return {
        "status": "verified",
        "freeze_id": manifest["freeze_id"],
        "selected_examples": len(ids),
        "models": len(manifest["models"]),
        "planned_generations": len(ids) * len(manifest["models"]),
    }


def write_frozen(output, payload, artifacts):
    """Content-addressed directory; never overwrite an existing frozen artifact."""
    import tempfile

    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    payload = {
        **payload,
        "artifacts": {
            name: hashlib.sha256(text.encode()).hexdigest() for name, text in artifacts.items()
        },
    }
    freeze_id = identity(payload)
    manifest = {"freeze_id": freeze_id, **payload}
    destination = output / freeze_id
    if destination.exists():
        if (destination / "manifest.json").read_text() != json_text(manifest):
            raise ValueError("Refusing to overwrite frozen manifest")
        verify_frozen(destination)
        return destination
    with tempfile.TemporaryDirectory(dir=output, prefix=".preparing-") as temporary:
        root = Path(temporary)
        for name, text in artifacts.items():
            if Path(name).name != name:
                raise ValueError("Artifact names must be plain filenames")
            (root / name).write_text(text)
        (root / "manifest.json").write_text(json_text(manifest))
        verify_frozen(root)
        root.rename(destination)
    return destination
