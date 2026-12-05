"""Prepare configurable shared, pinned samples with a generic submission script; no weights."""

import argparse
import gzip
import hashlib
import importlib.metadata
import json
import shutil
import tarfile
from collections import Counter
from copy import deepcopy
from pathlib import Path

from src.config import PROJECT_ROOT
from src.evaluation.adapter import messages_for
from src.evaluation.execution_bundle import digest, read_json, sha256
from src.evaluation.frozen_bundle import json_lines, json_text
from src.evaluation.registry import DatasetRegistry, DatasetSources, ModelCohort
from src.evaluation.suite_bundle import SCHEMA, return_capacity, verify_suite
from src.evaluation.template_rendering import render_chat

CONFIG = PROJECT_ROOT / "config/evaluation_suite.json"
OUTPUT = PROJECT_ROOT / "data/processed/evaluation/five-dataset-suite"
FILES = (
    "src/config.py",
    "src/evaluation/__init__.py",
    "src/evaluation/execution_bundle.py",
    "src/evaluation/checkpoints.py",
    "src/evaluation/scored_runner.py",
    "src/evaluation/gpu_backend.py",
    "src/evaluation/adapter.py",
    "src/evaluation/template_rendering.py",
    "src/evaluation/suite_bundle.py",
    "src/evaluation/suite_runner.py",
    "scripts/hpc/setup_suite.sh",
    "scripts/hpc/suite.slurm",
    "scripts/hpc/submit_suite.sh",
    "scripts/hpc/export_suite.sh",
)


def models_for(config):
    return ModelCohort(config).load()


def source_candidates(spec, parent, config, *, registry=None):
    return DatasetSources(registry=registry).candidates(spec, parent, config)


def select(rows, models, tokenizers, config, excluded):
    unique = {}
    for r in sorted(rows, key=lambda r: r["id"]):
        if r["input_fingerprint"] in unique:
            excluded["duplicate_input"] += 1
        else:
            unique[r["input_fingerprint"]] = r
    ordered = sorted(
        unique.values(), key=lambda r: (digest([config["sample_seed"], r["id"]]), r["id"])
    )
    selected, prompts = [], {m["key"]: [] for m in models}
    for item in ordered:
        rendered = {}
        for model in models:
            tokenizer = tokenizers[model["key"]]
            text = (
                render_chat(tokenizer, messages_for(item), model)
                if model.get("render_clock")
                else tokenizer.apply_chat_template(
                    messages_for(item),
                    tokenize=False,
                    add_generation_prompt=True,
                    **model["template_kwargs"],
                )
            )
            ids = tokenizer(text, add_special_tokens=False)["input_ids"]
            if not 0 < len(ids) <= config["max_rendered_input_tokens"]:
                break
            rendered[model["key"]] = {
                "id": item["id"],
                "rendered_prompt": text,
                "rendered_prompt_sha256": hashlib.sha256(text.encode()).hexdigest(),
                "prompt_identity": digest(text),
                "input_tokens": len(ids),
            }
        if len(rendered) != len(models):
            excluded["shared_context_budget"] += 1
            continue
        selected.append(item)
        for key in prompts:
            prompts[key].append(rendered[key])
        if len(selected) == config["examples_per_dataset"]:
            break
    if len(selected) != config["examples_per_dataset"]:
        raise ValueError(
            f"Insufficient common-context pool: {len(selected)} / {config['examples_per_dataset']}; no GPU jobs prepared"
        )
    return selected, prompts


class SuiteWorkspace:
    """Own one immutable output tree and its reproducible transfer archive."""

    def __init__(self, output, root_name):
        self.output = Path(output)
        self.root = self.output / root_name
        if self.root.exists():
            raise ValueError("Prepared suite already exists; choose a new output directory")
        self.root.mkdir(parents=True)

    def tokenizers(self, models):
        from transformers import AutoTokenizer

        tokenizers = {}
        for model in models:
            base = Path("tokenizers") / model["key"] / model["revision"]
            for name, expected in model["files"].items():
                path = (
                    PROJECT_ROOT
                    / "data/raw/evaluation_tokenizers"
                    / model["key"]
                    / model["revision"]
                    / name
                )
                if sha256(path) != expected:
                    raise ValueError("Pinned tokenizer/configuration changed")
                destination = self.root / base / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, destination)
            tokenizers[model["key"]] = AutoTokenizer.from_pretrained(
                self.root / base, local_files_only=True, trust_remote_code=False
            )
            template = tokenizers[model["key"]].get_chat_template()
            if hashlib.sha256(template.encode()).hexdigest() != model["chat_template_sha256"]:
                raise ValueError("Chat template differs from the reviewed model manifest")
        return tokenizers

    def archive(self, filename):
        archive = self.output / filename
        with (
            archive.open("wb") as raw,
            gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as zipped,
            tarfile.open(fileobj=zipped, mode="w") as stream,
        ):
            for path in sorted(self.root.rglob("*")):
                if path.is_file():
                    info = stream.gettarinfo(
                        path, self.root.name + "/" + path.relative_to(self.root).as_posix()
                    )
                    info.uid = info.gid = info.mtime = 0
                    info.uname = info.gname = ""
                    info.mode = 0o644
                    with path.open("rb") as f:
                        stream.addfile(info, f)
        archive.with_name(archive.name + ".sha256").write_text(
            f"{sha256(archive)}  {archive.name}\n"
        )
        return archive


def prepare(output=OUTPUT, config_path=CONFIG, *, registry=None):
    config = read_json(config_path)
    registry = registry or DatasetRegistry()
    keys = registry.validate(config)
    if type(config.get("examples_per_dataset")) is not int or config["examples_per_dataset"] <= 0:
        raise ValueError("examples_per_dataset must be a positive integer")
    parent, models = models_for(config)
    capacity = return_capacity(len(models))
    if config["examples_per_dataset"] > capacity:
        raise ValueError(
            f"Pilot exceeds bounded return capacity; set examples_per_dataset <= {capacity} or split the cohort"
        )
    config["max_rendered_input_tokens"] = parent["protocol"]["generation"][
        "max_rendered_input_tokens"
    ]
    for name in ("transformers", "huggingface-hub", "tokenizers"):
        if (
            importlib.metadata.version(name)
            != parent["protocol"]["hpc_target"]["observed_preflight_versions"][name]
        ):
            raise ValueError("Use .venv-evaluation for pinned tokenizer preparation")
    output = Path(output)
    workspace = SuiteWorkspace(output, "agent-five-dataset-evaluation")
    root = workspace.root
    tokenizers = workspace.tokenizers(models)
    summaries = []
    for spec in config["datasets"]:
        print(f"Preparing {spec['key']}: source adapters and shared context checks", flush=True)
        rows, excluded, provenance = source_candidates(spec, parent, config, registry=registry)
        selected, prompts = select(rows, models, tokenizers, config, excluded)
        directory = root / "datasets" / spec["key"]
        directory.mkdir(parents=True)
        items = [{k: v for k, v in r.items() if k != "gold"} for r in selected]
        gold = [{"id": r["id"], "category": r["category"], "gold": r["gold"]} for r in selected]
        (directory / "items.jsonl").write_text(json_lines(items))
        local = output / "answers" / spec["key"]
        local.mkdir(parents=True, exist_ok=True)
        answer_text = json_lines(gold)
        if (local / "gold.jsonl").exists() and (local / "gold.jsonl").read_text() != answer_text:
            raise ValueError("Refusing to replace a different local answer key")
        (local / "gold.jsonl").write_text(answer_text)
        for key, records in prompts.items():
            (directory / f"prompts-{key}.jsonl").write_text(json_lines(records))
        dataset_models = deepcopy(models)
        for model in dataset_models:
            records = prompts[model["key"]]
            tokenizer = tokenizers[model["key"]]
            model["tokenization_sha256"] = digest(
                [
                    {
                        "id": p["id"],
                        "token_ids_sha256": digest(
                            tokenizer(p["rendered_prompt"], add_special_tokens=False)["input_ids"]
                        ),
                    }
                    for p in records
                ]
            )
        counts = dict(Counter(r["category"] for r in items))
        payload = {
            "schema": SCHEMA,
            "source": {**spec, "evidence": provenance},
            "sample_seed": config["sample_seed"],
            "selection": f"normalized-input deduplication, ascending sha256([seed,native id]), common context, first {config['examples_per_dataset']}; no model outputs inspected",
            "sample_design": "configured-evaluation-suite-v3",
            "categories": list(counts),
            "category_counts": counts,
            "selected_ids": [r["id"] for r in items],
            "gold_sha256": sha256(local / "gold.jsonl"),
            "models": dataset_models,
            "protocol": {
                "generation": parent["protocol"]["generation"],
                "hpc_target": parent["protocol"]["hpc_target"],
                "expected_container_sha256": config["expected_container_sha256"],
                "scorer_id": registry.resolve(spec).scorer_id,
            },
            "candidate_rows": len(rows),
            "exclusions": dict(excluded),
            "interpretation": config["interpretation"],
            "terms_review": config["terms_review"],
            "scoring_bindings": {
                name: sha256(PROJECT_ROOT / name)
                for name in [
                    "src/evaluation/suite_datasets.py",
                    "src/evaluation/service.py",
                    "src/evaluation/adapter.py",
                    "src/evaluation/bfcl_scorer.py",
                ]
            },
        }
        manifest = {**payload, "freeze_id": digest(payload)}
        (directory / "manifest.json").write_text(json_text(manifest))
        summaries.append(
            {
                "dataset": spec["key"],
                "examples_per_model": len(items),
                "generations": len(items) * len(models),
                "category_counts": counts,
                "max_input_tokens": {
                    k: max(p["input_tokens"] for p in records) for k, records in prompts.items()
                },
                "purpose": spec["purpose"],
            }
        )
        print(
            f"Frozen {spec['key']}: {len(items)} shared items / {len(items) * len(models)} generations",
            flush=True,
        )
    for name in FILES:
        destination = root / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(PROJECT_ROOT / name, destination)
    (root / "DATASET_KEYS").write_text("".join(k + "\n" for k in keys))
    (root / "MODEL_KEYS").write_text("".join(m["key"] + "\n" for m in models))
    suite = {
        "schema": SCHEMA,
        "dataset_keys": list(keys),
        "model_keys": [m["key"] for m in models],
        "configuration_sha256": sha256(config_path),
        "files": {
            p.relative_to(root).as_posix(): sha256(p)
            for p in sorted(root.rglob("*"))
            if p.is_file()
        },
    }
    suite["suite_sha256"] = digest(suite)
    (root / "suite.json").write_text(json_text(suite))
    (root / "SUITE_ID").write_text(suite["suite_sha256"] + "\n")
    verify_suite(root)
    for key in keys:
        verify_suite(root, key)
    archive = workspace.archive("five-dataset-upload.tar.gz")
    result = {
        "status": "prepared",
        "suite_sha256": suite["suite_sha256"],
        "archive": str(archive),
        "archive_sha256": sha256(archive),
        "model_count": len(models),
        "dataset_count": len(keys),
        "planned_generations": sum(s["generations"] for s in summaries),
        "datasets": summaries,
        "gpu_jobs_submitted": 0,
    }
    (output / "prepared.json").write_text(json_text(result))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--config", type=Path, default=CONFIG)
    args = parser.parse_args()
    print(json.dumps(prepare(args.output, args.config), indent=2))


if __name__ == "__main__":
    main()
