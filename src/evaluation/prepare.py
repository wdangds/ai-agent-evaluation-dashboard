"""CPU-only BFCL preparation: reviewed pins -> shared context checks -> immutable sample.

No checkpoint weights, generation, database writes or Slurm submission occur here.
Raw questions, gold and rendered prompts stay in ignored local artifact folders.
"""

import argparse
import importlib.metadata
import json
import platform
import re
from collections import Counter
from pathlib import Path

from src.config import PROJECT_ROOT
from src.datasets.artifacts import ArtifactCache
from src.datasets.profiling import iter_rows
from src.datasets.sources import DatasetBundle
from src.evaluation.adapter import ADAPTER_ID
from src.evaluation.bfcl_scorer import SCORER_ID, upstream_provenance
from src.evaluation.frozen_bundle import json_lines, json_text, verify_frozen, write_frozen
from src.evaluation.preflight import file_hash
from src.evaluation.sampling import candidate, select_shared
from src.evaluation.validate_scorer import validate_scorer

PROTOCOL = PROJECT_ROOT / "config/pilot_evaluation.json"
TOKENIZER_PATTERNS = [
    "tokenizer*",
    "special_tokens_map.json",
    "chat_template.jinja",
    "chat_templates/*.jinja",
    "config.json",
    "README.md",
    "LICENSE*",
]


def read_protocol(path):
    protocol = json.loads(Path(path).read_text())
    if protocol["adapter_id"] != ADAPTER_ID or protocol["scorer_id"] != SCORER_ID:
        raise ValueError("Unsupported adapter/scorer binding")
    if protocol["categories"] != ["simple_python", "multiple", "parallel", "irrelevance"]:
        raise ValueError("This version requires the four declared Python categories")
    if protocol["examples_per_category"] != 50 or protocol["sample_seed"] != 42:
        raise ValueError(
            "Change the versioned protocol and implementation before changing sample design"
        )
    generation = protocol["generation"]
    fixed_settings = {
        "interface": "prompted",
        "do_sample": False,
        "seed": 42,
        "few_shot_examples": 0,
        "batch_size": 1,
        "concurrency": 1,
        "context_tokens": 8192,
        "max_rendered_input_tokens": 7680,
        "max_new_tokens": 512,
        "dtype": "bfloat16",
        "item_inference_timeout_seconds": 120,
        "max_additional_infrastructure_retries": 2,
        "retry_incorrect_outputs": False,
        "repair_malformed_outputs": False,
    }
    if generation != fixed_settings:
        raise ValueError(
            "Change the versioned implementation before changing frozen generation settings"
        )
    if protocol["terms_review"]["expected_declared_license"] != "apache-2.0":
        raise ValueError("Review source terms before changing this protocol")
    plan = json.loads((PROJECT_ROOT / protocol["deployment_plan"]).read_text())
    preflight = json.loads((PROJECT_ROOT / protocol["preflight_manifest"]).read_text())
    models = [
        m for key in plan["selected_model_keys"] for m in preflight["models"] if m["key"] == key
    ]
    if len(models) != 2 or len({m["key"] for m in models}) != 2:
        raise ValueError("This protocol requires exactly two pinned selected models")
    if any(not re.fullmatch(r"[0-9a-f]{40}", m["revision"]) for m in models):
        raise ValueError("Model revisions must be immutable")
    bundle = DatasetBundle.load(PROJECT_ROOT / protocol["dataset_bundle"]).reviewed()
    source = next(s for s in bundle["sources"] if s["source_key"] == protocol["source_key"])
    if (
        source["revision"] != protocol["upstream_evaluator_revision"]
        or source["revision"] != upstream_provenance()["revision"]
    ):
        raise ValueError("BFCL data/evaluator revisions differ")
    return protocol, models, source


def tokenizer_bundle(models, protocol, directory, api_cache, offline):
    from transformers import AutoTokenizer

    expected = {
        "transformers": "5.25.1",
        "huggingface-hub": "2.5.0",
        "tokenizers": "0.23.3",
        "jinja2": "3.1.6",
    }
    if any(importlib.metadata.version(name) != version for name, version in expected.items()):
        raise ValueError("Use the pinned isolated requirements-evaluation environment")
    tokenizers, evidence = {}, []
    for model in models:
        path = Path(directory) / model["key"] / model["revision"]
        if not offline:
            from huggingface_hub import snapshot_download

            snapshot_download(
                repo_id=model["model_id"],
                revision=model["revision"],
                local_dir=path,
                allow_patterns=TOKENIZER_PATTERNS,
                token=False,
                max_workers=2,
            )
        if not (path / "tokenizer_config.json").is_file():
            raise ValueError("Pinned tokenizer cache is missing; prepare once with --online")
        config = json.loads((path / "config.json").read_text())
        metadata_url = (
            f"https://huggingface.co/api/models/{model['model_id']}/revision/{model['revision']}"
        )
        info_path, info_meta = api_cache.get(metadata_url, max_bytes=8 * 1024 * 1024)
        info = json.loads(info_path.read_text())
        if (
            info.get("sha") != model["revision"]
            or info.get("private")
            or info.get("gated") not in (False, None)
        ):
            raise ValueError("Model public access/revision check failed")
        if (
            config.get("model_type") not in ("llama", "granite")
            or config.get("quantization_config")
            or config.get("num_local_experts")
        ):
            raise ValueError("Review dense checkpoint architecture before extending this protocol")
        inventory = {entry["rfilename"] for entry in info.get("siblings", [])}
        if not {"model.safetensors", "model.safetensors.index.json"}.intersection(inventory):
            raise ValueError("Complete safetensors checkpoint inventory is missing")
        if config.get("max_position_embeddings", 0) < protocol["generation"]["context_tokens"]:
            raise ValueError("Model context configuration is below the common budget")
        if not 500_000_000 <= model["reported_parameters"] <= 8_000_000_000:
            raise ValueError("Parameter count is outside accepted policy")
        card = (path / "README.md").read_text()
        if not re.search(r"(?m)^license:\s*apache-2.0\s*$", card):
            raise ValueError("Model card license declaration changed or needs review")
        files = {
            str(p.relative_to(path)): file_hash(p)
            for p in sorted(path.rglob("*"))
            if p.is_file() and ".cache" not in p.relative_to(path).parts
        }
        if any(name.endswith((".safetensors", ".bin", ".py")) for name in files):
            raise ValueError("Preparation cache must not contain weights or custom model code")
        tokenizer = AutoTokenizer.from_pretrained(
            path, trust_remote_code=False, local_files_only=True
        )
        if not tokenizer.chat_template:
            raise ValueError("Missing publisher chat template")
        tokenizers[model["key"]] = tokenizer
        evidence.append(
            {
                "key": model["key"],
                "model_id": model["model_id"],
                "revision": model["revision"],
                "family_group": model["family_group"],
                "parameters": model["reported_parameters"],
                "parameter_count_basis": "User-reported actual parameter count in GPU smoke evidence",
                "template_kwargs": model["template_kwargs"],
                "chat_template_sha256": __import__("hashlib")
                .sha256(tokenizer.get_chat_template().encode())
                .hexdigest(),
                "files": files,
                "metadata_url": metadata_url,
                "metadata_sha256": info_meta["sha256"],
                "access": "public_ungated",
                "license_declared": "apache-2.0",
                "max_position_embeddings": config["max_position_embeddings"],
            }
        )
    return tokenizers, evidence


def source_pool(source, protocol, cache):
    if not source["content_download_allowed"]:
        raise ValueError("Source content access is not permitted")
    license_path, license_meta = cache.get(
        source["license_evidence"]["url"], expected=source["license_evidence"]["sha256"]
    )
    if "Apache License" not in license_path.read_text():
        raise ValueError("Source license needs review")
    sources, candidates, exclusions = [], [], []
    units = {u["category"]: u for u in source["units"]}
    for category in protocol["categories"]:
        unit = units[category]
        gold, gold_meta = {}, None
        if category != "irrelevance":
            gold_path, gold_meta = cache.get(unit["gold_url"])
            for _, row, error in iter_rows(gold_path, "jsonl"):
                if (
                    error
                    or not isinstance(row, dict)
                    or row.get("id") in gold
                    or "ground_truth" not in row
                ):
                    raise ValueError("Malformed or duplicate gold record")
                gold[row["id"]] = row["ground_truth"]
        path, metadata = cache.get(unit["url"])
        seen_ids = set()
        for position, row, error in iter_rows(path, "jsonl"):
            identifier = row.get("id") if isinstance(row, dict) else None
            if identifier in seen_ids or not identifier:
                raise ValueError("Missing or duplicate source native ID")
            seen_ids.add(identifier)
            try:
                if error:
                    raise ValueError("Malformed source record")
                item = candidate(row, category, gold.get(identifier))
            except ValueError as problem:
                exclusions.append(
                    {
                        "id": identifier,
                        "category": category,
                        "position": position,
                        "reason": "structural_validation",
                        "detail": str(problem),
                    }
                )
                continue
            item["source_position"] = position
            candidates.append(item)
        if gold and set(gold) != seen_ids:
            raise ValueError("Gold coverage does not match source IDs exactly")
        sources.append(
            {
                "category": category,
                "unit_key": unit["unit_key"],
                "url": unit["url"],
                "input_sha256": metadata["sha256"],
                "gold_url": unit.get("gold_url"),
                "gold_sha256": gold_meta["sha256"] if gold_meta else None,
                "source_rows": len(seen_ids),
            }
        )
    return (
        candidates,
        exclusions,
        {
            "revision": source["revision"],
            "units": sources,
            "license_url": source["license_evidence"]["url"],
            "license_sha256": license_meta["sha256"],
        },
    )


def prepare(
    protocol_path=PROTOCOL,
    *,
    offline=True,
    cache_dir=PROJECT_ROOT / "data/raw/dataset_profiles/cache",
    tokenizer_dir=PROJECT_ROOT / "data/raw/evaluation_tokenizers",
    output_dir=PROJECT_ROOT / "data/processed/evaluation",
):
    protocol, models, source = read_protocol(protocol_path)
    validation = validate_scorer()
    if validation["status"] != "passed":
        raise ValueError("Scorer validation failed; evaluation sample was not frozen")
    cache = ArtifactCache(cache_dir, offline=offline)
    candidates, rejected, source_evidence = source_pool(source, protocol, cache)
    tokenizers, model_evidence = tokenizer_bundle(models, protocol, tokenizer_dir, cache, offline)
    selected, prompts, exclusions, stats = select_shared(candidates, models, tokenizers, protocol)
    exclusions = rejected + exclusions
    stats["exclusions_by_reason"] = dict(Counter(r["reason"] for r in exclusions))
    stats["source_rows"] = sum(r["source_rows"] for r in source_evidence["units"])
    stats["max_selected_input_tokens"] = {
        key: max(r["input_tokens"] for r in rows) for key, rows in prompts.items()
    }
    artifacts = {
        "items.jsonl": json_lines([{k: v for k, v in r.items() if k != "gold"} for r in selected]),
        "gold.jsonl": json_lines(
            [{"id": r["id"], "category": r["category"], "gold": r["gold"]} for r in selected]
        ),
        "exclusions.jsonl": json_lines(exclusions),
        "scorer_validation.json": json_text(validation),
        "preparation_report.json": json_text(stats),
        **{f"prompts-{key}.jsonl": json_lines(rows) for key, rows in prompts.items()},
    }
    code_files = [
        "src/evaluation/adapter.py",
        "src/evaluation/bfcl_scorer.py",
        "src/evaluation/sampling.py",
        "src/evaluation/prepare.py",
        "src/evaluation/frozen_bundle.py",
        "src/evaluation/validate_scorer.py",
        "src/datasets/profiling.py",
        "src/datasets/artifacts.py",
        "config/dataset_formats.json",
        "requirements-evaluation.txt",
        "requirements-preflight.txt",
        "third_party/bfcl/PROVENANCE.json",
    ]
    payload = {
        "protocol": protocol,
        "protocol_sha256": file_hash(Path(protocol_path)),
        "models": model_evidence,
        "source": source_evidence,
        "bindings": {path: file_hash(PROJECT_ROOT / path) for path in code_files},
        "configuration_bindings": {
            protocol[key]: file_hash(PROJECT_ROOT / protocol[key])
            for key in ("deployment_plan", "preflight_manifest", "dataset_bundle")
        },
        "versions": {
            "python": platform.python_version(),
            **{
                name: importlib.metadata.version(name)
                for name in ("transformers", "huggingface-hub", "tokenizers", "jinja2")
            },
        },
        "selected_ids": [r["id"] for r in selected],
        "selection": stats,
        "status": "prepared_for_scored_runner",
        "model_generations_performed": 0,
        "remaining_runtime_gate": "Scored runner must verify frozen artifacts, container/library/template identities and resource budget on UVA before inference.",
    }
    directory = write_frozen(output_dir, payload, artifacts)
    result = {
        **verify_frozen(directory),
        "directory": str(directory),
        "scorer_cases_passed": validation["cases_passed"],
        "selection": stats,
        "model_generations_performed": 0,
    }
    Path(output_dir, "latest_prepared.json").write_text(json_text(result))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", type=Path, default=PROTOCOL)
    parser.add_argument(
        "--online",
        action="store_true",
        help="Fetch pinned tokenizer/card metadata and missing source files; never weights",
    )
    parser.add_argument(
        "--verify", type=Path, help="Verify an existing frozen directory without downloads"
    )
    args = parser.parse_args()
    try:
        result = (
            verify_frozen(args.verify)
            if args.verify
            else prepare(args.protocol, offline=not args.online)
        )
        print(json.dumps(result, indent=2))
    except Exception as error:
        parser.exit(1, f"Evaluation preparation failed ({type(error).__name__}): {error}\n")


if __name__ == "__main__":
    main()
