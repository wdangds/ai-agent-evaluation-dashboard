"""Private, checksummed inference transfer bundles. Gold remains on the scoring machine."""

import argparse
import gzip
import hashlib
import json
import re
import shutil
import tarfile
import tempfile
from collections import Counter
from pathlib import Path, PurePosixPath

from src.config import PROJECT_ROOT

SCHEMA = "agent-scored-execution-v1"
EXTENSION_SCHEMA = "agent-scored-execution-extension-v1"
COHORT_SCHEMA = "agent-scored-execution-cohort-extension-v1"
COHORT_FILES = (
    "src/evaluation/cohort_extension.py",
    "src/evaluation/template_rendering.py",
    "config/small_model_evaluation_extension.json",
    "docs/SMALL_MODEL_EVALUATION.md",
)
EXTENSION_FILES = (
    "src/evaluation/hermes_extension.py",
    "config/hermes_evaluation_extension.json",
    "docs/HERMES_EVALUATION.md",
)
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


def execution_models(execution, manifest, root):
    """An extension runs only its added checkpoint; the parent freeze stays intact."""
    if execution["schema"] == SCHEMA:
        return manifest["models"]
    extension = read_json(safe_path(root, execution["extension_directory"]) / "manifest.json")
    return extension["models"] if execution["schema"] == COHORT_SCHEMA else [extension["model"]]


def verify_cohort_extension(extension, manifest, prompts, protocol_path):
    """Bind an explicit added cohort to the unchanged parent cases and generation rules."""
    protocol = extension["protocol"]
    models = extension["models"]
    keys = [m["key"] for m in models]
    if (
        extension["schema"] != "agent-evaluation-cohort-extension-v1"
        or digest({k: v for k, v in extension.items() if k != "extension_id"})
        != extension["extension_id"]
        or extension["parent_freeze_id"] != manifest["freeze_id"]
        or protocol["parent_freeze_id"] != manifest["freeze_id"]
        or protocol["parent_protocol_id"] != manifest["protocol"]["protocol_id"]
        or extension["selected_ids_sha256"] != digest(manifest["selected_ids"])
        or extension["generation_sha256"] != digest(manifest["protocol"]["generation"])
        or extension["selected_examples"] != len(manifest["selected_ids"])
        or not 1 <= len(keys) <= 10
        or len(set(keys)) != len(keys)
        or keys != protocol["model_keys"]
        or set(keys) & {m["key"] for m in manifest["models"]}
        or set(keys) & {m["model_key"] for m in protocol["deferred"]}
        or any(not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", key) for key in keys)
        or extension["protocol_sha256"] != sha256(protocol_path)
        or read_json(protocol_path) != protocol
        or set(extension["prompts_sha256"]) != set(keys)
        or extension["exploration_id"] != protocol["expected_exploration_id"]
        or extension["exploration_archive_sha256"]
        != protocol["expected_exploration_archive_sha256"]
    ):
        raise ValueError("Cohort extension binding mismatch")
    for model in models:
        clock = protocol.get("template_clock")
        if model["key"] == (clock or {}).get("model_key"):
            if model.get("render_clock") != {key: clock[key] for key in ("date", "format")}:
                raise ValueError("Cohort template clock mismatch")
        elif model.get("render_clock"):
            raise ValueError("An unreviewed checkpoint received a template clock")
        if (
            not re.fullmatch(r"[0-9a-f]{40}", model["revision"])
            or not 500_000_000 <= model["parameters"] <= 4_000_000_000
            or model["max_position_embeddings"]
            < manifest["protocol"]["generation"]["context_tokens"]
            or model["license_declared"] != protocol["admission_review"][model["key"]]["license"]
            or sha256(Path(prompts) / f"prompts-{model['key']}.jsonl")
            != extension["prompts_sha256"][model["key"]]
            or not re.fullmatch(r"[0-9a-f]{64}", model["tokenization_sha256"])
            or model["expected_weight_files_sha256"].get("config.json")
            != model["files"]["config.json"]
        ):
            raise ValueError("Cohort model evidence mismatch")


def verify_extension(extension, manifest, prompt_path, protocol_path):
    if (
        extension["schema"] != "agent-evaluation-extension-v1"
        or digest({k: v for k, v in extension.items() if k != "extension_id"})
        != extension["extension_id"]
        or extension["parent_freeze_id"] != manifest["freeze_id"]
        or extension["protocol"]["parent_freeze_id"] != manifest["freeze_id"]
        or extension["protocol"]["parent_protocol_id"] != manifest["protocol"]["protocol_id"]
        or extension["selected_ids_sha256"] != digest(manifest["selected_ids"])
        or extension["generation_sha256"] != digest(manifest["protocol"]["generation"])
        or extension["selected_examples"] != len(manifest["selected_ids"])
        or extension["model"]["key"] != "hermes2"
        or extension["protocol"]["model_key"] != "hermes2"
        or extension["model"]["key"] in {m["key"] for m in manifest["models"]}
        or extension["protocol_sha256"] != sha256(protocol_path)
        or read_json(protocol_path) != extension["protocol"]
        or extension["prompts_sha256"] != sha256(prompt_path)
    ):
        raise ValueError("Evaluation extension binding mismatch")


def verify_execution(root):
    """Standard-library-only verification, including every frozen source binding."""
    root = Path(root)
    execution = read_json(root / "execution_manifest.json")
    if (
        execution["schema"] not in {SCHEMA, EXTENSION_SCHEMA, COHORT_SCHEMA}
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
    if execution["schema"] == EXTENSION_SCHEMA:
        extension_name = f"{execution['extension_directory']}/manifest.json"
        required.update({extension_name, "MODEL_KEYS", *EXTENSION_FILES})
        extension = read_json(safe_path(root, extension_name))
        if execution["extension_id"] != extension["extension_id"]:
            raise ValueError("Execution extension identity mismatch")
        prompt_name = f"{execution['evaluation_directory']}/prompts-hermes2.jsonl"
        required.add(prompt_name)
        verify_extension(
            extension,
            manifest,
            safe_path(root, prompt_name),
            root / "config/hermes_evaluation_extension.json",
        )
        if (root / "MODEL_KEYS").read_text() != "hermes2\n":
            raise ValueError("Extension must submit only Hermes")
        models = [*models, extension["model"]]
    elif execution["schema"] == COHORT_SCHEMA:
        extension_name = f"{execution['extension_directory']}/manifest.json"
        required.update({extension_name, "MODEL_KEYS", *COHORT_FILES})
        extension = read_json(safe_path(root, extension_name))
        if execution["extension_id"] != extension["extension_id"]:
            raise ValueError("Execution cohort identity mismatch")
        verify_cohort_extension(
            extension, manifest, directory, root / "config/small_model_evaluation_extension.json"
        )
        keys = [m["key"] for m in extension["models"]]
        if (root / "MODEL_KEYS").read_text() != "".join(key + "\n" for key in keys):
            raise ValueError("Cohort model-key inventory mismatch")
        required.update(f"{execution['evaluation_directory']}/prompts-{key}.jsonl" for key in keys)
        models = [*models, *extension["models"]]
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
            limits = manifest["protocol"]["generation"]
            if (
                not isinstance(prompt["input_tokens"], int)
                or isinstance(prompt["input_tokens"], bool)
                or not 0 < prompt["input_tokens"] <= limits["max_rendered_input_tokens"]
                or prompt["input_tokens"] + limits["max_new_tokens"] > limits["context_tokens"]
            ):
                raise ValueError("Prompt budget mismatch")
    return execution, manifest, directory


def package(frozen, output, project=PROJECT_ROOT, extension=None):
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
        addition = read_json(Path(extension) / "manifest.json") if extension is not None else None
        cohort = (
            addition is not None and addition["schema"] == "agent-evaluation-cohort-extension-v1"
        )
        if extension is not None:
            sources.update(COHORT_FILES if cohort else EXTENSION_FILES)
        for name in sources:
            copy(safe_path(project, name), name)
        for name in {"manifest.json", *manifest["artifacts"]} - {"gold.jsonl"}:
            copy(frozen / name, f"{evaluation}/{name}")
        models = manifest["models"]
        extra = {}
        if extension is not None:
            extension = Path(extension)
            if cohort:
                verify_cohort_extension(
                    addition,
                    manifest,
                    extension,
                    project / "config/small_model_evaluation_extension.json",
                )
                added_models = addition["models"]
            else:
                verify_extension(
                    addition,
                    manifest,
                    extension / "prompts-hermes2.jsonl",
                    project / "config/hermes_evaluation_extension.json",
                )
                added_models = [addition["model"]]
            relative = f"extensions/{addition['extension_id']}"
            copy(extension / "manifest.json", f"{relative}/manifest.json")
            for model in added_models:
                name = f"prompts-{model['key']}.jsonl"
                copy(extension / name, f"{evaluation}/{name}")
            (root / "MODEL_KEYS").write_text("".join(m["key"] + "\n" for m in added_models))
            models = [*models, *added_models]
            extra = {"extension_id": addition["extension_id"], "extension_directory": relative}
        for model in models:
            base = f"{model['key']}/{model['revision']}"
            for name in model["files"]:
                copy(
                    safe_path(project / "data/raw/evaluation_tokenizers" / base, name),
                    f"tokenizers/{base}/{name}",
                )
        payload = {
            "schema": COHORT_SCHEMA
            if cohort
            else EXTENSION_SCHEMA
            if extension is not None
            else SCHEMA,
            **extra,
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
                    "planned_generations": len(manifest["selected_ids"])
                    * len(execution_models(execution, manifest, args.check)),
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
