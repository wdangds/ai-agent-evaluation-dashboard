"""Prepare a bounded pinned small-model exploration bundle, without downloading weights."""

import argparse
import gzip
import hashlib
import importlib.metadata
import json
import shutil
import tarfile
import tempfile
from collections import Counter
from pathlib import Path

from src.config import PROJECT_ROOT
from src.evaluation.checkpoints import atomic_json
from src.evaluation.execution_bundle import digest, read_json, safe_path, sha256
from src.evaluation.preflight import messages_for

CONFIG = PROJECT_ROOT / "config/model_exploration.json"
FILES = (
    "src/config.py",
    "src/models/__init__.py",
    "src/models/exploration.py",
    "src/evaluation/__init__.py",
    "src/evaluation/exploration.py",
    "src/evaluation/preflight.py",
    "src/evaluation/adapter.py",
    "src/evaluation/checkpoints.py",
    "src/evaluation/execution_bundle.py",
    "requirements-preflight.txt",
    "scripts/hpc/setup_exploration.sh",
    "scripts/hpc/exploration.slurm",
    "scripts/hpc/submit_exploration.sh",
    "scripts/hpc/export_exploration.sh",
    "docs/MODEL_EXPLORATION.md",
)
PATTERNS = [
    "tokenizer*",
    "special_tokens_map.json",
    "chat_template.jinja",
    "chat_templates/*",
    "vocab.*",
    "merges.txt",
    "added_tokens.json",
    "config.json",
    "README.md",
    "LICENSE*",
]


def select(config, limit=10, max_parameters=None):
    bounds = config["size_bounds"]
    if not 1 <= limit <= bounds["max_models"]:
        raise ValueError("Exploration limit exceeds configured max_models")
    maximum = bounds["max_parameters"] if max_parameters is None else max_parameters
    if not bounds["min_parameters"] <= maximum <= bounds["max_parameters"]:
        raise ValueError("Size cap must remain within the configured parameter policy")
    selected, excluded, families, seen, seen_keys = [], [], Counter(), set(), set()
    for model in config["models"]:
        pair = (model["model_id"], model["revision"])
        if pair in seen or model["key"] in seen_keys:
            raise ValueError("Duplicate model revision/key in exploration configuration")
        seen.add(pair)
        seen_keys.add(model["key"])
        if (
            len(model["revision"]) != 40
            or any(c not in "0123456789abcdef" for c in model["revision"])
            or not model["key"]
            or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789_" for c in model["key"])
        ):
            raise ValueError("Exploration requires pinned revisions and simple model keys")
        count = model["reported_parameters"]
        reason = (
            "deferred_adapter_review"
            if model.get("deferred_reason")
            else "outside_size_cap"
            if not bounds["min_parameters"] <= count <= maximum
            else "family_cap"
            if families[model["family_group"]] >= bounds["max_per_family"]
            else "limit_reached"
            if len(selected) >= limit
            else None
        )
        if reason:
            excluded.append(
                {
                    "model_key": model["key"],
                    "reason": reason,
                    **(
                        {"detail": model["deferred_reason"]} if model.get("deferred_reason") else {}
                    ),
                }
            )
            continue
        if model["reasoning_mode_review"] == "documented_switch_to_verify" and not (
            model["template_kwargs"].get("enable_thinking") is False
            or model["template_kwargs"].get("thinking") is False
        ):
            raise ValueError("A documented non-thinking switch must be explicitly disabled")
        selected.append(model)
        families[model["family_group"]] += 1
    if not selected:
        raise ValueError("No candidates meet the configured exploration bounds")
    return selected, excluded


def inspect_model(model, config, cache, online):
    from huggingface_hub import snapshot_download
    from transformers import AutoConfig, AutoTokenizer

    from src.datasets.artifacts import ArtifactCache

    path = Path(cache) / model["key"] / model["revision"]
    if online:
        snapshot_download(
            repo_id=model["model_id"],
            revision=model["revision"],
            local_dir=path,
            allow_patterns=PATTERNS,
            token=False,
            max_workers=2,
        )
    files = {
        p.relative_to(path).as_posix(): sha256(p)
        for p in sorted(path.rglob("*"))
        if p.is_file() and ".cache" not in p.relative_to(path).parts
    }
    if any(name.endswith((".safetensors", ".bin", ".py")) for name in files):
        raise ValueError("Exploration preparation may contain tokenizer metadata only")
    api = ArtifactCache(Path(cache) / "metadata", offline=not online)
    url = f"https://huggingface.co/api/models/{model['model_id']}/revision/{model['revision']}"
    metadata_path, _ = api.get(url, max_bytes=8 * 1024 * 1024)
    metadata, raw = read_json(metadata_path), read_json(path / "config.json")
    inventory = {entry["rfilename"] for entry in metadata["siblings"]}
    from huggingface_hub import ModelCard

    license_value = ModelCard((path / "README.md").read_text()).data.to_dict().get("license")
    if (
        metadata["sha"] != model["revision"]
        or metadata.get("private")
        or metadata.get("gated") not in (False, None)
        or license_value != model["license_declared"]
        or license_value not in config["allowed_license_declarations"]
        or raw.get("model_type") not in config["allowed_model_types"]
        or raw.get("quantization_config")
        or raw.get("vision_config")
        or raw.get("audio_config")
        or any(raw.get(k) for k in ("num_experts", "num_local_experts", "num_experts_per_tok"))
        or raw.get("max_position_embeddings", 0) < config["context_tokens"]
        or not {"model.safetensors", "model.safetensors.index.json"}.intersection(inventory)
    ):
        raise ValueError(
            "Public access, license declaration, dense text architecture or context check failed"
        )
    native = AutoConfig.from_pretrained(path, local_files_only=True, trust_remote_code=False)
    if not native.__class__.__module__.startswith("transformers.models."):
        raise ValueError(
            "Native Transformers support is required; repository code is never enabled"
        )
    tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True, trust_remote_code=False)
    template = tokenizer.get_chat_template()
    fixtures = read_json(PROJECT_ROOT / config["fixtures"])["tasks"]
    prompts = []
    for item in fixtures:
        rendered = tokenizer.apply_chat_template(
            messages_for(item),
            tokenize=False,
            add_generation_prompt=True,
            **model["template_kwargs"],
        )
        count = len(tokenizer(rendered, add_special_tokens=False)["input_ids"])
        if count + 512 > config["context_tokens"]:
            raise ValueError("Synthetic prompt exceeds the future common context reservation")
        prompts.append(
            {
                "id": item["id"],
                "rendered_prompt": rendered,
                "input_tokens": count,
                "rendered_prompt_sha256": hashlib.sha256(rendered.encode()).hexdigest(),
            }
        )
    return {
        **model,
        "files": files,
        "chat_template_sha256": hashlib.sha256(template.encode()).hexdigest(),
        "native_config_class": f"{native.__class__.__module__}.{native.__class__.__name__}",
        "custom_code_mapping_declared": bool(raw.get("auto_map")),
        "max_position_embeddings": raw["max_position_embeddings"],
        "metadata_url": url,
        "metadata_sha256": sha256(metadata_path),
        "reported_parameter_basis": "Prior pinned Hub safetensors metadata; actual count awaits GPU loading.",
        "license_review": "Standard declaration and publisher source captured for research smoke exploration; full evaluation terms/upstream review remains separate.",
        "prompts": prompts,
        "status": "cpu_template_ready_gpu_check_pending",
    }


def verify(root):
    root = Path(root)
    manifest = read_json(root / "exploration_manifest.json")
    if (
        manifest["schema"] != "small-model-exploration-bundle-v1"
        or digest({k: v for k, v in manifest.items() if k != "exploration_id"})
        != manifest["exploration_id"]
        or (root / "EXPLORATION_ID").read_text().strip() != manifest["exploration_id"]
    ):
        raise ValueError("Exploration identity mismatch")
    for name, expected in manifest["files"].items():
        if sha256(safe_path(root, name)) != expected:
            raise ValueError(f"Exploration file integrity mismatch: {name}")
    config = read_json(root / "config/model_exploration.json")
    required = set(FILES) | {"config/model_exploration.json", config["fixtures"]}
    keys = [m["key"] for m in manifest["models"]]
    if len(keys) != len(set(keys)) or not 1 <= len(keys) <= 10:
        raise ValueError("Exploration requires 1..10 distinct candidates")
    for model in manifest["models"]:
        for name, expected in model["files"].items():
            relative = f"tokenizers/{model['key']}/{model['revision']}/{name}"
            required.add(relative)
            if manifest["files"].get(relative) != expected:
                raise ValueError("Tokenizer file binding mismatch")
    if required != set(manifest["files"]):
        raise ValueError("Unexpected exploration file inventory")
    if (root / "MODEL_KEYS").read_text() != "".join(key + "\n" for key in keys):
        raise ValueError("Exploration model-key list mismatch")
    pending = [m["key"] for m in manifest["models"] if not m.get("previous_smoke_job_id")]
    if (root / "PENDING_KEYS").read_text() != "".join(key + "\n" for key in pending):
        raise ValueError("Exploration pending-key list mismatch")
    return manifest, config


def package(config_path, models, failures, excluded, output, cache, limit, maximum):
    config, output = read_json(config_path), Path(output)
    output.mkdir(parents=True, exist_ok=True)
    archive_path = output / "small-model-exploration-upload.tar.gz"
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary) / "agent-model-exploration"
        root.mkdir()

        def copy(source, relative):
            target = safe_path(root, relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)

        for name in (*FILES, config["fixtures"]):
            copy(PROJECT_ROOT / name, name)
        copy(config_path, "config/model_exploration.json")
        for model in models:
            base = f"{model['key']}/{model['revision']}"
            for name in model["files"]:
                copy(Path(cache) / base / name, f"tokenizers/{base}/{name}")
        payload = {
            "schema": "small-model-exploration-bundle-v1",
            "models": models,
            "requested_limit": limit,
            "max_parameters": maximum,
            "selection": config["selection"],
            "excluded": excluded,
            "preparation_failures": failures,
            "benchmark_approved": False,
            "files": {
                p.relative_to(root).as_posix(): sha256(p)
                for p in sorted(root.rglob("*"))
                if p.is_file()
            },
        }
        identifier = digest(payload)
        atomic_json(root / "exploration_manifest.json", {**payload, "exploration_id": identifier})
        (root / "EXPLORATION_ID").write_text(identifier + "\n")
        (root / "MODEL_KEYS").write_text("".join(m["key"] + "\n" for m in models))
        (root / "PENDING_KEYS").write_text(
            "".join(m["key"] + "\n" for m in models if not m.get("previous_smoke_job_id"))
        )
        verify(root)
        with (
            archive_path.open("wb") as raw,
            gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed,
        ):
            with tarfile.open(fileobj=compressed, mode="w") as archive:
                for path in sorted(root.rglob("*")):
                    if not path.is_file():
                        continue
                    info = archive.gettarinfo(path, f"{root.name}/{path.relative_to(root)}")
                    info.uid = info.gid = info.mtime = 0
                    info.uname = info.gname = ""
                    info.mode = 0o644
                    with path.open("rb") as stream:
                        archive.addfile(info, stream)
    checksum = sha256(archive_path)
    archive_path.with_suffix(".gz.sha256").write_text(f"{checksum}  {archive_path.name}\n")
    receipt = {
        "exploration_id": identifier,
        "archive": str(archive_path),
        "sha256": checksum,
        "prepared_models": len(models),
        "families": dict(Counter(m["family_group"] for m in models)),
        "new_gpu_checks": sum(not m.get("previous_smoke_job_id") for m in models),
        "preparation_failures": failures,
        "benchmark_approved": False,
    }
    atomic_json(output / "latest_prepared.json", receipt)
    return receipt


def prepare(
    config_path=CONFIG,
    *,
    limit=10,
    max_parameters=None,
    online=False,
    output=PROJECT_ROOT / "data/processed/model_exploration",
    cache=PROJECT_ROOT / "data/raw/model_exploration",
):
    config = read_json(config_path)
    for name in ("transformers", "huggingface-hub", "tokenizers", "jinja2", "safetensors"):
        if importlib.metadata.version(name) != config["runtime_versions"][name]:
            raise ValueError("Use the pinned requirements-evaluation/preflight CPU environment")
    candidates, excluded = select(config, limit, max_parameters)
    models, failures = [], []
    for model in candidates:
        print(f"Checking tokenizer/config: {model['key']}", flush=True)
        try:
            models.append(inspect_model(model, config, cache, online))
        except Exception as error:
            failures.append({"model_key": model["key"], "error_type": type(error).__name__})
    if not models:
        raise ValueError("No model passed preparation; previous prepared pointer is preserved")
    return package(
        config_path,
        models,
        failures,
        excluded,
        output,
        cache,
        limit,
        config["size_bounds"]["max_parameters"] if max_parameters is None else max_parameters,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=CONFIG)
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--max-parameters", type=int)
    parser.add_argument("--online", action="store_true")
    parser.add_argument(
        "--output", type=Path, default=PROJECT_ROOT / "data/processed/model_exploration"
    )
    args = parser.parse_args()
    result = prepare(
        args.config,
        limit=args.limit,
        max_parameters=args.max_parameters,
        online=args.online,
        output=args.output,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
