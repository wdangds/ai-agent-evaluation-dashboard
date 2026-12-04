"""CPU validation and resumable per-model synthetic GPU exploration; no benchmark gold."""

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import time
import traceback
from pathlib import Path

from src.config import PROJECT_ROOT
from src.evaluation.adapter import parse_output
from src.evaluation.checkpoints import atomic_json, bind, exclusive, now
from src.evaluation.execution_bundle import digest, read_json, sha256
from src.evaluation.preflight import messages_for
from src.models.exploration import verify


def runtime_versions(config):
    import torch

    expected = config["runtime_versions"]
    actual = {
        key: importlib.metadata.version(key)
        for key in expected
        if key not in {"python", "cuda_build"}
    }
    actual.update(python=platform.python_version(), cuda_build=torch.version.cuda)
    if actual != expected:
        raise ValueError("Exploration requires the observed pinned UVA runtime")
    return actual


def tokenizer_for(root, config, model):
    from transformers import AutoConfig, AutoTokenizer

    path = Path(root) / "tokenizers" / model["key"] / model["revision"]
    native = AutoConfig.from_pretrained(path, local_files_only=True, trust_remote_code=False)
    if f"{native.__class__.__module__}.{native.__class__.__name__}" != model["native_config_class"]:
        raise ValueError("Native configuration class changed")
    tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True, trust_remote_code=False)
    if (
        hashlib.sha256(tokenizer.get_chat_template().encode()).hexdigest()
        != model["chat_template_sha256"]
    ):
        raise ValueError("Chat template changed")
    tasks = read_json(Path(root) / config["fixtures"])["tasks"]
    if [row["id"] for row in model["prompts"]] != [task["id"] for task in tasks]:
        raise ValueError("Synthetic fixture IDs mismatch")
    token_hashes = []
    for task, prompt in zip(tasks, model["prompts"], strict=True):
        text = tokenizer.apply_chat_template(
            messages_for(task),
            tokenize=False,
            add_generation_prompt=True,
            **model["template_kwargs"],
        )
        ids = tokenizer(text, add_special_tokens=False)["input_ids"]
        if text != prompt["rendered_prompt"] or len(ids) != prompt["input_tokens"]:
            raise ValueError("Runtime rendering/tokenization differs from CPU preparation")
        token_hashes.append(digest(ids))
    return tokenizer, digest(token_hashes)


def validate_runtime(root, manifest, config, image):
    if str(image) != config["container"] or sha256(image) != config["container_sha256"]:
        raise ValueError("The UVA image differs from the previously validated container")
    versions = runtime_versions(config)
    token_hashes = {m["key"]: tokenizer_for(root, config, m)[1] for m in manifest["models"]}
    gate = {
        "exploration_id": manifest["exploration_id"],
        "container_sha256": config["container_sha256"],
        "versions": versions,
        "tokenization_sha256": token_hashes,
    }
    bind(Path(root) / "runtime_gate.json", gate)
    return {
        "status": "cpu_runtime_validated",
        "exploration_id": manifest["exploration_id"],
        "models": len(manifest["models"]),
        "weights_loaded": False,
    }


def infer(root, manifest, config, model, cache, gate):
    import torch
    from huggingface_hub import snapshot_download
    from transformers import AutoModelForCausalLM, GenerationConfig, set_seed

    if (
        runtime_versions(config) != gate["versions"]
        or not torch.cuda.is_available()
        or torch.cuda.device_count() != 1
        or not torch.cuda.is_bf16_supported()
        or torch.cuda.get_device_name(0) != "NVIDIA RTX A6000"
    ):
        raise ValueError("Exploration requires one visible BF16-capable NVIDIA RTX A6000")
    tokenizer, token_hash = tokenizer_for(root, config, model)
    if token_hash != gate["tokenization_sha256"][model["key"]]:
        raise ValueError("Token IDs differ from validated CPU inputs")
    started = time.monotonic()
    snapshot = Path(
        snapshot_download(
            repo_id=model["model_id"],
            revision=model["revision"],
            cache_dir=str(cache),
            token=False,
            allow_patterns=[
                "*.safetensors",
                "*.safetensors.index.json",
                "config.json",
                "generation_config.json",
            ],
            max_workers=2,
        )
    )
    if sha256(snapshot / "config.json") != model["files"]["config.json"]:
        raise ValueError("Weight configuration differs from the inspected configuration")
    weights = {
        p.name: sha256(p)
        for p in sorted(snapshot.iterdir())
        if p.is_file()
        and (
            p.name.endswith(".safetensors")
            or p.name in {"config.json", "generation_config.json", "model.safetensors.index.json"}
        )
    }
    if not any(name.endswith(".safetensors") for name in weights):
        raise ValueError("Pinned safetensors weights are missing")
    network = (
        AutoModelForCausalLM.from_pretrained(
            snapshot,
            local_files_only=True,
            trust_remote_code=False,
            use_safetensors=True,
            dtype=torch.bfloat16,
            attn_implementation="eager",
        )
        .eval()
        .to("cuda:0")
    )
    torch.cuda.synchronize()
    parameters = sum(parameter.numel() for parameter in network.parameters())
    if not config["size_bounds"]["min_parameters"] <= parameters <= manifest["max_parameters"]:
        raise ValueError(f"Actual loaded parameter count {parameters} exceeds exploration bounds")
    native = network.generation_config
    pad = tokenizer.pad_token_id
    if pad is None:
        pad = (
            native.eos_token_id[0] if isinstance(native.eos_token_id, list) else native.eos_token_id
        )
    generation = GenerationConfig(
        do_sample=False,
        num_beams=1,
        num_return_sequences=1,
        use_cache=True,
        max_new_tokens=config["generation"]["max_new_tokens"],
        max_time=config["generation"]["item_deadline_seconds"],
        repetition_penalty=1.0,
        length_penalty=1.0,
        bos_token_id=native.bos_token_id,
        eos_token_id=native.eos_token_id,
        pad_token_id=pad,
    )
    network.generation_config = generation
    generation, _ = network._prepare_generation_config(generation)
    network.generation_config = generation
    result = {
        "model_id": model["model_id"],
        "revision": model["revision"],
        "model_key": model["key"],
        "actual_parameters": parameters,
        "reported_parameters": model["reported_parameters"],
        "parameter_count_matches_reported": parameters == model["reported_parameters"],
        "load_and_weight_verification_seconds": time.monotonic() - started,
        "gpu": torch.cuda.get_device_name(0),
        "dtype": str(next(network.parameters()).dtype),
        "versions": gate["versions"],
        "container_sha256": gate["container_sha256"],
        "weight_files_sha256": weights,
        "chat_template_sha256": model["chat_template_sha256"],
        "tokenization_sha256": token_hash,
        "template_kwargs": model["template_kwargs"],
        "generation_config": generation.to_dict(),
        "tasks": [],
    }
    if next(network.parameters()).dtype != torch.bfloat16:
        raise ValueError("Loaded weights did not use the required BF16 dtype")
    for prompt in model["prompts"]:
        set_seed(config["generation"]["seed"])
        encoded = tokenizer(
            prompt["rendered_prompt"], add_special_tokens=False, return_tensors="pt"
        ).to("cuda:0")
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()
        started = time.monotonic()
        with torch.inference_mode():
            generated = network.generate(**encoded, generation_config=generation)
        torch.cuda.synchronize()
        elapsed = time.monotonic() - started
        ids = generated[0, encoded["input_ids"].shape[1] :].tolist()
        output = tokenizer.decode(ids, skip_special_tokens=True)
        try:
            parse_output(output)
            parseable = True
        except ValueError:
            parseable = False
        eos = generation.eos_token_id
        ended_eos = bool(ids) and ids[-1] in (eos if isinstance(eos, list) else [eos])
        result["tasks"].append(
            {
                "id": prompt["id"],
                "input_tokens": prompt["input_tokens"],
                "rendered_prompt_sha256": prompt["rendered_prompt_sha256"],
                "output": output,
                "output_tokens": len(ids),
                "strict_format_parseable": parseable,
                "generation_seconds": elapsed,
                "finish_reason": "timeout"
                if elapsed >= config["generation"]["item_deadline_seconds"]
                else "output_cap"
                if len(ids) >= config["generation"]["max_new_tokens"] and not ended_eos
                else "eos",
                "peak_cuda_allocated_bytes": torch.cuda.max_memory_allocated(),
                "peak_cuda_reserved_bytes": torch.cuda.max_memory_reserved(),
            }
        )
    # Response mistakes and malformed JSON are observed development outputs, never exclusion criteria.
    result["status"] = "gpu_smoke_pass"
    result["evaluation_approval"] = False
    return result


def gpu_run(root, manifest, config, key, image, cache, reports):
    model = next((m for m in manifest["models"] if m["key"] == key), None)
    if model is None:
        raise ValueError("Unknown model key in this exploration")
    receipt = read_json(Path(root) / "runtime_gate.json")
    gate = receipt["binding"]
    if (
        receipt["binding_sha256"] != digest(gate)
        or gate["exploration_id"] != manifest["exploration_id"]
        or sha256(image) != gate["container_sha256"]
    ):
        raise ValueError("Exploration runtime gate/container mismatch")
    directory = Path(reports) / manifest["exploration_id"] / key
    with exclusive(directory):
        attempts = sorted(directory.glob("attempt-*.json"))
        for path in attempts:
            previous = read_json(path)
            if (
                digest({k: v for k, v in previous.items() if k != "report_sha256"})
                != previous["report_sha256"]
                or previous["exploration_id"] != manifest["exploration_id"]
                or previous["model_key"] != key
            ):
                raise ValueError("Prior exploration report identity mismatch")
            if previous["status"] == "gpu_smoke_pass":
                return {"status": "already_completed", "model_key": key, "report": str(path)}, 0
        if len(attempts) >= 3:
            raise ValueError(
                "Three exploration attempts already exist; inspect failures before further work"
            )
        path = directory / f"attempt-{len(attempts) + 1}.json"
        report = {
            "exploration_id": manifest["exploration_id"],
            "model_key": key,
            "purpose": "Synthetic infrastructure exploration only; not a benchmark result.",
            "status": "started",
            "started_at": now(),
            "job_id": os.environ.get("SLURM_JOB_ID"),
        }

        def save():
            report.pop("report_sha256", None)
            report["report_sha256"] = digest(report)
            atomic_json(path, report)

        save()
        try:
            report.update(infer(root, manifest, config, model, cache, gate))
        except Exception as error:
            # This worker uses public model IDs/token=False and no database secrets.
            # Keep actionable library diagnostics in private job logs/reports.
            traceback.print_exc()
            report.update(
                status="infrastructure_error",
                error_type=type(error).__name__,
                error_message=str(error)[:2000],
            )
        report["ended_at"] = now()
        save()
        return {"status": report["status"], "model_key": key, "report": str(path)}, int(
            report["status"] != "gpu_smoke_pass"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("check", "validate", "gpu"), default="check")
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT)
    parser.add_argument(
        "--image",
        type=Path,
        default=Path("/share/resources/containers/apptainer/pytorch-2.11.0.sif"),
    )
    parser.add_argument("--model-key")
    scratch = Path("/scratch") / os.environ.get("USER", "unknown")
    parser.add_argument("--cache", type=Path, default=scratch / "agent-dashboard-preflight/hub")
    parser.add_argument(
        "--reports", type=Path, default=scratch / "agent-dashboard-model-exploration"
    )
    args = parser.parse_args()
    manifest, config = verify(args.root)
    if args.mode == "check":
        result, status = (
            {
                "exploration_id": manifest["exploration_id"],
                "models": len(manifest["models"]),
                "new_gpu_checks": sum(
                    not m.get("previous_smoke_job_id") for m in manifest["models"]
                ),
            },
            0,
        )
    elif args.mode == "validate":
        result, status = validate_runtime(args.root, manifest, config, args.image), 0
    else:
        result, status = gpu_run(
            args.root, manifest, config, args.model_key, args.image, args.cache, args.reports
        )
    print(json.dumps(result, indent=2))
    raise SystemExit(status)


if __name__ == "__main__":
    main()
