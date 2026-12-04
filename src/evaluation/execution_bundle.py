"""Private, checksummed inference transfer bundles. Gold remains on the scoring machine."""

import argparse
import gzip
import hashlib
import json
import shutil
import tarfile
import tempfile
from collections import Counter
from pathlib import Path, PurePosixPath

from src.config import PROJECT_ROOT

SCHEMA = "agent-scored-execution-v1"
RUNNER_FILES = (
    "src/config.py",
    "src/evaluation/__init__.py",
    "src/evaluation/execution_bundle.py",
    "src/evaluation/checkpoints.py",
    "src/evaluation/scored_runner.py",
    "src/evaluation/gpu_backend.py",
    "scripts/hpc/setup_evaluation.sh",
    "scripts/hpc/evaluation.slurm",
    "scripts/hpc/submit_evaluation.sh",
    "scripts/hpc/export_evaluation.sh",
    "docs/SCORED_EVALUATION.md",
)


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
    ).hexdigest()


def sha256(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text())


def read_rows(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines()]


def safe_path(root, name):
    relative = PurePosixPath(name)
    if relative.is_absolute() or ".." in relative.parts or str(relative) != name:
        raise ValueError("Unsafe bundle path")
    path = (Path(root) / name).resolve()
    if not path.is_relative_to(Path(root).resolve()):
        raise ValueError("Bundle path escapes root")
    return path


def verify_execution(root):
    """Standard-library-only verification, including every frozen source binding."""
    root = Path(root)
    execution = read_json(root / "execution_manifest.json")
    if (
        execution["schema"] != SCHEMA
        or digest({k: v for k, v in execution.items() if k != "execution_id"})
        != execution["execution_id"]
        or (root / "EXECUTION_ID").read_text().strip() != execution["execution_id"]
    ):
        raise ValueError("Execution identity mismatch")
    for name, expected in execution["files"].items():
        if sha256(safe_path(root, name)) != expected:
            raise ValueError(f"Execution file integrity mismatch: {name}")
    directory = safe_path(root, execution["evaluation_directory"])
    manifest = read_json(directory / "manifest.json")
    if (
        digest({k: v for k, v in manifest.items() if k != "freeze_id"}) != manifest["freeze_id"]
        or manifest["freeze_id"] != execution["freeze_id"]
    ):
        raise ValueError("Frozen identity mismatch")
    if (directory / "gold.jsonl").exists():
        raise ValueError("Answer key must not be present in the inference bundle")
    required = set(RUNNER_FILES) | {"EXECUTION_ID", "execution_manifest.json"}
    for group in ("bindings", "configuration_bindings"):
        for name, expected in manifest[group].items():
            required.add(name)
            if sha256(safe_path(root, name)) != expected:
                raise ValueError(f"Frozen source binding mismatch: {name}")
    protocol_path = "config/pilot_evaluation.json"
    required.add(protocol_path)
    if sha256(root / protocol_path) != manifest["protocol_sha256"]:
        raise ValueError("Protocol binding mismatch")
    for name, expected in manifest["artifacts"].items():
        if name == "gold.jsonl":
            continue
        relative = f"{execution['evaluation_directory']}/{name}"
        required.add(relative)
        if sha256(safe_path(root, relative)) != expected:
            raise ValueError("Frozen inference artifact integrity mismatch")
    required.add(f"{execution['evaluation_directory']}/manifest.json")
    models = manifest["models"]
    if len(models) != 2 or len({m["key"] for m in models}) != 2:
        raise ValueError("Execution requires the frozen two-model cohort")
    for model in models:
        for name, expected in model["files"].items():
            relative = f"tokenizers/{model['key']}/{model['revision']}/{name}"
            required.add(relative)
            if sha256(safe_path(root, relative)) != expected:
                raise ValueError("Tokenizer binding mismatch")
    # Extra logs and Python bytecode are fine; unlisted inputs cannot replace verified files.
    if required - {"EXECUTION_ID", "execution_manifest.json"} != set(execution["files"]):
        raise ValueError("Execution inventory mismatch")
    items = read_rows(directory / "items.jsonl")
    ids = [r["id"] for r in items]
    if ids != manifest["selected_ids"] or len(ids) != len(set(ids)):
        raise ValueError("Inference IDs mismatch")
    if dict(Counter(r["category"] for r in items)) != {
        c: manifest["protocol"]["examples_per_category"] for c in manifest["protocol"]["categories"]
    }:
        raise ValueError("Category coverage mismatch")
    if any("gold" in item or "ground_truth" in item for item in items):
        raise ValueError("Answer fields in inference inputs")
    for model in models:
        prompts = read_rows(directory / f"prompts-{model['key']}.jsonl")
        if [p["id"] for p in prompts] != ids:
            raise ValueError("Prompt IDs mismatch")
        for prompt in prompts:
            if (
                hashlib.sha256(prompt["rendered_prompt"].encode()).hexdigest()
                != prompt["rendered_prompt_sha256"]
            ):
                raise ValueError("Prompt hash mismatch")
    return execution, manifest, directory


def package(frozen, output, project=PROJECT_ROOT):
    from src.evaluation.frozen_bundle import verify_frozen

    frozen, project, output = Path(frozen), Path(project), Path(output)
    verify_frozen(frozen)
    manifest = read_json(frozen / "manifest.json")
    evaluation = f"evaluation/{manifest['freeze_id']}"
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary) / "agent-scored-evaluation"
        root.mkdir()

        def copy(source, relative):
            target = safe_path(root, relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)

        sources = set(RUNNER_FILES) | set(manifest["bindings"])
        sources.update(manifest["configuration_bindings"])
        sources.add("config/pilot_evaluation.json")
        for name in sources:
            copy(safe_path(project, name), name)
        for name in {"manifest.json", *manifest["artifacts"]} - {"gold.jsonl"}:
            copy(frozen / name, f"{evaluation}/{name}")
        for model in manifest["models"]:
            base = f"{model['key']}/{model['revision']}"
            for name in model["files"]:
                copy(
                    safe_path(project / "data/raw/evaluation_tokenizers" / base, name),
                    f"tokenizers/{base}/{name}",
                )
        payload = {
            "schema": SCHEMA,
            "freeze_id": manifest["freeze_id"],
            "evaluation_directory": evaluation,
            "files": {
                path.relative_to(root).as_posix(): sha256(path)
                for path in sorted(root.rglob("*"))
                if path.is_file()
            },
        }
        execution_id = digest(payload)
        (root / "execution_manifest.json").write_text(
            json.dumps({**payload, "execution_id": execution_id}, indent=2, sort_keys=True) + "\n"
        )
        (root / "EXECUTION_ID").write_text(execution_id + "\n")
        verify_execution(root)
        # Stable tar/gzip bytes, with no machine-specific paths, ownership or timestamps.
        with (
            output.open("wb") as raw,
            gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as zipped,
        ):
            with tarfile.open(fileobj=zipped, mode="w") as archive:
                for path in sorted(root.rglob("*")):
                    if path.is_file():
                        info = archive.gettarinfo(path, f"{root.name}/{path.relative_to(root)}")
                        info.uid = info.gid = info.mtime = 0
                        info.uname = info.gname = ""
                        info.mode = 0o644
                        with path.open("rb") as stream:
                            archive.addfile(info, stream)
    checksum = sha256(output)
    output.with_suffix(output.suffix + ".sha256").write_text(f"{checksum}  {output.name}\n")
    return {"execution_id": execution_id, "archive": str(output), "sha256": checksum}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frozen", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--check", type=Path)
    args = parser.parse_args()
    if args.check:
        execution, manifest, _ = verify_execution(args.check)
        print(
            json.dumps(
                {
                    "status": "verified",
                    "execution_id": execution["execution_id"],
                    "planned_generations": len(manifest["selected_ids"]) * 2,
                },
                indent=2,
            )
        )
    else:
        if not args.frozen or not args.output:
            parser.error("--frozen and --output are required when packaging")
        print(json.dumps(package(args.frozen, args.output), indent=2))


if __name__ == "__main__":
    main()
