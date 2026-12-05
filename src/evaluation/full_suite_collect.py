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
from src.evaluation.full_suite_bundle import verify_suite
from src.evaluation.result_store import validate
from src.evaluation.score_results import verified_binding, wilson
from src.evaluation.scored_runner import request_binding
from src.evaluation.suite_bundle import KEYS
from src.evaluation.suite_collect import collect_dataset as collect_pilot
from src.evaluation.suite_datasets import score_reference

PREPARED = PROJECT_ROOT / "data/processed/evaluation/full-dataset-suite"


def checksum(path):
    text = path.with_name(path.name + ".sha256").read_text().strip().split()
    if len(text) != 2 or Path(text[1]).name != path.name or sha256(path) != text[0].lower():
        raise ValueError("Return transport checksum mismatch")


def collect_chunk(prepared, returns, key):
    root = Path(prepared) / "agent-full-dataset-evaluation"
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
    dataset, chunk = key.split("/")
    archive = Path(returns) / f"suite-{dataset}-{chunk}-{suite['suite_sha256']}.tar.gz"
    checksum(archive)
    summaries, cases, common = [], [], None
    with tempfile.TemporaryDirectory() as temp:
        receipts = extract_archives(
            [archive], temp, {chunk: [m["key"] for m in manifest["models"]]}
        )
        for model in manifest["models"]:
            result = Path(temp) / chunk / model["key"]
            if not (result / "runtime.json").exists():
                if any((result / "cases").glob("*.json")):
                    raise ValueError("Case records without runtime provenance")
                selected = empty_cases(items, model["key"])
                summaries.append(
                    {
                        "model_key": model["key"],
                        "model_id": model["model_id"],
                        "revision": model["revision"],
                        "execution_id": execution["execution_id"],
                        "summary": summarize(selected, manifest["category_counts"], None),
                    }
                )
                cases.extend(selected)
                continue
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
        if dataset == "bfcl"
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
        "cohort_id": "full-eligible-ten-checkpoint-v2:" + key,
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
            "design": "full-eligible-ten-checkpoint-v2",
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
    if bundle["report"]["captured_cases"]:
        validate(bundle)
    return bundle


def empty_cases(items, model_key):
    return [
        {
            "model_key": model_key,
            "item_id": item["id"],
            "category": item["category"],
            "state": "unseen",
            "passed": None,
            "parseable": None,
            "error_type": None,
            "attempt_count": 0,
            "record_sha256": None,
            "output_sha256": None,
            "input_tokens": None,
            "output_tokens": None,
            "generation_seconds": None,
            "first_generation_in_process": None,
            "peak_cuda_allocated_bytes": None,
            "peak_cuda_reserved_bytes": None,
        }
        for item in items
    ]


def summarize(rows, counts, runtime_sha):
    groups = {}
    captured = [r for r in rows if r["state"] in OUTCOMES]
    for category, expected in counts.items():
        known = [r for r in captured if r["category"] == category]
        passed = sum(r["passed"] for r in known)
        groups[category] = {
            "expected": expected,
            "captured": len(known),
            "passed": passed,
            "parseable": sum(r["parseable"] for r in known),
            "accuracy": passed / expected if len(known) == expected else None,
            "wilson_95_interval": wilson(passed, expected) if len(known) == expected else None,
        }
    complete = len(captured) == len(rows)
    return {
        "status": "complete" if complete else "incomplete",
        "coverage": len(captured) / len(rows),
        "states": dict(Counter(r["state"] for r in rows)),
        "categories": groups,
        "accuracy": sum(r["passed"] for r in captured) / len(rows) if complete else None,
        "runtime_sha256": runtime_sha,
    }


def merge_cases(coverage, parts):
    """Disjoint union using exact frozen IDs. Missing chunks stay unknown; never average chunk percentages."""
    expected = {i["id"]: i["category"] for i in coverage["items"]}
    keys = [m["key"] for m in coverage["models"]]
    indexed = {}
    for bundle in parts:
        for row in bundle["cases"]:
            identity = (row["model_key"], row["item_id"])
            if identity in indexed:
                raise ValueError("Overlapping pilot/chunk result IDs")
            if row["model_key"] not in keys or expected.get(row["item_id"]) != row["category"]:
                raise ValueError("Unknown result ID/model/category")
            indexed[identity] = row
    cases = []
    for key in keys:
        for empty in empty_cases(coverage["items"], key):
            cases.append(indexed.get((key, empty["item_id"]), empty))
    return cases


def collect_full(prepared, returns, pilot_prepared, pilot_returns, key):
    root = Path(prepared) / "agent-full-dataset-evaluation"
    suite = verify_suite(root)
    path = root / "datasets" / key / "coverage.json"
    if sha256(path) != suite["coverage_files"][key]:
        raise ValueError("Coverage definition changed")
    coverage = read_json(path)
    if digest({k: v for k, v in coverage.items() if k != "freeze_id"}) != coverage["freeze_id"]:
        raise ValueError("Coverage freeze mismatch")
    for name, expected in coverage["scoring_bindings"].items():
        if sha256(PROJECT_ROOT / name) != expected:
            raise ValueError("Scoring code changed since full suite preparation")
    from src.evaluation.suite_bundle import verify_suite as verify_pilot

    p_root = Path(pilot_prepared) / "agent-five-dataset-evaluation"
    p_suite, _, p_manifest, _ = verify_pilot(p_root, key)
    if (
        p_suite["suite_sha256"] != coverage["pilot_suite_sha256"]
        or p_manifest["freeze_id"] != coverage["pilot_freeze_id"]
        or digest(p_manifest["selected_ids"]) != coverage["pilot_selected_ids_sha256"]
    ):
        raise ValueError("Wrong pilot supplied for reuse")
    parts, provenance, missing = [], [], []
    pilot_archive = Path(pilot_returns) / f"suite-{key}-{p_suite['suite_sha256']}.tar.gz"
    if pilot_archive.exists():
        pilot = collect_pilot(pilot_prepared, pilot_returns, key)
        parts.append(pilot)
        provenance.append(
            {
                "origin": "submitted_pilot",
                "collection_id": pilot["report"]["collection_id"],
                "sources": pilot["report"]["sources"],
                "archives": pilot["report"]["archives"],
            }
        )
    else:
        missing.append("submitted_pilot")
    for chunk_key in coverage["chunks"]:
        dataset, chunk = chunk_key.split("/")
        archive = Path(returns) / f"suite-{dataset}-{chunk}-{suite['suite_sha256']}.tar.gz"
        if not archive.exists():
            missing.append(chunk_key)
            continue
        part = collect_chunk(prepared, returns, chunk_key)
        parts.append(part)
        provenance.append(
            {
                "origin": chunk_key,
                "collection_id": part["report"]["collection_id"],
                "sources": part["report"]["sources"],
                "archives": part["report"]["archives"],
            }
        )
    cases = merge_cases(coverage, parts)
    common = None
    for part in parts:
        observed = part["report"]["common_runtime"]
        if observed is not None:
            if common is not None and common != observed:
                raise ValueError("Pilot and extension runtimes are incompatible")
            common = observed
    # This identifies an aggregate, not a claim that separate chunk requests were one GPU run.
    aggregate_id = digest(["full-coverage-aggregate", suite["suite_sha256"], coverage["freeze_id"]])
    summaries = []
    for model in coverage["models"]:
        selected = [r for r in cases if r["model_key"] == model["key"]]
        actual_runtime_hashes = sorted(
            {
                m["summary"]["runtime_sha256"]
                for p in parts
                for m in p["report"]["models"]
                if m["model_key"] == model["key"] and m["summary"]["runtime_sha256"]
            }
        )
        summaries.append(
            {
                "model_key": model["key"],
                "model_id": model["model_id"],
                "revision": model["revision"],
                "execution_id": aggregate_id,
                "summary": summarize(
                    selected, coverage["category_counts"], digest(actual_runtime_hashes)
                ),
            }
        )
    source = coverage["source"]
    source_definition = (
        source["evidence"]
        if key == "bfcl"
        else {
            "revision": source["revision"],
            "repository": source["repository"],
            "purpose": source["purpose"],
            "units": [{"url": source["evidence"]["url"]}],
            "license": source["license"],
        }
    )
    payload = {
        "schema": "agent-scored-collection-v1",
        "cohort_id": "full-eligible-ten-checkpoint-v2:" + key,
        "freeze_id": coverage["freeze_id"],
        "scorer_id": coverage["protocol"]["scorer_id"],
        "scoring_code_sha256": digest(coverage["scoring_bindings"]),
        "collection_code_sha256": sha256(Path(__file__)),
        "configuration_sha256": suite["configuration_sha256"],
        "cases_sha256": digest(cases),
        "expected_cases": len(cases),
        "captured_cases": sum(r["state"] in OUTCOMES for r in cases),
        "complete": all(m["summary"]["status"] == "complete" for m in summaries),
        "sources": [
            {
                "execution_id": aggregate_id,
                "model_keys": [m["key"] for m in coverage["models"]],
                "extension_id": None,
            }
        ],
        "execution_scope": "validated disjoint aggregation; original GPU request execution IDs retained in chunk_provenance",
        "chunk_provenance": provenance,
        "missing_returns": missing,
        "archives": sorted(
            [a for p in parts for a in p["report"]["archives"]], key=lambda r: r["sha256"]
        ),
        "sample": {
            "design": "full-eligible-ten-checkpoint-v2",
            "categories": list(coverage["category_counts"]),
            "category_counts": coverage["category_counts"],
            "selected_ids_sha256": digest([i["id"] for i in coverage["items"]]),
            "selected_categories_sha256": digest(
                [{"id": i["id"], "category": i["category"]} for i in coverage["items"]]
            ),
            "generation": coverage["protocol"]["generation"],
            "source": source_definition,
            "scorer_bindings": coverage["scoring_bindings"],
            "source_records": coverage["source_records"],
            "exclusions": coverage["exclusions"],
        },
        "common_runtime": common,
        "models": summaries,
        "interpretation": source["purpose"]
        + "; "
        + source["metric"]
        + ". "
        + coverage["interpretation"],
    }
    bundle = {"report": {**payload, "collection_id": digest(payload)}, "cases": cases}
    validate(bundle)
    return bundle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepared", type=Path, default=PREPARED)
    parser.add_argument("--returns", type=Path, required=True)
    parser.add_argument(
        "--pilot-prepared",
        type=Path,
        default=PROJECT_ROOT / "data/processed/evaluation/five-dataset-suite",
    )
    parser.add_argument("--pilot-returns", type=Path, required=True)
    parser.add_argument("--dataset", choices=KEYS, action="append")
    args = parser.parse_args()
    receipts = []
    for key in args.dataset or KEYS:
        bundle = collect_full(
            args.prepared, args.returns, args.pilot_prepared, args.pilot_returns, key
        )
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
                "missing_returns": len(report["missing_returns"]),
                "publication": "not_requested",
            }
        )
    print(json.dumps({"collections": receipts}, indent=2))


if __name__ == "__main__":
    main()
