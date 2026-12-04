"""Add Hermes to the existing sample without reselection or changing prior executions."""

import argparse
import hashlib
import importlib.metadata
import json
import re
from pathlib import Path

from src.config import PROJECT_ROOT
from src.datasets.artifacts import ArtifactCache
from src.evaluation.adapter import messages_for
from src.evaluation.execution_bundle import digest, package, read_json, read_rows, sha256
from src.evaluation.frozen_bundle import json_lines, json_text, verify_frozen
from src.evaluation.prepare import TOKENIZER_PATTERNS

PROTOCOL = PROJECT_ROOT / "config/hermes_evaluation_extension.json"


def smoke_evidence(path, model, parent):
    report = read_json(path)
    manifest_path = PROJECT_ROOT / "config/pilot_preflight.json"
    preflight = read_json(manifest_path)
    expected = {
        "manifest_sha256": sha256(manifest_path),
        "fixtures_sha256": sha256(PROJECT_ROOT / preflight["fixtures"]),
        "runner_sha256": sha256(PROJECT_ROOT / "src/evaluation/preflight.py"),
    }
    if (
        report["mode"] != "gpu"
        or report["preflight_id"] != preflight["preflight_id"]
        or any(report.get(key) != value for key, value in expected.items())
        or len(report["models"]) != 1
    ):
        raise ValueError("Hermes smoke report provenance mismatch")
    observed = report["models"][0]
    if (
        any(
            observed[key] != model[key]
            for key in ("key", "model_id", "revision", "template_kwargs")
        )
        or observed["status"] != "gpu_smoke_pass"
        or observed["actual_parameters"] != model["reported_parameters"]
        or observed["gpu"] != "NVIDIA RTX A6000"
        or observed["dtype"] != "torch.bfloat16"
        or observed["cuda_build"]
        != parent["protocol"]["hpc_target"]["observed_preflight_versions"]["cuda_build"]
    ):
        raise ValueError("Hermes GPU smoke configuration mismatch")
    target = parent["protocol"]["hpc_target"]["observed_preflight_versions"]
    if any(
        report["versions"].get(key) != version
        for key, version in target.items()
        if key != "cuda_build"
    ):
        raise ValueError("Hermes smoke runtime differs from the parent target")
    return observed, {
        "evidence_kind": "user_supplied_terminal_json_not_direct_hpc_retrieval",
        "saved_report_sha256": sha256(path),
        **{
            key: observed[key]
            for key in (
                "status",
                "actual_parameters",
                "gpu",
                "dtype",
                "load_seconds",
                "peak_cuda_allocated_bytes",
                "peak_cuda_reserved_bytes",
                "chat_template_sha256",
            )
        },
        "interpretation": "Development infrastructure evidence only; not a benchmark score.",
    }


def render_existing(items, tokenizer, model, generation):
    prompts = []
    for item in items:
        text = tokenizer.apply_chat_template(
            messages_for(item),
            tokenize=False,
            add_generation_prompt=True,
            **model["template_kwargs"],
        )
        ids = tokenizer(text, add_special_tokens=False)["input_ids"]
        if (
            not 0 < len(ids) <= generation["max_rendered_input_tokens"]
            or len(ids) + generation["max_new_tokens"] > generation["context_tokens"]
        ):
            raise ValueError("Hermes cannot fit the frozen sample; refusing to resample")
        prompts.append(
            {
                "id": item["id"],
                "rendered_prompt": text,
                "input_tokens": len(ids),
                "rendered_prompt_sha256": hashlib.sha256(text.encode()).hexdigest(),
            }
        )
    return prompts


def prepare(frozen, report, output, online=False):
    from transformers import AutoTokenizer

    frozen, output = Path(frozen), Path(output)
    verify_frozen(frozen)
    parent = read_json(frozen / "manifest.json")
    protocol = read_json(PROTOCOL)
    if (
        parent["freeze_id"] != protocol["parent_freeze_id"]
        or parent["protocol"]["protocol_id"] != protocol["parent_protocol_id"]
    ):
        raise ValueError("Extension belongs to a different frozen sample/protocol")
    expected_versions = {
        "transformers": "5.25.1",
        "huggingface-hub": "2.5.0",
        "tokenizers": "0.23.3",
        "jinja2": "3.1.6",
    }
    if any(importlib.metadata.version(key) != value for key, value in expected_versions.items()):
        raise ValueError("Use the pinned requirements-evaluation CPU environment")
    model = next(
        m
        for m in read_json(PROJECT_ROOT / "config/pilot_preflight.json")["models"]
        if m["key"] == protocol["model_key"]
    )
    observed, evidence = smoke_evidence(report, model, parent)
    path = PROJECT_ROOT / "data/raw/evaluation_tokenizers" / model["key"] / model["revision"]
    if online:
        from huggingface_hub import snapshot_download

        snapshot_download(
            repo_id=model["model_id"],
            revision=model["revision"],
            local_dir=path,
            allow_patterns=TOKENIZER_PATTERNS,
            token=False,
            max_workers=2,
        )
    cache = ArtifactCache(
        PROJECT_ROOT / "data/raw/evaluation_extension_metadata", offline=not online
    )
    url = f"https://huggingface.co/api/models/{model['model_id']}/revision/{model['revision']}"
    metadata_path, _ = cache.get(url, max_bytes=8 * 1024 * 1024)
    metadata = read_json(metadata_path)
    config = read_json(path / "config.json")
    inventory = {entry["rfilename"] for entry in metadata["siblings"]}
    if (
        metadata["sha"] != model["revision"]
        or metadata.get("private")
        or metadata.get("gated") not in (False, None)
        or config.get("model_type") != "mistral"
        or config.get("quantization_config")
        or config.get("num_local_experts")
        or config.get("max_position_embeddings", 0)
        < parent["protocol"]["generation"]["context_tokens"]
        or not {"model.safetensors", "model.safetensors.index.json"}.intersection(inventory)
        or not 500_000_000 <= model["reported_parameters"] <= 8_000_000_000
        or not re.search(r"(?m)^license:\s*apache-2.0\s*$", (path / "README.md").read_text())
    ):
        raise ValueError(
            "Pinned Hermes access, architecture, size, context or license needs review"
        )
    files = {
        p.relative_to(path).as_posix(): sha256(p)
        for p in sorted(path.rglob("*"))
        if p.is_file() and ".cache" not in p.relative_to(path).parts
    }
    if any(name.endswith((".safetensors", ".bin", ".py")) for name in files):
        raise ValueError("Extension preparation must not load weights or custom code")
    tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True, trust_remote_code=False)
    template_hash = hashlib.sha256(tokenizer.get_chat_template().encode()).hexdigest()
    if template_hash != observed["chat_template_sha256"]:
        raise ValueError("Hermes template differs from the successful pinned smoke check")
    items = read_rows(frozen / "items.jsonl")
    prompts = render_existing(items, tokenizer, model, parent["protocol"]["generation"])
    prompt_text = json_lines(prompts)
    reviewed = {
        "key": model["key"],
        "model_id": model["model_id"],
        "revision": model["revision"],
        "family_group": model["family_group"],
        "parameters": observed["actual_parameters"],
        "template_kwargs": model["template_kwargs"],
        "chat_template_sha256": template_hash,
        "files": files,
        "metadata_url": url,
        "metadata_sha256": sha256(metadata_path),
        "license_declared": "apache-2.0",
        "access": "public_ungated",
        "max_position_embeddings": config["max_position_embeddings"],
    }
    payload = {
        "schema": "agent-evaluation-extension-v1",
        "protocol": protocol,
        "protocol_sha256": sha256(PROTOCOL),
        "parent_freeze_id": parent["freeze_id"],
        "selected_ids_sha256": digest(parent["selected_ids"]),
        "generation_sha256": digest(parent["protocol"]["generation"]),
        "model": reviewed,
        "smoke_evidence": evidence,
        "selected_examples": len(items),
        "max_input_tokens": max(p["input_tokens"] for p in prompts),
        "prompts_sha256": hashlib.sha256(prompt_text.encode()).hexdigest(),
        "preparation_versions": expected_versions,
        "terms_review": "Pinned Apache-2.0 model card/config reviewed for local research evaluation; "
        "aggregate reporting only. No weights or raw tasks redistributed publicly.",
        "model_generations_performed": 0,
    }
    extension_id = digest(payload)
    destination = output / "extensions" / extension_id
    destination.mkdir(parents=True, exist_ok=True)
    for name, text in {
        "manifest.json": json_text({**payload, "extension_id": extension_id}),
        "prompts-hermes2.jsonl": prompt_text,
    }.items():
        target = destination / name
        if target.exists() and target.read_text() != text:
            raise ValueError("Refusing to overwrite immutable extension artifacts")
        target.write_text(text)
    receipt = package(frozen, output / "hermes-scored-upload.tar.gz", extension=destination)
    return {
        **receipt,
        "extension_id": extension_id,
        "selected_examples": len(items),
        "max_input_tokens": payload["max_input_tokens"],
        "model_generations_performed": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frozen", required=True, type=Path)
    parser.add_argument("--smoke-report", required=True, type=Path)
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "data/processed/evaluation")
    parser.add_argument("--online", action="store_true")
    args = parser.parse_args()
    print(json.dumps(prepare(args.frozen, args.smoke_report, args.output, args.online), indent=2))


if __name__ == "__main__":
    main()
