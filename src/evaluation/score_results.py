"""Score returned private checkpoints against the original local answer key."""

import argparse
import json
import math
from collections import Counter
from pathlib import Path

from src.config import PROJECT_ROOT
from src.evaluation.bfcl_scorer import score_output
from src.evaluation.checkpoints import OUTCOMES, atomic_json, read_record
from src.evaluation.execution_bundle import (
    digest,
    execution_models,
    read_json,
    read_rows,
    sha256,
    verify_execution,
)
from src.evaluation.frozen_bundle import verify_frozen
from src.evaluation.scored_runner import request_binding


def verified_binding(path):
    value = read_json(path)
    if digest(value["binding"]) != value["binding_sha256"]:
        raise ValueError("Result binding checksum mismatch")
    return value


def wilson(successes, total):
    if not total:
        return None
    z = 1.959963984540054
    p = successes / total
    center = (p + z * z / (2 * total)) / (1 + z * z / total)
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / (1 + z * z / total)
    return [max(0, center - half), min(1, center + half)]


def score(frozen, execution_root, results):
    verify_frozen(frozen)
    execution, manifest, directory = verify_execution(execution_root)
    if read_json(Path(frozen) / "manifest.json") != manifest:
        raise ValueError("Scoring gold belongs to a different frozen manifest")
    for name, expected in manifest["bindings"].items():
        if sha256(PROJECT_ROOT / name) != expected:
            raise ValueError("Local scoring code differs from the frozen preparation")
    answers = {r["id"]: r for r in read_rows(Path(frozen) / "gold.jsonl")}
    items = read_rows(directory / "items.jsonl")
    reports = []
    case_scores = []
    for model in execution_models(execution, manifest, execution_root):
        root = Path(results) / execution["execution_id"] / model["key"]
        if not root.exists():
            reports.append({"model_key": model["key"], "status": "missing", "accuracy": None})
            continue
        gate = verified_binding(root / "runtime_gate.json")["binding"]
        if gate["execution_id"] != execution["execution_id"]:
            raise ValueError("Runtime gate belongs to a different execution")
        request = verified_binding(root / "request.json")
        if request["binding"] != request_binding(execution, manifest, model, gate):
            raise ValueError("Results belong to a different evaluation request")
        paths = list((root / "cases").glob("*.json"))
        records = {}
        runtime = verified_binding(root / "runtime.json") if paths else None
        if runtime and (
            runtime["binding"]["container_sha256"] != gate["container_sha256"]
            or runtime["binding"]["versions"] != gate["versions"]
            or runtime["binding"]["tokenization_sha256"]
            != gate["tokenization_sha256"][model["key"]]
        ):
            raise ValueError("Runtime and CPU gate disagree")
        for path in paths:
            record = read_record(path, request["binding_sha256"])
            if (
                record["id"] not in manifest["selected_ids"]
                or record["id"] in records
                or path.stem != digest(record["id"])
                or len(record["attempts"]) > 3
                or any(a["runtime_sha256"] != runtime["binding_sha256"] for a in record["attempts"])
            ):
                raise ValueError("Mixed, unknown or excessive result attempts")
            records[record["id"]] = record
        prompts = {r["id"]: r for r in read_rows(directory / f"prompts-{model['key']}.jsonl")}
        categories = {
            c: {"expected": 50, "captured": 0, "passed": 0, "parseable": 0}
            for c in manifest["protocol"]["categories"]
        }
        states = Counter()
        for item in items:
            record = records.get(item["id"])
            outcome = record["attempts"][-1] if record else {"state": "unseen"}
            state = outcome["state"]
            states[state] += 1
            if state not in OUTCOMES:
                continue
            prompt = prompts[item["id"]]
            if (
                outcome["rendered_prompt_sha256"] != prompt["rendered_prompt_sha256"]
                or outcome["input_tokens"] != prompt["input_tokens"]
                or outcome["output_tokens"] != len(outcome["output_token_ids"])
                or not 0 <= outcome["output_tokens"] <= 512
                or not isinstance(outcome["output"], str)
                or not math.isfinite(outcome["generation_seconds"])
                or outcome["generation_seconds"] < 0
            ):
                raise ValueError("Result prompt, output or measurement mismatch")
            assessment = score_output(
                {**item, "gold": answers[item["id"]]["gold"]}, outcome["output"]
            )
            if state != "completed":
                assessment.update(passed=False, error_type=state)
            group = categories[item["category"]]
            group["captured"] += 1
            group["passed"] += int(assessment["passed"])
            group["parseable"] += int(assessment["parseable"])
            case_scores.append(
                {
                    "model_key": model["key"],
                    "id": item["id"],
                    "category": item["category"],
                    "state": state,
                    **assessment,
                }
            )
        complete = sum(group["captured"] for group in categories.values()) == len(items)
        for group in categories.values():
            ready = group["captured"] == group["expected"]
            group["accuracy"] = group["passed"] / group["expected"] if ready else None
            group["wilson_95_interval"] = (
                wilson(group["passed"], group["expected"]) if ready else None
            )
        reports.append(
            {
                "model_key": model["key"],
                "status": "complete" if complete else "incomplete",
                "coverage": sum(group["captured"] for group in categories.values()) / len(items),
                "states": dict(states),
                "categories": categories,
                "accuracy": sum(g["passed"] for g in categories.values()) / len(items)
                if complete
                else None,
                "runtime_sha256": runtime["binding_sha256"] if runtime else None,
            }
        )
    report = {
        "freeze_id": manifest["freeze_id"],
        "execution_id": execution["execution_id"],
        "scorer_id": manifest["protocol"]["scorer_id"],
        "interpretation": "Project-specific BFCL subset. Descriptive checkpoint comparison; "
        "Wilson intervals assume independent items and exclude contamination uncertainty.",
        "execution_complete": all(r["status"] == "complete" for r in reports),
        "comparison_ready": len(reports) >= 2 and all(r["status"] == "complete" for r in reports),
        "extension_id": execution.get("extension_id"),
        "models": reports,
    }
    return report, case_scores


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frozen", required=True, type=Path)
    parser.add_argument("--execution-root", required=True, type=Path)
    parser.add_argument("--results", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    report, rows = score(args.frozen, args.execution_root, args.results)
    atomic_json(args.output / "score_report.json", report)
    atomic_json(args.output / "case_scores.json", rows)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
