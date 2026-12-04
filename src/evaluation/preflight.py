"""Pinned, synthetic development checks. These are not benchmark scores.

Template mode downloads tokenizer metadata only. GPU mode loads one selected
checkpoint and records raw generations without executing any generated tool call.
Heavy dependencies are imported only by the CLI, keeping the dashboard independent.
"""

import argparse
import hashlib
import importlib.metadata
import json
import platform
import re
import time
from datetime import UTC, datetime
from pathlib import Path

from src.config import PROJECT_ROOT

MANIFEST = PROJECT_ROOT / "config" / "pilot_preflight.json"
INSTRUCTION = (
    'Select available tools for the request. Return only a JSON object with a "calls" '
    'list. Each call must contain "name" and "arguments". If no tool applies, '
    'return {"calls": []}. Do not invent tools or report tool results.'
)


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_inputs(path=MANIFEST):
    manifest = json.loads(path.read_text())
    keys = [model["key"] for model in manifest["models"]]
    if len(keys) != len(set(keys)):
        raise ValueError("Duplicate model keys")
    for model in manifest["models"]:
        if not re.fullmatch(r"[0-9a-f]{40}", model["revision"]):
            raise ValueError(f"Unpinned revision: {model['key']}")
    fixture_path = PROJECT_ROOT / manifest["fixtures"]
    fixtures = json.loads(fixture_path.read_text())
    return manifest, fixtures, fixture_path


def messages_for(task):
    """Common prompted interface; native tool templates are a separate track."""
    return [
        {"role": "system", "content": INSTRUCTION},
        {
            "role": "user",
            "content": json.dumps(
                {"request": task["request"], "tools": task["tools"]},
                ensure_ascii=False,
                sort_keys=True,
            ),
        },
    ]


def json_object_output(output):
    """A strict parseability diagnostic, not correctness or tool-call accuracy."""
    try:
        return isinstance(json.loads(output), dict)
    except (ValueError, TypeError):
        return False


def package_versions():
    versions = {"python": platform.python_version()}
    for name in ("transformers", "torch", "huggingface-hub", "tokenizers", "safetensors"):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    return versions


def check_model(model, manifest, tasks, args):
    from transformers import AutoTokenizer

    options = {
        "revision": model["revision"],
        "cache_dir": str(args.cache_dir),
        "local_files_only": args.local_files_only,
        "trust_remote_code": False,
        "token": False,
    }
    tokenizer = AutoTokenizer.from_pretrained(model["model_id"], **options)
    if not tokenizer.chat_template:
        raise ValueError("No official chat template; needs an explicitly reviewed adapter")
    template = tokenizer.get_chat_template()
    result = {
        "key": model["key"],
        "model_id": model["model_id"],
        "revision": model["revision"],
        "template_kwargs": model["template_kwargs"],
        "chat_template_sha256": hashlib.sha256(template.encode()).hexdigest(),
        "tasks": [],
    }
    for task in tasks:
        rendered = tokenizer.apply_chat_template(
            messages_for(task),
            tokenize=False,
            add_generation_prompt=True,
            **model["template_kwargs"],
        )
        # The rendered template already contains its required special tokens.
        token_ids = tokenizer(rendered, add_special_tokens=False)["input_ids"]
        if len(token_ids) + 512 > manifest["context_tokens"]:
            raise ValueError(f"Input exceeds scored-pilot token budget: {task['id']}")
        result["tasks"].append(
            {
                "id": task["id"],
                "input_tokens": len(token_ids),
                "rendered_prompt": rendered,
            }
        )
    if args.mode == "templates":
        result["status"] = "template_pass"
        return result

    import torch
    from transformers import AutoModelForCausalLM, set_seed

    if not torch.cuda.is_available():
        raise RuntimeError("GPU mode requires a Slurm GPU allocation and CUDA")
    if not torch.cuda.is_bf16_supported():
        raise RuntimeError("This preflight requires BF16; no silent dtype fallback")
    set_seed(manifest["seed"])
    torch.cuda.reset_peak_memory_stats()
    started = time.perf_counter()
    network = (
        AutoModelForCausalLM.from_pretrained(
            model["model_id"],
            dtype=torch.bfloat16,
            use_safetensors=True,
            **options,
        )
        .eval()
        .to("cuda:0")
    )
    torch.cuda.synchronize()
    result.update(
        {
            "load_seconds": time.perf_counter() - started,
            "actual_parameters": sum(parameter.numel() for parameter in network.parameters()),
            "gpu": torch.cuda.get_device_name(0),
            "cuda_build": torch.version.cuda,
            "dtype": str(next(network.parameters()).dtype),
            "max_new_tokens": manifest["max_new_tokens"],
            "seed": manifest["seed"],
        }
    )
    for task in result["tasks"]:
        encoded = tokenizer(
            task["rendered_prompt"],
            add_special_tokens=False,
            return_tensors="pt",
        ).to("cuda:0")
        started = time.perf_counter()
        with torch.inference_mode():
            generated = network.generate(
                **encoded,
                max_new_tokens=manifest["max_new_tokens"],
                do_sample=False,
                num_beams=1,
                pad_token_id=(
                    tokenizer.pad_token_id
                    if tokenizer.pad_token_id is not None
                    else tokenizer.eos_token_id
                ),
            )
        torch.cuda.synchronize()
        elapsed = time.perf_counter() - started
        new_ids = generated[0, encoded["input_ids"].shape[1] :]
        output = tokenizer.decode(new_ids, skip_special_tokens=True)
        task.update(
            {
                "output": output,
                "output_tokens": len(new_ids),
                "generation_seconds": elapsed,
                "json_object_parseable": json_object_output(output),
                "hit_output_cap": len(new_ids) == manifest["max_new_tokens"],
            }
        )
    result["peak_cuda_allocated_bytes"] = torch.cuda.max_memory_allocated()
    result["peak_cuda_reserved_bytes"] = torch.cuda.max_memory_reserved()
    # Poor task responses remain recorded outputs, not infrastructure failures.
    result["status"] = "gpu_smoke_pass"
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("templates", "gpu"), default="templates")
    parser.add_argument("--model-key", default="all")
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=PROJECT_ROOT / "data/processed/preflight",
    )
    parser.add_argument("--local-files-only", action="store_true")
    args = parser.parse_args()
    manifest, fixtures, fixture_path = load_inputs()
    selected = [m for m in manifest["models"] if args.model_key in ("all", m["key"])]
    if not selected or (args.mode == "gpu" and len(selected) != 1):
        parser.error("Select one known --model-key for GPU mode; templates allows all")
    args.cache_dir.mkdir(parents=True, exist_ok=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    report = {
        "purpose": manifest["purpose"],
        "preflight_id": manifest["preflight_id"],
        "mode": args.mode,
        "manifest_sha256": file_hash(MANIFEST),
        "fixtures_sha256": file_hash(fixture_path),
        "runner_sha256": file_hash(Path(__file__)),
        "versions": package_versions(),
        "models": [],
    }
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    destination = args.output_dir / f"{stamp}-{args.mode}-{args.model_key}.json"
    for model in selected:
        print(f"Checking {model['key']} ({args.mode})", flush=True)
        try:
            result = check_model(model, manifest, fixtures["tasks"], args)
        except Exception as error:
            result = {
                "key": model["key"],
                "model_id": model["model_id"],
                "revision": model["revision"],
                "status": "error",
                "error_type": type(error).__name__,
                "error": str(error),
            }
        report["models"].append(result)
        destination.write_text(json.dumps(report, indent=2) + "\n")
        print(f"{model['key']}: {result['status']}", flush=True)
    print(f"Report: {destination}")
    raise SystemExit(int(any(m["status"] == "error" for m in report["models"])))


if __name__ == "__main__":
    main()
