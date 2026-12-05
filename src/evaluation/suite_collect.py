"""Verify and score returned suite journals; publish through the existing Prefect flow."""

import argparse
import hashlib
import json
import math
import tempfile
from collections import Counter
from pathlib import Path

from src.config import PROJECT_ROOT
from src.evaluation.checkpoints import OUTCOMES, atomic_json, read_record
from src.evaluation.collection import extract_archives, runtime_comparison
from src.evaluation.execution_bundle import digest, read_json, read_rows, sha256
from src.evaluation.result_store import validate
from src.evaluation.score_results import verified_binding, wilson
from src.evaluation.scored_runner import request_binding
from src.evaluation.suite_bundle import KEYS, verify_suite
from src.evaluation.suite_datasets import score_reference

PREPARED = PROJECT_ROOT / "data/processed/evaluation/five-dataset-suite"


def checksum(path):
    text = path.with_name(path.name + ".sha256").read_text().strip().split()
    if len(text) != 2 or Path(text[1]).name != path.name or sha256(path) != text[0].lower():
        raise ValueError("Return transport checksum mismatch")


def collect_dataset(prepared, returns, key):
    root = Path(prepared) / "agent-five-dataset-evaluation"
    suite, execution, manifest, directory = verify_suite(root, key)
    for name, expected in manifest["scoring_bindings"].items():
        if sha256(PROJECT_ROOT / name) != expected:
            raise ValueError("Scoring code differs from the frozen suite")
    gold_path = Path(prepared) / "answers" / key / "gold.jsonl"
    if sha256(gold_path) != manifest["gold_sha256"]:
        raise ValueError("Local answer key hash mismatch")
    answers = {r["id"]: r for r in read_rows(gold_path)}
    if list(answers) != manifest["selected_ids"]:
        raise ValueError("Local answer IDs mismatch")
    items = read_rows(directory / "items.jsonl")
    archive = Path(returns) / f"suite-{key}-{suite['suite_sha256']}.tar.gz"
    checksum(archive)
    summaries, cases, common = [], [], None
    with tempfile.TemporaryDirectory() as temp:
        receipts = extract_archives([archive], temp, {key: [m["key"] for m in manifest["models"]]})
        for model in manifest["models"]:
            result = Path(temp) / key / model["key"]
            gate = verified_binding(result / "runtime_gate.json")["binding"]
            if (
                gate["execution_id"] != execution["execution_id"]
                or gate["container_sha256"] != manifest["protocol"]["expected_container_sha256"]
            ):
                raise ValueError("Returned runtime gate differs from the frozen request")
            request = verified_binding(result / "request.json")
            if request["binding"] != request_binding(execution, manifest, model, gate):
                raise ValueError("Returned request identity mismatch")
            runtime = verified_binding(result / "runtime.json")
            expected_versions = {
                **manifest["protocol"]["hpc_target"]["observed_preflight_versions"],
                "safetensors": "0.8.0",
                "jinja2": "3.1.6",
            }
            compared = runtime_comparison(
                runtime["binding"], model, manifest["protocol"]["generation"], expected_versions
            )
            if common is not None and common != compared:
                raise ValueError("Model runtimes are incompatible")
            common = compared
            if (
                runtime["binding"]["tokenization_sha256"] != model["tokenization_sha256"]
                or gate["tokenization_sha256"][model["key"]] != model["tokenization_sha256"]
                or runtime["binding"]["versions"] != gate["versions"]
            ):
                raise ValueError("Returned tokenization/runtime gate mismatch")
            if (
                model.get("expected_weight_files_sha256")
                and runtime["binding"]["weights_sha256"] != model["expected_weight_files_sha256"]
            ):
                raise ValueError("Returned weight inventory changed")
            records = {}
            for path in (result / "cases").glob("*.json"):
                record = read_record(path, request["binding_sha256"])
                if (
                    record["id"] not in manifest["selected_ids"]
                    or path.stem != digest(record["id"])
                    or record["id"] in records
                    or len(record["attempts"]) > 3
                    or any(
                        a["runtime_sha256"] != runtime["binding_sha256"] for a in record["attempts"]
                    )
                ):
                    raise ValueError("Unknown, duplicate or incompatible journal record")
                records[record["id"]] = record
            prompts = {p["id"]: p for p in read_rows(directory / f"prompts-{model['key']}.jsonl")}
            selected, states = [], Counter()
            groups = {
                c: {"expected": n, "captured": 0, "passed": 0, "parseable": 0}
                for c, n in manifest["category_counts"].items()
            }
            for item in items:
                record = records.get(item["id"])
                outcome = record["attempts"][-1] if record else {"state": "unseen"}
                state = outcome["state"]
                states[state] += 1
                assessment = {
                    "passed": None,
                    "parseable": None,
                    "error_type": outcome.get("error_type"),
                }
                if state in OUTCOMES:
                    p = prompts[item["id"]]
                    if (
                        outcome["rendered_prompt_sha256"] != p["rendered_prompt_sha256"]
                        or outcome["input_tokens"] != p["input_tokens"]
                        or outcome["output_tokens"] != len(outcome["output_token_ids"])
                        or not isinstance(outcome["output"], str)
                        or not math.isfinite(outcome["generation_seconds"])
                    ):
                        raise ValueError("Returned prompt/output measurement mismatch")
                    assessment = score_reference(
                        {**item, "gold": answers[item["id"]]["gold"]},
                        outcome["output"],
                        manifest["source"]["metric"],
                    )
                    if state != "completed":
                        assessment.update(passed=False, error_type=state)
                    group = groups[item["category"]]
                    group["captured"] += 1
                    group["passed"] += int(assessment["passed"])
                    group["parseable"] += int(assessment["parseable"])
                row = {
                    "model_key": model["key"],
                    "item_id": item["id"],
                    "category": item["category"],
                    "state": state,
                    "passed": assessment["passed"],
                    "parseable": assessment["parseable"],
                    "error_type": assessment["error_type"],
                    "attempt_count": len(record["attempts"]) if record else 0,
                    "record_sha256": record["record_sha256"] if record else None,
                    "output_sha256": hashlib.sha256(outcome["output"].encode()).hexdigest()
                    if "output" in outcome
                    else None,
                    **{
                        k: outcome.get(k)
                        for k in (
                            "input_tokens",
                            "output_tokens",
                            "generation_seconds",
                            "first_generation_in_process",
                            "peak_cuda_allocated_bytes",
                            "peak_cuda_reserved_bytes",
                        )
                    },
                }
                selected.append(row)
            captured = sum(r["state"] in OUTCOMES for r in selected)
            complete = captured == len(items)
            for group in groups.values():
                ready = group["captured"] == group["expected"]
                group["accuracy"] = group["passed"] / group["expected"] if ready else None
                group["wilson_95_interval"] = (
                    wilson(group["passed"], group["expected"]) if ready else None
                )
            summary = {
                "model_key": model["key"],
                "status": "complete" if complete else "incomplete",
                "coverage": captured / len(items),
                "states": dict(states),
                "categories": groups,
                "accuracy": sum(r["passed"] for r in selected if r["state"] in OUTCOMES)
                / len(items)
                if complete
                else None,
                "runtime_sha256": runtime["binding_sha256"],
            }
            summaries.append(
                {
                    "model_key": model["key"],
                    "model_id": model["model_id"],
                    "revision": model["revision"],
                    "execution_id": execution["execution_id"],
                    "summary": summary,
                }
            )
            cases.extend(selected)
    source = manifest["source"]
    # Retain the existing source schema for BFCL and provide exact canonical HF pins.
    evidence = source["evidence"]
    source_definition = (
        evidence
        if key == "bfcl"
        else {
            "revision": source["revision"],
            "repository": source["repository"],
            "purpose": source["purpose"],
            "units": [{"url": evidence["url"]}],
            "license": source["license"],
        }
    )
    payload = {
        "schema": "agent-scored-collection-v1",
        "cohort_id": "five-dataset-ten-checkpoint-v1:" + key,
        "freeze_id": manifest["freeze_id"],
        "scorer_id": manifest["protocol"]["scorer_id"],
        "scoring_code_sha256": digest(manifest["scoring_bindings"]),
        "collection_code_sha256": sha256(Path(__file__)),
        "configuration_sha256": suite["configuration_sha256"],
        "cases_sha256": digest(cases),
        "expected_cases": len(cases),
        "captured_cases": sum(r["state"] in OUTCOMES for r in cases),
        "complete": all(m["summary"]["status"] == "complete" for m in summaries),
        "sources": [
            {
                "execution_id": execution["execution_id"],
                "model_keys": [m["key"] for m in manifest["models"]],
                "extension_id": None,
            }
        ],
        "archives": receipts,
        "sample": {
            "design": "five-dataset-ten-checkpoint-v1",
            "categories": manifest["categories"],
            "category_counts": manifest["category_counts"],
            "selected_ids_sha256": digest(manifest["selected_ids"]),
            "selected_categories_sha256": digest(
                [{"id": i["id"], "category": i["category"]} for i in items]
            ),
            "generation": manifest["protocol"]["generation"],
            "source": source_definition,
            "scorer_bindings": manifest["scoring_bindings"],
        },
        "common_runtime": common,
        "models": summaries,
        "interpretation": source["purpose"]
        + "; "
        + source["metric"]
        + ". "
        + manifest["interpretation"],
    }
    bundle = {"report": {**payload, "collection_id": digest(payload)}, "cases": cases}
    validate(bundle)
    return bundle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepared", type=Path, default=PREPARED)
    parser.add_argument("--returns", type=Path, required=True)
    parser.add_argument("--dataset", choices=KEYS, action="append")
    args = parser.parse_args()
    receipts = []
    for key in args.dataset or KEYS:
        bundle = collect_dataset(args.prepared, args.returns, key)
        report = bundle["report"]
        path = (
            PROJECT_ROOT / "data/processed/scored_results" / report["collection_id"] / "bundle.json"
        )
        if path.exists() and read_json(path) != bundle:
            raise ValueError("Refusing to overwrite a scored collection")
        atomic_json(path, bundle)
        receipts.append(
            {
                "dataset": key,
                "bundle": str(path),
                "complete": report["complete"],
                "captured_cases": report["captured_cases"],
                "expected_cases": report["expected_cases"],
                "publication": "not_requested",
            }
        )
    print(json.dumps({"collections": receipts}, indent=2))


if __name__ == "__main__":
    main()
