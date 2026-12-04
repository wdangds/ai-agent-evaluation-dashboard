"""Run a frozen inference bundle; never load gold answers or execute generated tools."""

import argparse
import json
import os
import signal
import socket
import time
from pathlib import Path

from src.config import PROJECT_ROOT
from src.evaluation.checkpoints import Journal, atomic_json, bind, exclusive, now
from src.evaluation.execution_bundle import (
    digest,
    execution_models,
    read_json,
    read_rows,
    verify_execution,
)


def request_binding(execution, manifest, model, gate):
    return {
        "execution_id": execution["execution_id"],
        "freeze_id": manifest["freeze_id"],
        "model_key": model["key"],
        "model_id": model["model_id"],
        "revision": model["revision"],
        "runtime_gate_sha256": digest(gate),
        "generation": manifest["protocol"]["generation"],
    }


def run_items(journal, prompts, backend, runtime_sha256, job_id, deadline, should_stop):
    """Injectable orchestration: captured wrong/malformed/budget outcomes are final."""
    journal.recover()
    pending = set(journal.pending())
    for prompt in prompts:
        if prompt["id"] not in pending:
            continue
        # Leave enough time for a complete item and atomic checkpoint before the job ends.
        if should_stop() or time.monotonic() + 150 >= deadline:
            break
        journal.start(prompt["id"], runtime_sha256, job_id)
        try:
            outcome = backend.generate(prompt)
        except Exception as error:
            # Do not record exception text: library errors can contain local paths or tokens.
            journal.finish(
                prompt["id"],
                {
                    "state": "infrastructure_failure",
                    "error_type": type(error).__name__,
                },
            )
            journal.summary()
            raise
        journal.finish(prompt["id"], outcome)
        summary = journal.summary()
        print(
            f"Captured {summary['captured_outcomes']}/{summary['expected']}: "
            f"{prompt['id']} ({outcome['state']})",
            flush=True,
        )
    return journal.summary()


def run(args):
    started = time.monotonic()
    execution, manifest, directory = verify_execution(args.root)
    if args.mode == "check":
        return {
            "status": "verified",
            "execution_id": execution["execution_id"],
            "models": [m["key"] for m in execution_models(execution, manifest, args.root)],
            "examples_per_model": len(manifest["selected_ids"]),
        }, 0
    gate_path = args.root / "runtime_gate.json"
    if args.mode == "validate":
        from src.evaluation.gpu_backend import validate_runtime

        gate = validate_runtime(args.root, execution, manifest, directory, args.image)
        bind(gate_path, gate)
        return {
            "status": "cpu_runtime_validated",
            "execution_id": execution["execution_id"],
            "container_sha256": gate["container_sha256"],
            "model_weights_loaded": False,
            "generations": 0,
        }, 0
    if not gate_path.exists():
        raise ValueError("Run setup_evaluation.sh to validate the container before submission")
    receipt = read_json(gate_path)
    gate = receipt["binding"]
    if (
        receipt["binding_sha256"] != digest(gate)
        or gate["execution_id"] != execution["execution_id"]
    ):
        raise ValueError("CPU runtime gate identity mismatch")
    models = {m["key"]: m for m in execution_models(execution, manifest, args.root)}
    if args.model_key not in models:
        raise ValueError("Select one model from the frozen cohort")
    model = models[args.model_key]
    output = args.output / execution["execution_id"] / model["key"]
    stopped = [False]

    def stop(_signum, _frame):
        stopped[0] = True

    for signum in (signal.SIGTERM, signal.SIGUSR1, signal.SIGINT):
        signal.signal(signum, stop)
    # CPU validation and downloads are part of the wall budget, not per-item latency.
    deadline = started + 6900
    if os.environ.get("SLURM_JOB_END_TIME"):
        deadline = min(
            deadline, time.monotonic() + float(os.environ["SLURM_JOB_END_TIME"]) - time.time() - 60
        )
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
        # Retry exhaustion fails before requesting/downloading weights again.
        if any(
            len(journal.records[item]["attempts"]) >= 3
            for item in journal.pending()
            if item in journal.records
        ):
            raise ValueError("Infrastructure retry limit reached; inspect prior attempts")
        from src.evaluation.gpu_backend import Backend

        backend = Backend(args.root, manifest, directory, model, args.cache, gate, args.image)
        runtime_sha256 = bind(output / "runtime.json", backend.runtime)
        session = {
            "started_at": now(),
            "job_id": os.environ.get("SLURM_JOB_ID", "interactive"),
            "array_job_id": os.environ.get("SLURM_ARRAY_JOB_ID"),
            "array_task_id": os.environ.get("SLURM_ARRAY_TASK_ID"),
            "hostname": socket.gethostname(),
            "runtime_sha256": runtime_sha256,
            "load_and_weight_verification_seconds": backend.load_seconds,
        }
        atomic_json(output / "sessions" / f"{time.time_ns()}.json", session)
        prompts = read_rows(directory / f"prompts-{model['key']}.jsonl")
        summary = run_items(
            journal,
            prompts,
            backend,
            runtime_sha256,
            session["job_id"],
            deadline,
            lambda: stopped[0],
        )
        return summary, 0 if summary["status"] == "complete" else 3


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("check", "validate", "run"), default="check")
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--model-key")
    parser.add_argument(
        "--image",
        type=Path,
        default=Path("/share/resources/containers/apptainer/pytorch-2.11.0.sif"),
    )
    scratch = Path("/scratch") / os.environ.get("USER", "unknown")
    parser.add_argument("--cache", type=Path, default=scratch / "agent-dashboard-preflight/hub")
    parser.add_argument("--output", type=Path, default=scratch / "agent-dashboard-evaluation")
    args = parser.parse_args()
    result, code = run(args)
    print(json.dumps(result, indent=2))
    raise SystemExit(code)


if __name__ == "__main__":
    main()
