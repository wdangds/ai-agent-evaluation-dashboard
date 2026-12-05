"""Frozen full-coverage index and bounded, independently resumable inference chunks."""

import re
from collections import Counter
from pathlib import Path

from src.evaluation.execution_bundle import digest, read_json, read_rows, safe_path, sha256
from src.evaluation.suite_bundle import KEYS

SCHEMA = "agent-configured-full-suite-v3"
LEGACY_SCHEMA = "agent-full-eligible-suite-v2"


def verify_suite(root, key=None, *, all_files=False):
    root = Path(root)
    suite = read_json(root / "suite.json")
    if (
        suite["schema"] not in {SCHEMA, LEGACY_SCHEMA}
        or digest({k: v for k, v in suite.items() if k != "suite_sha256"}) != suite["suite_sha256"]
        or (root / "SUITE_ID").read_text().strip() != suite["suite_sha256"]
        or not suite["dataset_keys"]
        or len(suite["dataset_keys"]) != len(set(suite["dataset_keys"]))
        or any(not re.fullmatch(r"[a-z][a-z0-9_]*", k) for k in suite["dataset_keys"])
        or (suite["schema"] == LEGACY_SCHEMA and tuple(suite["dataset_keys"]) != KEYS)
    ):
        raise ValueError("Full suite identity/inventory mismatch")
    if key is not None and key not in suite["chunk_keys"]:
        raise ValueError("Unknown frozen chunk")
    names = (
        suite["files"]
        if all_files
        else {
            n: h
            for n, h in suite["files"].items()
            if n.startswith(("src/", "scripts/"))
            or (key and n.startswith(f"datasets/{key}/"))
            or n == "MODEL_KEYS"
        }
    )
    for name, expected in names.items():
        if sha256(safe_path(root, name)) != expected:
            raise ValueError(f"Full suite file hash mismatch: {name}")
    if key is None:
        return suite
    directory = safe_path(root, "datasets/" + key)
    manifest = read_json(directory / "manifest.json")
    if digest({k: v for k, v in manifest.items() if k != "freeze_id"}) != manifest["freeze_id"]:
        raise ValueError("Chunk freeze identity mismatch")
    if (directory / "gold.jsonl").exists():
        raise ValueError("Answer key is forbidden in inference bundle")
    items = read_rows(directory / "items.jsonl")
    ids = [r["id"] for r in items]
    if (
        not ids
        or len(ids) > suite["chunk_size"]
        or len(ids) != len(set(ids))
        or ids != manifest["selected_ids"]
        or dict(Counter(r["category"] for r in items)) != manifest["category_counts"]
        or not manifest["models"]
        or len({m["key"] for m in manifest["models"]}) != len(manifest["models"])
    ):
        raise ValueError("Chunk sample/model inventory mismatch")
    model_keys = [m["key"] for m in manifest["models"]]
    if suite["schema"] == LEGACY_SCHEMA:
        if len(model_keys) != 10:
            raise ValueError("Legacy full suite requires its ten frozen checkpoints")
    elif (
        model_keys != suite["model_keys"]
        or (root / "MODEL_KEYS").read_text().splitlines() != model_keys
    ):
        raise ValueError("Chunk model inventory differs from the frozen suite")
    for item in items:
        if {"gold", "ground_truth", "correct_answer"}.intersection(item):
            raise ValueError("Answer fields in inference inputs")
    for model in manifest["models"]:
        base = f"tokenizers/{model['key']}/{model['revision']}/"
        for name, expected in model["files"].items():
            if (
                suite["files"].get(base + name) != expected
                or sha256(safe_path(root, base + name)) != expected
            ):
                raise ValueError("Pinned tokenizer/configuration mismatch")
        prompts = read_rows(directory / f"prompts-{model['key']}.jsonl")
        if [p["id"] for p in prompts] != ids:
            raise ValueError("Shared chunk prompt IDs mismatch")
        for p in prompts:
            if (
                digest(p["rendered_prompt"]) != p["prompt_identity"]
                or not 0
                < p["input_tokens"]
                <= manifest["protocol"]["generation"]["max_rendered_input_tokens"]
            ):
                raise ValueError("Prompt integrity/budget mismatch")
    return (
        suite,
        {
            "execution_id": digest([suite["suite_sha256"], key, manifest["freeze_id"]]),
            "freeze_id": manifest["freeze_id"],
        },
        manifest,
        directory,
    )


def partition(rows, size):
    if type(size) is not int or not 1 <= size <= 100:
        raise ValueError("Chunk size must be between 1 and 100")
    for offset in range(0, len(rows), size):
        yield rows[offset : offset + size]
