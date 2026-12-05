"""Verify and score a whole cohort from returned private checkpoints, without GPUs."""

import argparse
import gzip
import hashlib
import json
import shutil
import tarfile
import tempfile
from contextlib import contextmanager
from pathlib import Path, PurePosixPath

from src.config import PROJECT_ROOT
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
from src.evaluation.score_results import score, verified_binding

CONFIG = PROJECT_ROOT / "config/evaluation_collection.json"


@contextmanager
def bounded_tar(path):
    # Bound expansion before tarfile parses extended/PAX headers as well as files.
    with tempfile.TemporaryFile() as expanded:
        count = 0
        with gzip.open(path, "rb") as compressed:
            for block in iter(lambda: compressed.read(1024 * 1024), b""):
                count += len(block)
                if count > 256 * 1024 * 1024:
                    raise ValueError("Archive expansion exceeds size limit")
                expanded.write(block)
        expanded.seek(0)
        with tarfile.open(fileobj=expanded, mode="r:") as archive:
            yield archive


def definition(config_path=CONFIG):
    config = read_json(config_path)
    frozen = PROJECT_ROOT / config["frozen_directory"]
    verify_frozen(frozen)
    manifest = read_json(frozen / "manifest.json")
    if manifest["freeze_id"] != config["freeze_id"]:
        raise ValueError("Collection sample does not match the frozen sample")
    keys, executions = [], []
    for entry in config["executions"]:
        root = PROJECT_ROOT / entry["execution_root"]
        execution, parent, directory = verify_execution(root)
        models = execution_models(execution, parent, root)
        if (
            parent != manifest
            or execution["execution_id"] != entry["execution_id"]
            or [m["key"] for m in models] != entry["model_keys"]
        ):
            raise ValueError("Collection execution/sample/model binding mismatch")
        keys.extend(entry["model_keys"])
        executions.append((entry, root, execution, models, directory))
    if keys != config["expected_model_keys"] or len(keys) != len(set(keys)):
        raise ValueError("Collection must partition the declared model cohort")
    return config, frozen, manifest, executions


def plan(config_path=CONFIG):
    config, _, manifest, executions = definition(config_path)
    return {
        "status": "awaiting_returned_results",
        "cohort_id": config["cohort_id"],
        "freeze_id": manifest["freeze_id"],
        "examples_per_model": len(manifest["selected_ids"]),
        "planned_cases": len(manifest["selected_ids"]) * len(config["expected_model_keys"]),
        "executions": [
            {
                "execution_id": e["execution_id"],
                "model_keys": e["model_keys"],
                "slurm_array_job_id": e.get("slurm_array_job_id"),
            }
            for e, *_ in executions
        ],
        "scores_published": False,
        "scheduler_observation": config.get("job_observation"),
    }


def extract_archives(archives, destination, allowed):
    """Bounded extraction into fresh staging; never follow archive links or overwrite inputs."""
    destination = Path(destination)
    receipts = []
    seen = set()
    total_size = 0
    member_count = 0
    for archive_path in archives:
        archive_path = Path(archive_path)
        if archive_path.stat().st_size > 128 * 1024 * 1024:
            raise ValueError("Result archive exceeds compressed size limit")
        receipts.append({"sha256": sha256(archive_path), "bytes": archive_path.stat().st_size})
        with bounded_tar(archive_path) as archive:
            for member in archive:
                member_count += 1
                name = member.name.rstrip("/")
                relative = PurePosixPath(name)
                parts = relative.parts
                if (
                    member_count > 10000
                    or not parts
                    or relative.is_absolute()
                    or ".." in parts
                    or str(relative) != name
                    or parts[0] not in allowed
                    or (len(parts) > 1 and parts[1] not in allowed[parts[0]])
                    or not (member.isdir() or member.isfile())
                    or (member.isdir() and member.size != 0)
                ):
                    raise ValueError("Unsafe, unknown or excessive archive member")
                target = destination / relative
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                if len(parts) < 3 or member.size > 8 * 1024 * 1024:
                    raise ValueError("Invalid result file or file size")
                total_size += member.size
                if total_size > 256 * 1024 * 1024 or name in seen:
                    raise ValueError("Duplicate result files or expanded size limit")
                seen.add(name)
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(member) as source, target.open("xb") as output:
                    shutil.copyfileobj(source, output, length=1024 * 1024)
    return sorted(receipts, key=lambda r: r["sha256"])


def runtime_comparison(runtime, model, generation, expected_versions):
    """Model-specific special token IDs may differ; the other generation rules must agree."""
    settings = runtime["generation_config"]
    if (
        runtime["gpu"] != "NVIDIA RTX A6000"
        or runtime["dtype"] != "bfloat16"
        or runtime["attention_implementation"] != "eager"
        or runtime["seed_per_item"] != generation["seed"]
        or runtime["versions"] != expected_versions
        or settings["do_sample"] is not False
        or settings["num_beams"] != 1
        or settings["max_new_tokens"] != generation["max_new_tokens"]
        or settings["num_return_sequences"] != 1
        or runtime["weights_sha256"].get("config.json") != model["files"]["config.json"]
        or not any(name.endswith(".safetensors") for name in runtime["weights_sha256"])
    ):
        raise ValueError("Returned runtime violates the frozen inference rules")
    if any(
        not isinstance(value, str)
        or len(value) != 64
        or any(c not in "0123456789abcdef" for c in value)
        for value in runtime["weights_sha256"].values()
    ):
        raise ValueError("Invalid returned weight hashes")
    return {
        "container_sha256": runtime["container_sha256"],
        "versions": runtime["versions"],
        "gpu": runtime["gpu"],
        "dtype": runtime["dtype"],
        "attention_implementation": runtime["attention_implementation"],
        "generation_config": {
            k: v
            for k, v in settings.items()
            if k not in {"bos_token_id", "eos_token_id", "pad_token_id"}
        },
        "seed_per_item": runtime["seed_per_item"],
    }


def collect(config_path=CONFIG, results=None, archives=()):
    if (results is None) == (not archives):
        raise ValueError("Choose either a results directory or returned archives")
    config, frozen, manifest, executions = definition(config_path)
    with tempfile.TemporaryDirectory() as temporary:
        if archives:
            results = Path(temporary)
            archive_receipts = extract_archives(
                archives,
                results,
                {entry["execution_id"]: entry["model_keys"] for entry, *_ in executions},
            )
        else:
            results, archive_receipts = Path(results), []
        summaries, cases, sources = [], [], []
        common_runtime = None
        for entry, root, execution, models, _ in executions:
            report, assessed = score(frozen, root, results)
            by_case = {(row["model_key"], row["id"]): row for row in assessed}
            by_model = {row["model_key"]: row for row in report["models"]}
            for model in models:
                result_root = results / execution["execution_id"] / model["key"]
                runtime_path = result_root / "runtime.json"
                runtime_binding = verified_binding(runtime_path) if runtime_path.exists() else None
                if runtime_binding:
                    comparable = runtime_comparison(
                        runtime_binding["binding"],
                        model,
                        manifest["protocol"]["generation"],
                        {
                            **manifest["protocol"]["hpc_target"]["observed_preflight_versions"],
                            "safetensors": "0.8.0",
                            "jinja2": "3.1.6",
                        },
                    )
                    if common_runtime is not None and comparable != common_runtime:
                        raise ValueError("Model runtimes are incompatible for this comparison")
                    common_runtime = comparable
                request_sha = (
                    verified_binding(result_root / "request.json")["binding_sha256"]
                    if result_root.exists()
                    else None
                )
                for item in read_rows(frozen / "items.jsonl"):
                    path = result_root / "cases" / (digest(item["id"]) + ".json")
                    record = read_record(path, request_sha) if path.exists() else None
                    outcome = record["attempts"][-1] if record else {"state": "unseen"}
                    assessment = by_case.get((model["key"], item["id"]))
                    cases.append(
                        {
                            "model_key": model["key"],
                            "item_id": item["id"],
                            "category": item["category"],
                            "state": outcome["state"],
                            "passed": assessment["passed"] if assessment else None,
                            "parseable": assessment["parseable"] if assessment else None,
                            "error_type": assessment["error_type"]
                            if assessment
                            else outcome.get("error_type"),
                            "attempt_count": len(record["attempts"]) if record else 0,
                            "record_sha256": record["record_sha256"] if record else None,
                            "output_sha256": hashlib.sha256(outcome["output"].encode()).hexdigest()
                            if "output" in outcome
                            else None,
                            **{
                                key: outcome.get(key)
                                for key in (
                                    "input_tokens",
                                    "output_tokens",
                                    "generation_seconds",
                                    "first_generation_in_process",
                                    "peak_cuda_allocated_bytes",
                                    "peak_cuda_reserved_bytes",
                                )
                            },
                        }
                    )
                summaries.append(
                    {
                        "model_key": model["key"],
                        "model_id": model["model_id"],
                        "revision": model["revision"],
                        "execution_id": execution["execution_id"],
                        "summary": by_model[model["key"]],
                    }
                )
            sources.append(
                {
                    "execution_id": execution["execution_id"],
                    "extension_id": execution.get("extension_id"),
                    "model_keys": entry["model_keys"],
                }
            )
        captured = sum(row["state"] in OUTCOMES for row in cases)
        if not captured:
            raise ValueError("No captured benchmark outcomes; use --plan while jobs are queued")
        payload = {
            "schema": "agent-scored-collection-v1",
            "cohort_id": config["cohort_id"],
            "freeze_id": manifest["freeze_id"],
            "scorer_id": manifest["protocol"]["scorer_id"],
            "scoring_code_sha256": sha256(PROJECT_ROOT / "src/evaluation/score_results.py"),
            "collection_code_sha256": sha256(Path(__file__)),
            "configuration_sha256": sha256(config_path),
            "cases_sha256": digest(cases),
            "expected_cases": len(cases),
            "captured_cases": captured,
            "complete": captured == len(cases),
            "sources": sources,
            "archives": archive_receipts,
            "sample": {
                "categories": manifest["protocol"]["categories"],
                "examples_per_category": manifest["protocol"]["examples_per_category"],
                "selected_ids_sha256": digest(manifest["selected_ids"]),
                "selected_categories_sha256": digest(
                    [
                        {"id": row["id"], "category": row["category"]}
                        for row in read_rows(frozen / "items.jsonl")
                    ]
                ),
                "generation": manifest["protocol"]["generation"],
                "source": manifest.get("source"),
                "scorer_bindings": manifest["bindings"],
            },
            "common_runtime": common_runtime,
            "models": summaries,
            "interpretation": "Project-specific BFCL subset; descriptive checkpoint comparison only. "
            "Incomplete coverage withholds overall model accuracy. "
            "No general agent/family ranking or official leaderboard claim.",
        }
        return {"report": {**payload, "collection_id": digest(payload)}, "cases": cases}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=CONFIG)
    parser.add_argument("--plan", action="store_true")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--results", type=Path)
    source.add_argument("--archive", action="append", type=Path, default=[])
    parser.add_argument(
        "--output", type=Path, default=PROJECT_ROOT / "data/processed/scored_results"
    )
    args = parser.parse_args()
    try:
        if args.plan:
            print(json.dumps(plan(args.config), indent=2))
        else:
            bundle = collect(args.config, args.results, args.archive)
            path = args.output / bundle["report"]["collection_id"] / "bundle.json"
            atomic_json(path, bundle)
            print(
                json.dumps(
                    {
                        "collection_id": bundle["report"]["collection_id"],
                        "captured_cases": bundle["report"]["captured_cases"],
                        "expected_cases": bundle["report"]["expected_cases"],
                        "complete": bundle["report"]["complete"],
                        "bundle_path": str(path),
                    },
                    indent=2,
                )
            )
    except Exception as error:
        parser.exit(
            1,
            f"Collection failed ({type(error).__name__}); verify private archives, frozen inputs and runtime bindings.\n",
        )


if __name__ == "__main__":
    main()
