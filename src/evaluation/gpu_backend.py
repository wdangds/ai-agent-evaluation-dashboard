"""Lazy GPU dependencies and fail-closed checks for the frozen two-model pilot."""

import hashlib
import importlib.metadata
import platform
import time
from pathlib import Path

from src.evaluation.adapter import messages_for
from src.evaluation.execution_bundle import (
    COHORT_SCHEMA,
    EXTENSION_SCHEMA,
    digest,
    execution_models,
    read_json,
    read_rows,
    sha256,
)


def versions(manifest):
    import torch

    expected = dict(manifest["protocol"]["hpc_target"]["observed_preflight_versions"])
    expected.update({"safetensors": "0.8.0", "jinja2": "3.1.6"})
    actual = {
        name: importlib.metadata.version(name)
        for name in expected
        if name not in {"python", "cuda_build"}
    }
    actual.update(python=platform.python_version(), cuda_build=torch.version.cuda)
    if actual != expected:
        raise ValueError(f"HPC runtime versions differ from the frozen target: {actual}")
    return actual


def tokenizer_inputs(root, directory, model):
    from transformers import AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(
        Path(root) / "tokenizers" / model["key"] / model["revision"],
        trust_remote_code=False,
        local_files_only=True,
    )
    if (
        hashlib.sha256(tokenizer.get_chat_template().encode()).hexdigest()
        != model["chat_template_sha256"]
    ):
        raise ValueError("Chat template differs from the frozen template")
    items = read_rows(directory / "items.jsonl")
    prompts = read_rows(directory / f"prompts-{model['key']}.jsonl")
    token_hashes = []
    for item, prompt in zip(items, prompts, strict=True):
        if model.get("render_clock"):
            from src.evaluation.template_rendering import render_chat

            text = render_chat(tokenizer, messages_for(item), model)
        else:
            text = tokenizer.apply_chat_template(
                messages_for(item),
                tokenize=False,
                add_generation_prompt=True,
                **model["template_kwargs"],
            )
        ids = tokenizer(text, add_special_tokens=False)["input_ids"]
        if text != prompt["rendered_prompt"] or len(ids) != prompt["input_tokens"]:
            raise ValueError("Runtime prompt rendering/tokenization differs from the frozen input")
        token_hashes.append({"id": item["id"], "token_ids_sha256": digest(ids)})
    return tokenizer, prompts, digest(token_hashes)


def validate_runtime(root, execution, manifest, directory, image):
    """CPU check only: no weights, no generation and no CUDA initialization."""
    image = Path(image)
    if str(image) != manifest["protocol"]["hpc_target"]["container"]:
        raise ValueError("Unexpected container path")
    actual_versions = versions(manifest)
    tokenization = {}
    for model in execution_models(execution, manifest, root):
        _, _, tokenization[model["key"]] = tokenizer_inputs(root, directory, model)
        if (
            model.get("tokenization_sha256")
            and tokenization[model["key"]] != model["tokenization_sha256"]
        ):
            raise ValueError("Full-sample tokenization differs from cohort preparation")
    container_hash = sha256(image)
    if execution["schema"] in {EXTENSION_SCHEMA, COHORT_SCHEMA}:
        extension = read_json(Path(root) / execution["extension_directory"] / "manifest.json")
        if container_hash != extension["protocol"]["expected_container_sha256"]:
            raise ValueError(
                "An extension must use the container already validated for the parent run"
            )
    return {
        "execution_id": execution["execution_id"],
        "container_sha256": container_hash,
        "versions": actual_versions,
        "tokenization_sha256": tokenization,
    }


class Backend:
    def __init__(self, root, manifest, directory, model, cache, gate, image):
        import torch
        from huggingface_hub import snapshot_download
        from transformers import AutoModelForCausalLM, GenerationConfig

        self.torch = torch
        self.settings = manifest["protocol"]["generation"]
        self.first = True
        if versions(manifest) != gate["versions"] or sha256(image) != gate["container_sha256"]:
            raise ValueError("Runtime/container changed since CPU validation")
        if (
            not torch.cuda.is_available()
            or torch.cuda.device_count() != 1
            or not torch.cuda.is_bf16_supported()
            or torch.cuda.get_device_name(0) != "NVIDIA RTX A6000"
        ):
            raise ValueError("The frozen pilot requires one BF16-capable NVIDIA RTX A6000")
        self.tokenizer, _, token_hash = tokenizer_inputs(root, directory, model)
        if token_hash != gate["tokenization_sha256"][model["key"]]:
            raise ValueError("Token IDs changed since CPU validation")
        started = time.monotonic()
        snapshot = Path(
            snapshot_download(
                repo_id=model["model_id"],
                revision=model["revision"],
                cache_dir=str(cache),
                allow_patterns=[
                    "*.safetensors",
                    "*.safetensors.index.json",
                    "config.json",
                    "generation_config.json",
                ],
                token=False,
                max_workers=2,
            )
        )
        if sha256(snapshot / "config.json") != model["files"]["config.json"]:
            raise ValueError("Checkpoint configuration differs from frozen configuration")
        files = {
            p.name: sha256(p)
            for p in sorted(snapshot.iterdir())
            if p.is_file()
            and (
                p.name.endswith(".safetensors")
                or p.name
                in {"config.json", "generation_config.json", "model.safetensors.index.json"}
            )
        }
        if not any(name.endswith(".safetensors") for name in files):
            raise ValueError("No safetensors weights at the pinned revision")
        if (
            model.get("expected_weight_files_sha256")
            and files != model["expected_weight_files_sha256"]
        ):
            raise ValueError("Weight inventory differs from the verified GPU exploration")
        # The snapshot cache directory is pinned by the Hub commit; no custom code or pickle.
        self.network = (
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
        if sum(p.numel() for p in self.network.parameters()) != model["parameters"]:
            raise ValueError("Loaded parameter count differs from preflight evidence")
        if next(self.network.parameters()).dtype != torch.bfloat16:
            raise ValueError("Loaded dtype is not BF16")
        native = self.network.generation_config
        pad = self.tokenizer.pad_token_id
        if pad is None:
            eos = native.eos_token_id
            pad = eos[0] if isinstance(eos, list) else eos
        self.generation = GenerationConfig(
            do_sample=False,
            num_beams=1,
            num_return_sequences=1,
            max_new_tokens=self.settings["max_new_tokens"],
            use_cache=True,
            repetition_penalty=1.0,
            length_penalty=1.0,
            bos_token_id=native.bos_token_id,
            eos_token_id=native.eos_token_id,
            pad_token_id=pad,
        )
        # Transformers 5 fills unset fields from model.generation_config. Replace that
        # source too, so repository defaults cannot silently add output constraints.
        # This private resolution API is checked against the exact pinned 5.25.1 source.
        self.network.generation_config = self.generation
        self.generation, _ = self.network._prepare_generation_config(self.generation)
        self.network.generation_config = self.generation
        properties = torch.cuda.get_device_properties(0)
        self.runtime = {
            "container_sha256": gate["container_sha256"],
            "versions": gate["versions"],
            "weights_sha256": files,
            "tokenization_sha256": token_hash,
            "gpu": properties.name,
            "gpu_total_memory_bytes": properties.total_memory,
            "gpu_capability": list(torch.cuda.get_device_capability(0)),
            "dtype": "bfloat16",
            "attention_implementation": "eager",
            "generation_config": self.generation.to_dict(),
            "seed_per_item": self.settings["seed"],
            "timeout_semantics": "120-second deadline checked between decoding iterations",
        }
        self.load_seconds = time.monotonic() - started

    def generate(self, prompt):
        from transformers import StoppingCriteria, StoppingCriteriaList, set_seed

        torch = self.torch
        limit = self.settings["item_inference_timeout_seconds"]

        class Deadline(StoppingCriteria):
            def __init__(self, end):
                self.end, self.expired = end, False

            def __call__(self, input_ids, scores, **kwargs):
                self.expired = time.monotonic() >= self.end
                return self.expired

        set_seed(self.settings["seed"])
        encoded = self.tokenizer(
            prompt["rendered_prompt"],
            add_special_tokens=False,
            return_tensors="pt",
        ).to("cuda:0")
        if encoded["input_ids"].shape[1] != prompt["input_tokens"]:
            raise ValueError("Encoded input length mismatch")
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()
        started = time.monotonic()
        stop = Deadline(started + limit)
        with torch.inference_mode():
            generated = self.network.generate(
                **encoded,
                generation_config=self.generation,
                stopping_criteria=StoppingCriteriaList([stop]),
            )
        torch.cuda.synchronize()
        elapsed = time.monotonic() - started
        new_ids = generated[0, encoded["input_ids"].shape[1] :].tolist()
        eos = self.generation.eos_token_id
        eos_ids = eos if isinstance(eos, list) else [eos]
        ended_eos = bool(new_ids) and new_ids[-1] in eos_ids
        state = (
            "timeout"
            if stop.expired or elapsed >= limit
            else "truncated"
            if len(new_ids) >= self.settings["max_new_tokens"] and not ended_eos
            else "completed"
        )
        outcome = {
            "state": state,
            "output": self.tokenizer.decode(new_ids, skip_special_tokens=True),
            "output_token_ids": new_ids,
            "output_tokens": len(new_ids),
            "input_tokens": prompt["input_tokens"],
            "rendered_prompt_sha256": prompt["rendered_prompt_sha256"],
            "generation_seconds": elapsed,
            "ended_with_eos": ended_eos,
            "first_generation_in_process": self.first,
            "peak_cuda_allocated_bytes": torch.cuda.max_memory_allocated(),
            "peak_cuda_reserved_bytes": torch.cuda.max_memory_reserved(),
        }
        self.first = False
        return outcome
