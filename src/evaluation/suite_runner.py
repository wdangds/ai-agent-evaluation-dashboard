"""Run one pinned model/dataset pair with the existing GPU backend and journals."""

import argparse
import json
import os
import signal
import time
from pathlib import Path

from src.config import PROJECT_ROOT
from src.evaluation.checkpoints import Journal, atomic_json, bind, exclusive, now
from src.evaluation.execution_bundle import digest, read_json, read_rows, sha256
from src.evaluation.scored_runner import request_binding, run_items
from src.evaluation.suite_bundle import verify_suite


def validate(root, image):
    from src.evaluation.gpu_backend import versions

    suite = verify_suite(root)
    manifests = {
        key: read_json(Path(root) / "datasets" / key / "manifest.json")
        for key in suite["dataset_keys"]
    }
    first = next(iter(manifests.values()))
    if str(image) != first["protocol"]["hpc_target"]["container"]:
        raise ValueError("Unexpected container path")
    image_hash, observed = sha256(image), versions(first)
    for key, manifest in manifests.items():
        if (
            image_hash != manifest["protocol"]["expected_container_sha256"]
            or versions(manifest) != observed
        ):
            raise ValueError("Container/runtime differs from the previously completed cohort")
        execution_id = digest([suite["suite_sha256"], key, manifest["freeze_id"]])
        gate = {
            "execution_id": execution_id,
            "container_sha256": image_hash,
            "versions": observed,
            "tokenization_sha256": {m["key"]: m["tokenization_sha256"] for m in manifest["models"]},
        }
        bind(Path(root) / "gates" / f"{key}.json", gate)
    return {
        "status": "suite_runtime_validated",
        "datasets": len(manifests),
        "models": len(first["models"]),
        "model_weights_loaded": False,
        "generations": 0,
        "tokenization_replay": "Every worker replays its full pinned sample before loading weights",
    }


def run(args):
    from src.evaluation.gpu_backend import Backend

    started = time.monotonic()
    suite, execution, manifest, directory = verify_suite(args.root, args.dataset)
    model = next((m for m in manifest["models"] if m["key"] == args.model_key), None)
    if model is None:
        raise ValueError("Unknown frozen model key")
    receipt = read_json(args.root / "gates" / f"{args.dataset}.json")
    gate = receipt["binding"]
    if (
        digest(gate) != receipt["binding_sha256"]
        or gate["execution_id"] != execution["execution_id"]
    ):
        raise ValueError("Runtime gate mismatch; run setup_suite.sh")
    stopped = [False]
    for signum in (signal.SIGTERM, signal.SIGUSR1, signal.SIGINT):
        signal.signal(signum, lambda *_: stopped.__setitem__(0, True))
    deadline = started + 6900
    if os.environ.get("SLURM_JOB_END_TIME"):
        deadline = min(
            deadline, time.monotonic() + float(os.environ["SLURM_JOB_END_TIME"]) - time.time() - 60
        )
    output = args.output / suite["suite_sha256"] / args.dataset / model["key"]
    with exclusive(output):
        bind(output / "runtime_gate.json", gate)
        journal = Journal(
            output,
            request_binding(execution, manifest, model, gate),
            manifest["selected_ids"],
            max_attempts=3,
        )
        journal.recover()
        if not journal.pending():
            return journal.summary(), 0
        if any(
            len(journal.records[item]["attempts"]) >= 3
            for item in journal.pending()
            if item in journal.records
        ):
            raise ValueError("Infrastructure retry limit reached")
        backend = Backend(args.root, manifest, directory, model, args.cache, gate, args.image)
        runtime_sha = bind(output / "runtime.json", backend.runtime)
        atomic_json(
            output / "sessions" / f"{time.time_ns()}.json",
            {
                "started_at": now(),
                "job_id": os.environ.get("SLURM_JOB_ID"),
                "runtime_sha256": runtime_sha,
                "load_seconds": backend.load_seconds,
            },
        )
        summary = run_items(
            journal,
            read_rows(directory / f"prompts-{model['key']}.jsonl"),
            backend,
            runtime_sha,
            os.environ.get("SLURM_JOB_ID", "interactive"),
            deadline,
            lambda: stopped[0],
        )
        return summary, 0 if summary["status"] == "complete" else 3


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("check", "validate", "run"), default="check")
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--dataset")
    parser.add_argument("--model-key")
    parser.add_argument(
        "--image",
        type=Path,
        default=Path("/share/resources/containers/apptainer/pytorch-2.11.0.sif"),
    )
    scratch = Path("/scratch") / os.environ.get("USER", "unknown")
    parser.add_argument("--cache", type=Path, default=scratch / "agent-dashboard-preflight/hub")
    parser.add_argument("--output", type=Path, default=scratch / "agent-dashboard-suite")
    args = parser.parse_args()
    if args.mode == "validate":
        result, code = validate(args.root, args.image), 0
    elif args.mode == "check":
        suite = verify_suite(args.root)
        result, code = (
            {
                "status": "verified",
                "suite_sha256": suite["suite_sha256"],
                "datasets": suite["dataset_keys"],
            },
            0,
        )
    else:
        if not args.dataset or not args.model_key:
            parser.error("--dataset and --model-key are required for run")
        result, code = run(args)
    print(json.dumps(result, indent=2))
    raise SystemExit(code)


if __name__ == "__main__":
    main()
