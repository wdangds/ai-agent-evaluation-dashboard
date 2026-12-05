"""CPU planning and bounded private result exports; scheduler commands stay outside the container."""

import argparse
import gzip
import json
import os
import tarfile
import time
from pathlib import Path

from src.config import PROJECT_ROOT
from src.evaluation.checkpoints import OUTCOMES, atomic_json, read_record
from src.evaluation.execution_bundle import digest, read_json, sha256
from src.evaluation.full_suite_bundle import verify_suite
from src.evaluation.scored_runner import request_binding


def verified_binding(path):
    value = read_json(path)
    if digest(value["binding"]) != value["binding_sha256"]:
        raise ValueError("Result binding checksum mismatch")
    return value


def task_state(result, execution, manifest, model, gate):
    """Read only: never repair interrupted journals while planning or overwrite captured outputs."""
    request = request_binding(execution, manifest, model, gate)
    if not (result / "request.json").exists():
        if result.exists() and any(result.rglob("*.json")):
            raise ValueError("Orphaned output without request binding")
        return "pending"
    if verified_binding(result / "request.json")["binding"] != request:
        raise ValueError("Output request binding mismatch")
    states, exhausted = {}, False
    for path in (result / "cases").glob("*.json"):
        record = read_record(path, digest(request))
        if (
            record["id"] not in manifest["selected_ids"]
            or path.stem != digest(record["id"])
            or record["id"] in states
            or len(record["attempts"]) > 3
        ):
            raise ValueError("Invalid returned case inventory")
        state = record["attempts"][-1]["state"]
        states[record["id"]] = state
        exhausted |= state not in OUTCOMES and len(record["attempts"]) >= 3
    if len(states) == len(manifest["selected_ids"]) and all(s in OUTCOMES for s in states.values()):
        return "complete"
    return "exhausted" if exhausted else "pending"


def plan(root, output, dataset, limit):
    if not 1 <= limit <= 500:
        raise ValueError("Limit must be between 1 and 500 array tasks per submission")
    suite = verify_suite(root)
    if dataset not in suite["dataset_keys"]:
        raise ValueError("Unknown frozen dataset key")
    selected, complete, remaining, exhausted = [], 0, 0, 0
    for key in suite["chunk_keys"]:
        if key.split("/")[0] != dataset:
            continue
        path = root / "datasets" / key / "manifest.json"
        if sha256(path) != suite["files"][f"datasets/{key}/manifest.json"]:
            raise ValueError("Chunk manifest changed")
        manifest = read_json(path)
        execution = {
            "execution_id": digest([suite["suite_sha256"], key, manifest["freeze_id"]]),
            "freeze_id": manifest["freeze_id"],
        }
        gate = verified_binding(root / "gates" / (key + ".json"))["binding"]
        if gate["execution_id"] != execution["execution_id"]:
            raise ValueError("Run setup_full_suite.sh before submitting")
        for model in manifest["models"]:
            state = task_state(
                output / suite["suite_sha256"] / key / model["key"],
                execution,
                manifest,
                model,
                gate,
            )
            if state == "complete":
                complete += 1
            elif state == "exhausted":
                exhausted += 1
            else:
                remaining += 1
                if len(selected) < limit:
                    selected.append((key, model["key"]))
    directory = root / "plans" / dataset
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{time.time_ns()}.tsv"
    path.write_text("".join(f"{key}\t{model}\n" for key, model in selected))
    atomic_json(
        path.with_suffix(".json"),
        {
            "complete_tasks": complete,
            "selected_tasks": len(selected),
            "pending_tasks": remaining,
            "exhausted_tasks": exhausted,
            "suite_sha256": suite["suite_sha256"],
            "plan_sha256": sha256(path),
        },
    )
    print(path)


def export(root, output, destination):
    suite = verify_suite(root)
    destination.mkdir(parents=True, exist_ok=True)
    receipts = []
    for key in suite["chunk_keys"]:
        result = output / suite["suite_sha256"] / key
        if not result.exists():
            continue
        dataset, chunk = key.split("/")
        archive = destination / f"suite-{dataset}-{chunk}-{suite['suite_sha256']}.tar.gz"
        # Write atomically; one bounded chunk per archive for the existing safe extractor.
        temporary = archive.with_suffix(".partial")
        size, entries = 0, 0
        with (
            temporary.open("wb") as raw,
            gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as zipped,
            tarfile.open(fileobj=zipped, mode="w") as stream,
        ):
            for path in sorted(result.rglob("*")):
                if path.is_symlink():
                    raise ValueError("Result links cannot be exported")
                if not path.is_file() or path.suffix != ".json":
                    continue
                length = path.stat().st_size
                size += length
                entries += 1
                if length > 8 * 1024 * 1024 or size > 240 * 1024 * 1024 or entries > 9000:
                    raise ValueError("Chunk return exceeds bounded extractor limits")
                stream.add(
                    path, arcname=chunk + "/" + path.relative_to(result).as_posix(), recursive=False
                )
        if temporary.stat().st_size > 128 * 1024 * 1024:
            raise ValueError("Compressed chunk return exceeds extractor limit")
        os.replace(temporary, archive)
        checksum = sha256(archive)
        archive.with_name(archive.name + ".sha256").write_text(f"{checksum}  {archive.name}\n")
        receipts.append({"dataset_chunk": key, "archive": archive.name, "sha256": checksum})
    atomic_json(
        destination / "exports.json", {"suite_sha256": suite["suite_sha256"], "archives": receipts}
    )
    print(
        json.dumps(
            {
                "folder": str(destination),
                "exported_chunks": len(receipts),
                "scores_published": False,
            },
            indent=2,
        )
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "export"))
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("/scratch") / os.environ.get("USER", "unknown") / "agent-dashboard-full-suite",
    )
    parser.add_argument("--dataset")
    parser.add_argument("--limit-tasks", type=int, default=100)
    parser.add_argument("--destination", type=Path)
    args = parser.parse_args()
    if args.action == "plan":
        if not args.dataset:
            parser.error("--dataset is required")
        plan(args.root, args.output, args.dataset, args.limit_tasks)
    else:
        if not args.destination:
            parser.error("--destination is required")
        export(args.root, args.output, args.destination)


if __name__ == "__main__":
    main()
