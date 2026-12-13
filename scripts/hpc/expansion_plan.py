#!/usr/bin/env python3
"""Plan every unfinished model/chunk; native workers retain all runtime/scoring gates."""

import argparse
import json
import sys
import time
from itertools import zip_longest
from pathlib import Path


def chunk_state(experiment, output, track, model, chunk):
    from src.evaluation.checkpoints import OUTCOMES, STATES, read_record
    from src.evaluation.diversity import verified
    from src.evaluation.execution_bundle import digest

    items, _ = experiment.inputs(track, model, chunk)
    ids = {item["id"] for item in items}
    request = experiment.request(track, model, chunk)
    folder = experiment.result(output, track, model, chunk)
    outcomes = {}
    blocked = False
    if (folder / "request.json").exists():
        if verified(folder / "request.json")["binding"] != request:
            raise ValueError("Existing checkpoint request differs from frozen inputs")
    elif any((folder / "cases").glob("*.json")):
        raise ValueError("Case journal has no request binding")
    for path in (folder / "cases").glob("*.json"):
        record = read_record(path, digest(request))
        if record["id"] not in ids or path.stem != digest(record["id"]) or record["id"] in outcomes:
            raise ValueError("Unknown or duplicate journal item")
        attempts = record["attempts"]
        if not 1 <= len(attempts) <= 3 or attempts[-1]["state"] not in STATES:
            raise ValueError("Invalid journal attempts")
        outcomes[record["id"]] = attempts[-1]["state"]
        blocked |= len(attempts) >= 3 and attempts[-1]["state"] not in OUTCOMES
    if len(outcomes) == len(ids) and all(state in OUTCOMES for state in outcomes.values()):
        return "complete"
    return "exhausted" if blocked else "pending"


def inventory(experiment, output, model):
    from src.evaluation.diversity import verified

    if model not in experiment.models:
        raise ValueError("Unknown frozen model")
    queues = []
    complete = blocked = 0
    for track, definition in experiment.manifest["tracks"].items():
        pending = []
        for chunk in range(definition["chunks"]):
            state = chunk_state(experiment, output, track, model, chunk)
            complete += state == "complete"
            blocked += state == "exhausted"
            if state == "pending":
                pending.append((track, model, chunk))
        queues.append(pending)
    # Interleave sources so smaller complete comparisons can return early.
    selected = [row for round_ in zip_longest(*queues) for row in round_ if row is not None]
    smoke = Path(output) / experiment.identifier / "smoke" / model / "runtime.json"
    ready = False
    if smoke.exists():
        gate = verified(smoke)["binding"]
        if (
            gate["suite_sha256"] != experiment.identifier
            or gate["model"] != model
            or gate["status"] != "gpu_infrastructure_pass"
        ):
            raise ValueError("GPU smoke gate changed")
        ready = True
    return selected, {
        "model": model,
        "suite_sha256": experiment.identifier,
        "smoke_ready": ready,
        "complete_chunks": complete,
        "pending_chunks": len(selected),
        "exhausted_chunks": blocked,
        "complete": not selected and not blocked,
    }


def prepare(experiment, output, model, size):
    from src.evaluation.checkpoints import atomic_json
    from src.evaluation.execution_bundle import sha256

    selected, receipt = inventory(experiment, output, model)
    directory = experiment.root / "plans/models" / model / str(time.time_ns())
    directory.mkdir(parents=True)
    files = []
    for index, offset in enumerate(range(0, len(selected), size)):
        path = directory / f"part-{index:03d}.tsv"
        path.write_text("".join(f"{t}\t{m}\t{c}\n" for t, m, c in selected[offset : offset + size]))
        atomic_json(
            path.with_suffix(".json"),
            {"suite_sha256": experiment.identifier, "plan_sha256": sha256(path)},
        )
        files.append(
            {
                "path": path.relative_to(experiment.root).as_posix(),
                "tasks": len(selected[offset : offset + size]),
            }
        )
    smoke = directory / "smoke.tsv"
    smoke.write_text(f"smoke\t{model}\t0\n")
    atomic_json(
        smoke.with_suffix(".json"),
        {"suite_sha256": experiment.identifier, "plan_sha256": sha256(smoke)},
    )
    receipt.update(parts=files, smoke_plan=smoke.relative_to(experiment.root).as_posix())
    path = directory / "submission.json"
    atomic_json(path, receipt)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "status", "models", "describe"))
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model")
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--part-size", type=int, default=500)
    args = parser.parse_args()
    sys.path.insert(0, str(args.root))
    from src.evaluation.diversity import Experiment

    experiment = Experiment(args.root)
    experiment.verify()
    if args.action == "describe":
        if args.plan is None:
            parser.error("--plan required")
        args.plan.resolve().relative_to((args.root / "plans").resolve())
        document = json.loads(args.plan.read_text())
        if document["suite_sha256"] != experiment.identifier:
            raise ValueError("Submission plan belongs to another experiment")
        print(str(document["smoke_ready"]).lower())
        print(document["smoke_plan"])
        print(document["pending_chunks"])
        print(document["exhausted_chunks"])
        for part in document["parts"]:
            print(part["path"] + "\t" + str(part["tasks"]))
        return
    if args.action == "models":
        print("\n".join(experiment.models))
        return
    if args.action == "status":
        for model in experiment.models:
            print(json.dumps(inventory(experiment, args.output, model)[1]), flush=True)
        return
    if not args.model or not 1 <= args.part_size <= 500:
        parser.error("A model and part size 1..500 are required")
    print(prepare(experiment, args.output, args.model, args.part_size))


if __name__ == "__main__":
    main()
