"""Integrity verification for the isolated multi-dataset inference transfer bundle."""

import re
from collections import Counter
from pathlib import Path

from src.evaluation.execution_bundle import digest, read_json, read_rows, safe_path, sha256

SCHEMA = "agent-evaluation-suite-v3"
LEGACY_SCHEMA = "agent-five-dataset-suite-v1"
KEYS = ("bfcl", "glaive", "toolace", "apigen", "when2call")
# Stay below the export/extractor member limits, with room for per-model receipts.
RETURN_MEMBER_BUDGET = 9000
RETURN_METADATA_ALLOWANCE = 16


def return_capacity(model_count):
    if type(model_count) is not int or model_count <= 0:
        raise ValueError("A return bundle needs a positive model count")
    capacity = RETURN_MEMBER_BUDGET // model_count - RETURN_METADATA_ALLOWANCE
    if capacity < 1:
        raise ValueError("Split the model cohort to fit the bounded return archive")
    return capacity


def verify_suite(root, key=None):
    root = Path(root)
    suite = read_json(root / "suite.json")
    if (
        suite["schema"] not in {SCHEMA, LEGACY_SCHEMA}
        or digest({k: v for k, v in suite.items() if k != "suite_sha256"}) != suite["suite_sha256"]
    ):
        raise ValueError("Suite identity mismatch")
    keys = suite["dataset_keys"]
    if (
        (root / "SUITE_ID").read_text().strip() != suite["suite_sha256"]
        or not keys
        or len(keys) != len(set(keys))
        or any(not re.fullmatch(r"[a-z][a-z0-9_]*", k) for k in keys)
        or (suite["schema"] == LEGACY_SCHEMA and tuple(keys) != KEYS)
    ):
        raise ValueError("Suite inventory mismatch")
    for name, expected in suite["files"].items():
        if sha256(safe_path(root, name)) != expected:
            raise ValueError(f"Suite file hash mismatch: {name}")
    if key is None:
        return suite
    if key not in keys:
        raise ValueError("Unknown suite dataset")
    directory = root / "datasets" / key
    manifest = read_json(directory / "manifest.json")
    if digest({k: v for k, v in manifest.items() if k != "freeze_id"}) != manifest["freeze_id"]:
        raise ValueError("Dataset freeze identity mismatch")
    if (directory / "gold.jsonl").exists():
        raise ValueError("Answer key is forbidden in the inference bundle")
    items = read_rows(directory / "items.jsonl")
    model_keys = [m["key"] for m in manifest["models"]]
    if not model_keys or len(model_keys) != len(set(model_keys)):
        raise ValueError("Suite needs a nonempty unique model inventory")
    if suite["schema"] == LEGACY_SCHEMA:
        if len(model_keys) != 10:
            raise ValueError("Legacy suite requires its ten frozen checkpoints")
    elif (
        model_keys != suite["model_keys"]
        or (root / "MODEL_KEYS").read_text().splitlines() != model_keys
    ):
        raise ValueError("Model inventory differs from the frozen suite")
    ids = [r["id"] for r in items]
    if (
        ids != manifest["selected_ids"]
        or len(ids) != len(set(ids))
        or dict(Counter(r["category"] for r in items)) != manifest["category_counts"]
    ):
        raise ValueError("Shared sample identity/count mismatch")
    for item in items:
        if {"gold", "ground_truth", "correct_answer"}.intersection(item):
            raise ValueError("Answer fields are forbidden in inference inputs")
    for model in manifest["models"]:
        prompts = read_rows(directory / f"prompts-{model['key']}.jsonl")
        if [p["id"] for p in prompts] != ids:
            raise ValueError("Shared prompt IDs mismatch")
        for p in prompts:
            if (
                digest(p["rendered_prompt"]) != p["prompt_identity"]
                or not 0
                < p["input_tokens"]
                <= manifest["protocol"]["generation"]["max_rendered_input_tokens"]
            ):
                raise ValueError("Prompt integrity/budget mismatch")
    execution = {
        "execution_id": digest([suite["suite_sha256"], key, manifest["freeze_id"]]),
        "freeze_id": manifest["freeze_id"],
    }
    return suite, execution, manifest, directory
