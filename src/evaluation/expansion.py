"""Extend frozen comparisons with new checkpoints, preserving inputs and scoring bytes."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
from copy import deepcopy
from pathlib import Path

from src.config import PROJECT_ROOT
from src.evaluation.execution_bundle import digest, read_json, read_rows, sha256
from src.evaluation.experiment import Experiments, report_configuration, write


def load_models(config, project, destination, online):
    from huggingface_hub import HfApi, snapshot_download
    from transformers import AutoConfig, AutoTokenizer

    from src.models.exploration import PATTERNS

    models, tokenizers = [], {}
    keys, identities = set(), set()
    for spec in config["models"]:
        model = deepcopy(spec)
        key, revision = model["key"], model["revision"]
        if not re.fullmatch(r"[a-z][a-z0-9_]*", key) or not re.fullmatch(r"[0-9a-f]{40}", revision):
            raise ValueError("Use simple model keys and immutable revisions")
        if key in keys or (model["model_id"], revision) in identities:
            raise ValueError("Duplicate checkpoint/key")
        keys.add(key)
        identities.add((model["model_id"], revision))
        cache = project / "data/raw/evaluation_tokenizers" / key / revision
        if online:
            info = HfApi().model_info(model["model_id"], revision=revision, token=False)
            if (
                info.private
                or info.gated
                or info.sha != revision
                or info.safetensors.total != model["parameters"]
            ):
                raise ValueError("Checkpoint access, revision or parameter declaration changed")
            if info.card_data.to_dict().get("license") != model["license"]:
                raise ValueError("Checkpoint license declaration changed")
            snapshot_download(
                model["model_id"],
                revision=revision,
                local_dir=cache,
                allow_patterns=PATTERNS,
                token=False,
                max_workers=2,
            )
        native = AutoConfig.from_pretrained(cache, trust_remote_code=False, local_files_only=True)
        raw = read_json(cache / "config.json")
        if not 500_000_000 <= model["parameters"] <= 8_000_000_000:
            raise ValueError("Checkpoint exceeds the agreed size policy")
        if native.max_position_embeddings < 8192 or not native.__class__.__module__.startswith(
            "transformers.models."
        ):
            raise ValueError("Native architecture with the original context budget required")
        if any(
            raw.get(k)
            for k in (
                "vision_config",
                "audio_config",
                "quantization_config",
                "num_local_experts",
                "num_experts",
            )
        ):
            raise ValueError("Use unquantized dense text checkpoints")
        target = destination / "tokenizers" / key / revision
        target.mkdir(parents=True)
        for path in sorted(cache.rglob("*")):
            if not path.is_file() or ".cache" in path.relative_to(cache).parts:
                continue
            if path.suffix in (".safetensors", ".bin", ".py"):
                raise ValueError("CPU preparation must not include weights or repository code")
            copied = target / path.relative_to(cache)
            copied.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, copied)
        tokenizer = AutoTokenizer.from_pretrained(
            target, trust_remote_code=False, local_files_only=True
        )
        model["files"] = {
            p.relative_to(target).as_posix(): sha256(p)
            for p in sorted(target.rglob("*"))
            if p.is_file()
        }
        model["chat_template_sha256"] = hashlib.sha256(
            tokenizer.get_chat_template().encode()
        ).hexdigest()
        model["admission"] = "CPU metadata ready; GPU infrastructure smoke required"
        models.append(model)
        tokenizers[key] = tokenizer
    return models, tokenizers


def inherited_shared(config, track, saved, project, definition):
    bindings = config.get("shared_sources", {}).get(track)
    if not bindings:
        return saved
    restored = {}
    approved = {u["sha256"] for u in definition["source"]["evidence"]["units"]}
    for key, binding in bindings.items():
        path = project / binding["path"]
        if binding["sha256"] not in approved or sha256(path) != binding["sha256"]:
            raise ValueError("Shared source is not an original frozen publisher file")
        restored[key] = read_json(path)[binding["field"]]
    if restored != saved:
        raise ValueError("Shared source changes values instead of preserving publisher key order")
    return restored


def freeze(project, config_path, output, online):
    # This function executes with the parent's exact archived runtime modules.
    from src.evaluation.diversity import FILES, ROOT_NAME, Experiment, render

    config = report_configuration(read_json(config_path))
    registry = Experiments(project / "config/experiments.json", project)
    parent, manifest = registry.workspace(registry.get(config["reuse_experiment"]))
    Experiment(parent).verify()
    root = output / ROOT_NAME
    if root.exists():
        raise ValueError("Frozen outputs cannot be overwritten")
    root.mkdir(parents=True)
    models, tokenizers = load_models(config, project, root, online)
    if {(m["model_id"], m["revision"]) for m in models} & {
        (m["model_id"], m["revision"]) for m in manifest["models"]
    }:
        raise ValueError("Expansion must add checkpoints, not resubmit parent models")
    tracks = {}
    for track, definition in manifest["tracks"].items():
        print(
            f"Freezing {track}: all {definition['eligible_inputs']} inputs x {len(models)} models",
            flush=True,
        )
        old = parent / "tracks" / track
        directory = root / "tracks" / track
        directory.mkdir(parents=True)
        shutil.copy2(old / "items.jsonl", directory / "items.jsonl")
        shared = inherited_shared(
            config, track, read_json(old / "shared.json"), project, definition
        )
        # Preserve publisher order in persisted bytes, then render those exact bytes.
        (directory / "shared.json").write_text(json.dumps(shared, ensure_ascii=False) + "\n")
        shared = read_json(directory / "shared.json")
        items = read_rows(directory / "items.jsonl")
        if len(items) != definition["eligible_inputs"]:
            raise ValueError("Inherited input inventory changed")
        gold = (
            Path(registry.path_for(registry.get(config["reuse_experiment"])["prepared"]))
            / "answers"
            / track
            / "gold.jsonl"
        )
        if sha256(gold) != definition["gold_sha256"]:
            raise ValueError("Inherited answers changed")
        target = output / "answers" / track / "gold.jsonl"
        target.parent.mkdir(parents=True)
        shutil.copy2(gold, target)
        for model in models:
            rendered = []
            for item in items:
                value = render(tokenizers[model["key"]], model, item, shared)
                if value["input_tokens"] > 7680 or value["total_tokens"] > 8192:
                    raise ValueError(
                        f"{model['key']} cannot fit frozen input {track}/{item['id']}; no rows were silently excluded"
                    )
                rendered.append({k: v for k, v in value.items() if k != "rendered_prompt"})
            write(directory / f"prompts-{model['key']}.json", rendered)
            print(f"  {model['key']}: {len(rendered)} inputs frozen", flush=True)
        write(
            directory / "coverage.json",
            {
                "full_scan": True,
                "sampled": False,
                "inherited_freeze_id": definition["freeze_id"],
                "eligible_inputs": len(items),
                "additional_exclusions": 0,
            },
        )
        tracks[track] = {**deepcopy(definition), "model_keys": [m["key"] for m in models]}
    for name in FILES:
        source = parent / name
        if sha256(source) != manifest["files"][name]:
            raise ValueError("Archived worker changed")
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    write(root / "configuration.json", config)
    document = {
        **{k: deepcopy(manifest[k]) for k in ("schema", "chunk_size", "protocol")},
        "configuration_sha256": digest(config),
        "models": models,
        "baseline_keys": [],
        "tracks": tracks,
        "parent_suite_sha256": manifest["suite_sha256"],
    }
    document["files"] = {
        p.relative_to(root).as_posix(): sha256(p) for p in sorted(root.rglob("*")) if p.is_file()
    }
    document["suite_sha256"] = digest(document)
    write(root / "suite.json", document)
    (root / "SUITE_ID").write_text(document["suite_sha256"] + "\n")
    Experiment(root).verify()
    archive = output / "expansion-upload.tar.gz"
    with tarfile.open(archive, "w:gz") as stream:
        stream.add(root, arcname=ROOT_NAME)
    archive.with_name(archive.name + ".sha256").write_text(f"{sha256(archive)}  {archive.name}\n")
    receipt = {
        "status": "prepared",
        "archive": str(archive),
        "models": len(models),
        "model_weights_loaded": False,
        "jobs_submitted": 0,
        "tracks": {
            k: {
                "inputs_per_model": v["eligible_inputs"],
                "models": len(models),
                "array_tasks": v["chunks"] * len(models),
            }
            for k, v in tracks.items()
        },
    }
    write(output / "prepared.json", receipt)
    return receipt


def package(prepared, output, coverage_path):
    registry = Experiments()
    identifier = prepared.name
    row = registry.get(identifier)
    if registry.path_for(row["prepared"]).resolve() != prepared.resolve():
        raise ValueError("Package the registered frozen workspace")
    root, manifest = registry.workspace(row)
    coverage = read_json(coverage_path)
    output.mkdir(parents=True, exist_ok=True)
    bundle = output / "agent-evaluation-followup"
    if bundle.exists():
        raise ValueError("Choose a fresh package output")
    bundle.mkdir()
    identifier = prepared.name
    target = bundle / identifier
    shutil.copytree(
        root,
        target / root.name,
        ignore=shutil.ignore_patterns("plans", "logs", "runtime_gate.json"),
    )
    from src.evaluation.diversity import Experiment

    Experiment(target / root.name).verify()
    controls = target / "controls"
    controls.mkdir()
    for name in ("submit_expansion.sh", "expansion_plan.py"):
        shutil.copy2(PROJECT_ROOT / "scripts/hpc" / name, controls / name)
    shutil.copy2(PROJECT_ROOT / "scripts/hpc/resume_remaining.sh", bundle / "resume_remaining.sh")
    recovery = bundle / "recovery"
    recovery.mkdir()
    shutil.copy2(
        PROJECT_ROOT / "scripts/hpc/recover_full_suite_paths.sh", recovery / "path_recovery.sh"
    )
    taskbench = recovery / "taskbench"
    shutil.copytree(
        PROJECT_ROOT / "data/processed/hpc_resume/agent-evaluation-resume/taskbench", taskbench
    )
    # Refresh executable helpers, keeping the pinned publisher resource files.
    for name in ("recover_taskbench.sh", "taskbench_recovery.py"):
        shutil.copy2(PROJECT_ROOT / "scripts/hpc" / name, taskbench / name)
    targets = ["engine\ttrack\tsuite_id\n"]
    remaining = []
    for row in coverage["coverage"]:
        if not row["remaining_tasks"] and not row["exhausted_tasks"]:
            continue
        parent, parent_manifest = registry.workspace(registry.get(row["experiment"]))
        engine = "diversity" if "tracks" in parent_manifest else "full"
        track = row["dataset_or_task"]
        if (taskbench / "data_huggingface/tool_desc.json").exists() and track == "taskbench":
            engine = "recovery"
        targets.append(f"{engine}\t{track}\t{parent_manifest['suite_sha256']}\n")
        remaining.append(row)
    (bundle / "remaining.tsv").write_text("".join(targets))
    write(
        bundle / "remaining.json",
        {"remaining_tasks": sum(r["remaining_tasks"] for r in remaining), "coverage": remaining},
    )
    helper = f"$here/{identifier}/controls/submit_expansion.sh"
    prefix = (
        '#!/bin/bash\nset -Eeuo pipefail\nhere="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"\n'
    )
    (bundle / "new_models.sh").write_text(prefix + f'exec bash "{helper}" "$@"\n')
    for model in manifest["models"]:
        key = model["key"]
        (bundle / f"submit_{key}.sh").write_text(
            prefix + f'exec bash "{helper}" submit {key} "$@"\n'
        )
    (bundle / "export_results.sh").write_text(
        prefix
        + """
full="${AGENT_FULL_SUITE_ROOT:-$HOME/agent-full-evaluation-upload/agent-full-dataset-evaluation}"
diversity="${AGENT_DIVERSITY_ROOT:-$HOME/agent-diversity-upload/agent-diversity-evaluation}"
bash "$full/scripts/hpc/export_full_suite.sh"
bash "$diversity/scripts/hpc/diversity.sh" export
bash "$here/new_models.sh" export
"""
    )
    write(
        bundle / "new_models.json",
        {
            "models": manifest["models"],
            "tracks": {
                k: {"inputs_per_model": v["eligible_inputs"], "chunks_per_model": v["chunks"]}
                for k, v in manifest["tracks"].items()
            },
        },
    )
    if any(
        p.name == "gold.jsonl" or p.suffix in {".safetensors", ".bin"} or p.name.startswith(".env")
        for p in bundle.rglob("*")
        if p.is_file()
    ):
        raise ValueError("Upload contains private answers, weights or environment files")
    for script in bundle.rglob("*.sh"):
        subprocess.run(["bash", "-n", str(script)], check=True)
    archive = output / "evaluation-followup-upload.tar.gz"
    with tarfile.open(archive, "w:gz") as stream:
        stream.add(bundle, arcname=bundle.name)
    archive.with_name(archive.name + ".sha256").write_text(f"{sha256(archive)}  {archive.name}\n")
    receipt = {
        "archive": str(archive),
        "archive_bytes": archive.stat().st_size,
        "models": len(manifest["models"]),
        "tracks": len(manifest["tracks"]),
        "inputs_per_model": sum(d["eligible_inputs"] for d in manifest["tracks"].values()),
        "chunks_per_model": sum(d["chunks"] for d in manifest["tracks"].values()),
        "remaining_previous_tasks": sum(r["remaining_tasks"] for r in remaining),
        "jobs_submitted": 0,
    }
    write(output / "upload.json", receipt)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "freeze", "package"))
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--prepared", type=Path, required=True)
    parser.add_argument("--project", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--online", action="store_true")
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "data/processed/hpc_followup")
    parser.add_argument("--coverage", type=Path)
    args = parser.parse_args()
    if args.action == "package":
        current = read_json(PROJECT_ROOT / "data/processed/hpc_collection/current_run.json")
        coverage = args.coverage or Path(current["run_directory"]) / "coverage.json"
        print(json.dumps(package(args.prepared, args.output, coverage), indent=2))
        return
    if args.action == "freeze":
        print(json.dumps(freeze(args.project, args.config, args.prepared, args.online), indent=2))
        return
    config = read_json(args.config)
    registry = Experiments()
    root, manifest = registry.workspace(registry.get(config["reuse_experiment"]))
    # The entire inherited scoring/runtime file is copied verbatim. Preparation
    # code changes cannot alter the scientific comparison's scorer identity.
    track = next(
        k
        for k, v in manifest["tracks"].items()
        if "src/evaluation/diversity.py" in v["sample"]["scorer_bindings"]
    )
    with registry.collector_workspace(root, manifest, track) as workspace:
        command = [
            sys.executable,
            "-m",
            "src.evaluation.expansion",
            "freeze",
            "--config",
            str(args.config.resolve()),
            "--prepared",
            str(args.prepared.resolve()),
            "--project",
            str(PROJECT_ROOT),
        ]
        if args.online:
            command.append("--online")
        subprocess.run(
            command, cwd=workspace, env={**os.environ, "PYTHONPATH": str(workspace)}, check=True
        )


if __name__ == "__main__":
    main()
