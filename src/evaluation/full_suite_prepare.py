"""Census all eligible records; reuse the submitted pilot and freeze remaining 100-item chunks."""

import argparse
import hashlib
import importlib.metadata
import json
import shutil
from collections import Counter
from copy import deepcopy
from pathlib import Path

from src.config import PROJECT_ROOT
from src.evaluation.adapter import messages_for
from src.evaluation.execution_bundle import digest, read_json, read_rows, sha256
from src.evaluation.frozen_bundle import json_lines, json_text
from src.evaluation.full_suite_bundle import SCHEMA, verify_suite
from src.evaluation.registry import DatasetRegistry
from src.evaluation.suite_bundle import return_capacity
from src.evaluation.suite_bundle import verify_suite as verify_pilot
from src.evaluation.suite_prepare import FILES, SuiteWorkspace, models_for, source_candidates
from src.evaluation.template_rendering import render_chat

CONFIG = PROJECT_ROOT / "config/evaluation_full_suite.json"
OUTPUT = PROJECT_ROOT / "data/processed/evaluation/full-dataset-suite"
ROOT_NAME = "agent-full-dataset-evaluation"
BINDINGS = (
    "src/evaluation/suite_datasets.py",
    "src/evaluation/full_suite_collect.py",
    "src/evaluation/service.py",
    "src/evaluation/adapter.py",
    "src/evaluation/bfcl_scorer.py",
)
UPLOAD_FILES = tuple(p for p in FILES if p.startswith("src/")) + (
    "src/evaluation/full_suite_bundle.py",
    "src/evaluation/full_suite_runner.py",
    "src/evaluation/full_suite_control.py",
    "scripts/hpc/setup_full_suite.sh",
    "scripts/hpc/full_suite.slurm",
    "scripts/hpc/submit_full_suite.sh",
    "scripts/hpc/export_full_suite.sh",
    "scripts/hpc/full_suite_env.sh",
)


def ordered_unique(rows, seed, excluded):
    unique = {}
    ids = set()
    for row in sorted(rows, key=lambda r: r["id"]):
        if row["id"] in ids:
            raise ValueError("Repeated native example ID")
        ids.add(row["id"])
        if row["input_fingerprint"] in unique:
            excluded["duplicate_input"] += 1
        else:
            unique[row["input_fingerprint"]] = row
    return sorted(unique.values(), key=lambda r: (digest([seed, r["id"]]), r["id"]))


def render(item, models, tokenizers, cap):
    records = {}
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
        if not 0 < len(ids) <= cap:
            return None, model["key"]
        records[model["key"]] = {
            "id": item["id"],
            "rendered_prompt": text,
            "rendered_prompt_sha256": hashlib.sha256(text.encode()).hexdigest(),
            "prompt_identity": digest(text),
            "input_tokens": len(ids),
            "_token_ids_sha256": digest(ids),
        }
    return records, None


def freeze_chunk(
    output, root, spec, index, selected, prompts, models, protocol, config, provenance
):
    key = f"{spec['key']}/chunk-{index:05d}"
    directory = root / "datasets" / key
    directory.mkdir(parents=True, exist_ok=False)
    items = [{k: v for k, v in r.items() if k != "gold"} for r in selected]
    gold = [{"id": r["id"], "category": r["category"], "gold": r["gold"]} for r in selected]
    local = output / "answers" / key
    local.mkdir(parents=True, exist_ok=True)
    (local / "gold.jsonl").write_text(json_lines(gold))
    (directory / "items.jsonl").write_text(json_lines(items))
    chunk_models = deepcopy(models)
    for model in chunk_models:
        records = prompts[model["key"]]
        model["tokenization_sha256"] = digest(
            [{"id": p["id"], "token_ids_sha256": p["_token_ids_sha256"]} for p in records]
        )
        (directory / f"prompts-{model['key']}.jsonl").write_text(
            json_lines([{k: v for k, v in p.items() if not k.startswith("_")} for p in records])
        )
    counts = dict(Counter(r["category"] for r in items))
    payload = {
        "schema": SCHEMA,
        "source": {**spec, "evidence": provenance},
        "selection": "all eligible remaining unique records; deterministic disjoint chunks; no output-based selection",
        "sample_seed": config["sample_seed"],
        "categories": list(counts),
        "category_counts": counts,
        "selected_ids": [r["id"] for r in items],
        "gold_sha256": sha256(local / "gold.jsonl"),
        "models": chunk_models,
        "protocol": protocol,
        "interpretation": config["interpretation"],
        "terms_review": config["terms_review"],
        "scoring_bindings": {name: sha256(PROJECT_ROOT / name) for name in BINDINGS},
    }
    (directory / "manifest.json").write_text(json_text({**payload, "freeze_id": digest(payload)}))
    return key


def prepare(output=OUTPUT, config_path=CONFIG, *, registry=None):
    config = read_json(config_path)
    registry = registry or DatasetRegistry()
    keys = registry.validate(config)
    parent, models = models_for(config)
    for name in ("transformers", "huggingface-hub", "tokenizers"):
        if (
            importlib.metadata.version(name)
            != parent["protocol"]["hpc_target"]["observed_preflight_versions"][name]
        ):
            raise ValueError("Use the pinned .venv-evaluation interpreter")
    if not 1 <= config["chunk_size"] <= 100:
        raise ValueError("Chunk size must be <=100 for bounded return archives")
    config["chunk_size"] = min(config["chunk_size"], return_capacity(len(models)))
    pilot_root = PROJECT_ROOT / config["pilot_prepared"] / "agent-five-dataset-evaluation"
    pilot_suite = verify_pilot(pilot_root)
    output = Path(output)
    workspace = SuiteWorkspace(output, ROOT_NAME)
    root = workspace.root
    tokenizers = workspace.tokenizers(models)
    summaries, chunk_keys, coverage_files = [], [], {}
    for spec in config["datasets"]:
        key = spec["key"]
        print(f"Census {key}: all source records; retaining submitted pilot", flush=True)
        _, _, pilot, pilot_dir = verify_pilot(pilot_root, key)
        protocol = {
            "generation": parent["protocol"]["generation"],
            "hpc_target": parent["protocol"]["hpc_target"],
            "expected_container_sha256": config["expected_container_sha256"],
            "scorer_id": registry.resolve(spec).scorer_id,
        }
        if (
            pilot["protocol"] != protocol
            or [{k: v for k, v in m.items() if k != "tokenization_sha256"} for m in pilot["models"]]
            != models
        ):
            raise ValueError("Pilot model/protocol differs; cannot reuse")
        prior = {i["id"]: i for i in read_rows(pilot_dir / "items.jsonl")}
        rows, excluded, provenance = source_candidates(spec, parent, config, registry=registry)
        current_source = {**spec, "evidence": provenance}
        if pilot["source"] != {k: current_source.get(k) for k in pilot["source"]}:
            raise ValueError("Pilot source identity differs")
        source_count = len(rows) + sum(excluded.values())
        ordered = ordered_unique(rows, config["sample_seed"], excluded)
        eligible, selected, prompts, chunks = [], [], {m["key"]: [] for m in models}, []
        cap_models, audit = Counter(), []
        max_tokens = {m["key"]: 0 for m in models}
        seen_pilot = set()
        for position, item in enumerate(ordered, 1):
            if item["id"] in prior:
                if {k: v for k, v in item.items() if k != "gold"} != prior[item["id"]]:
                    raise ValueError("Pilot input changed")
                seen_pilot.add(item["id"])
                eligible.append(
                    {"id": item["id"], "category": item["category"], "origin": "submitted_pilot"}
                )
            else:
                rendered, limiting_model = render(
                    item, models, tokenizers, protocol["generation"]["max_rendered_input_tokens"]
                )
                if rendered is None:
                    excluded["shared_context_budget"] += 1
                    cap_models[limiting_model] += 1
                    audit.append(
                        {
                            "id": item["id"],
                            "reason": "shared_context_budget",
                            "first_limiting_model": limiting_model,
                        }
                    )
                    continue
                eligible.append(
                    {"id": item["id"], "category": item["category"], "origin": "new_chunk"}
                )
                selected.append(item)
                for m, record in rendered.items():
                    prompts[m].append(record)
                    max_tokens[m] = max(max_tokens[m], record["input_tokens"])
                if len(selected) == config["chunk_size"]:
                    chunks.append(
                        freeze_chunk(
                            output,
                            root,
                            spec,
                            len(chunks),
                            selected,
                            prompts,
                            models,
                            protocol,
                            config,
                            provenance,
                        )
                    )
                    selected, prompts = [], {m["key"]: [] for m in models}
            if position % 2000 == 0:
                print(
                    f"{key}: checked {position}/{len(ordered)} unique candidates; {len(eligible)} eligible; {len(chunks)} new chunks",
                    flush=True,
                )
        if selected:
            chunks.append(
                freeze_chunk(
                    output,
                    root,
                    spec,
                    len(chunks),
                    selected,
                    prompts,
                    models,
                    protocol,
                    config,
                    provenance,
                )
            )
        if seen_pilot != set(prior) or len(eligible) + sum(excluded.values()) != source_count:
            raise ValueError("Census accounting or pilot membership mismatch")
        directory = root / "datasets" / key
        directory.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema": SCHEMA,
            "source": {**spec, "evidence": provenance},
            "scope": spec["split"],
            "source_records": source_count,
            "eligible_records": len(eligible),
            "exclusions": dict(excluded),
            "context_first_limiting_model": dict(cap_models),
            "category_counts": dict(Counter(r["category"] for r in eligible)),
            "items": eligible,
            "chunks": chunks,
            "models": models,
            "protocol": protocol,
            "pilot_suite_sha256": pilot_suite["suite_sha256"],
            "pilot_freeze_id": pilot["freeze_id"],
            "pilot_selected_ids_sha256": digest(pilot["selected_ids"]),
            "scoring_bindings": {name: sha256(PROJECT_ROOT / name) for name in BINDINGS},
            "interpretation": config["interpretation"],
        }
        coverage = {**payload, "freeze_id": digest(payload)}
        coverage_path = directory / "coverage.json"
        coverage_path.write_text(json_text(coverage))
        (directory / "context_exclusions.jsonl").write_text(json_lines(audit))
        coverage_files[key] = sha256(coverage_path)
        chunk_keys.extend(chunks)
        remaining = len(eligible) - len(prior)
        summaries.append(
            {
                "dataset": key,
                "source_records": source_count,
                "eligible_records_per_model": len(eligible),
                "pilot_examples_per_model": len(prior),
                "remaining_examples_per_model": remaining,
                "new_chunks": len(chunks),
                "new_array_tasks": len(chunks) * len(models),
                "new_generations": remaining * len(models),
                "exclusions": dict(excluded),
                "category_counts": coverage["category_counts"],
                "max_new_input_tokens": max_tokens,
            }
        )
        print(
            f"Frozen {key}: {len(eligible)} eligible = {len(prior)} pilot + {remaining} remaining; {len(chunks) * len(models)} new tasks",
            flush=True,
        )
    for name in UPLOAD_FILES:
        destination = root / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(PROJECT_ROOT / name, destination)
    (root / "DATASET_KEYS").write_text("".join(k + "\n" for k in keys))
    (root / "MODEL_KEYS").write_text("".join(m["key"] + "\n" for m in models))
    suite = {
        "schema": SCHEMA,
        "dataset_keys": list(keys),
        "model_keys": [m["key"] for m in models],
        "chunk_size": config["chunk_size"],
        "chunk_keys": chunk_keys,
        "coverage_files": coverage_files,
        "configuration_sha256": sha256(config_path),
        "pilot_suite_sha256": pilot_suite["suite_sha256"],
        "files": {
            p.relative_to(root).as_posix(): sha256(p)
            for p in sorted(root.rglob("*"))
            if p.is_file()
        },
    }
    suite["suite_sha256"] = digest(suite)
    (root / "suite.json").write_text(json_text(suite))
    (root / "SUITE_ID").write_text(suite["suite_sha256"] + "\n")
    verify_suite(root, all_files=True)
    archive = workspace.archive("full-dataset-upload.tar.gz")
    result = {
        "status": "prepared",
        "suite_sha256": suite["suite_sha256"],
        "archive": str(archive),
        "archive_sha256": sha256(archive),
        "archive_bytes": archive.stat().st_size,
        "pilot_prepared": config["pilot_prepared"],
        "model_count": len(models),
        "datasets": summaries,
        "new_generations": sum(s["new_generations"] for s in summaries),
        "new_array_tasks": len(chunk_keys) * len(models),
        "gpu_jobs_submitted": 0,
        "warning": "All eligible records in the declared single-action scope, not full official benchmark protocols. BFCL previous 200 remain a separate existing comparison.",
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
