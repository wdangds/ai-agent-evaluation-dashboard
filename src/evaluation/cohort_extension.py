"""Review returned GPU smoke evidence and extend the existing scored sample offline."""

import argparse
import hashlib
import importlib.metadata
import json
import math
import os
import re
import shlex
import shutil
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

from src.config import PROJECT_ROOT
from src.evaluation.checkpoints import atomic_json
from src.evaluation.collection import extract_archives, plan
from src.evaluation.execution_bundle import digest, package, read_json, read_rows, sha256
from src.evaluation.frozen_bundle import json_lines, json_text, verify_frozen
from src.evaluation.template_rendering import render_chat, rendering_template
from src.models.exploration import verify as verify_exploration

PROTOCOL = PROJECT_ROOT / "config/small_model_evaluation_extension.json"
FROZEN = (
    PROJECT_ROOT
    / "data/processed/evaluation/f729a1acbda4c568b53bf805450a3aeb06ac79c2f3077c944d1495f633caf69c"
)
EXPLORATION = PROJECT_ROOT / "data/processed/model_exploration/upload/agent-model-exploration"
OUTPUT = PROJECT_ROOT / "data/processed/evaluation/small-model-extension"


def check(condition, message):
    if not condition:
        raise ValueError(message)


def verify_return_archives(collection_path, directory):
    """Validate all return checksums, accepting UVA's absolute checksum filenames safely."""
    verified = []
    for execution in read_json(collection_path)["executions"]:
        identifier = execution["execution_id"]
        check(bool(re.fullmatch(r"[0-9a-f]{64}", identifier)), "Invalid return execution ID")
        path = Path(directory) / f"agent-evaluation-results-{identifier}.tar.gz"
        sidecar = path.with_name(path.name + ".sha256")
        check(
            path.is_file() and sidecar.is_file(),
            f"Download both return files for execution {identifier}",
        )
        match = re.fullmatch(r"([0-9a-fA-F]{64})\s+\*?([^\n]+)", sidecar.read_text().strip())
        check(
            bool(match) and PurePosixPath(match[2]).name == path.name,
            "Return checksum filename/format mismatch",
        )
        check(
            path.stat().st_size <= 128 * 1024**2 and sha256(path) == match[1].lower(),
            "Return archive checksum or size mismatch",
        )
        verified.append({"archive": str(path), "sha256": match[1].lower()})
    return {"status": "checksums_verified", "archives": verified, "scores_published": False}


def write_next_steps(output, receipt, collection):
    config_path = receipt["collection_config"]
    output_relative = output.relative_to(PROJECT_ROOT).as_posix()
    command = [
        ".venv/bin/python",
        "-m",
        "src.orchestration.evaluation_flow",
        "--config",
        config_path,
    ]
    for execution in collection["executions"]:
        command += [
            "--archive",
            f"data/raw/hpc_returns/agent-evaluation-results-{execution['execution_id']}.tar.gz",
        ]
    command += ["--target", "none"]
    helper = output / "score_returned_bundle.sh"
    helper.write_text(
        "#!/bin/bash\nset -euo pipefail\n"
        f'evaluation_root="$(cd "$(dirname "${{BASH_SOURCE[0]}}")/{os.path.relpath(PROJECT_ROOT, output)}" && pwd)"\n'
        'cd "$evaluation_root"\n'
        f".venv/bin/python -m src.evaluation.cohort_extension --output {shlex.quote(output_relative)} --verify-returns\n"
        + "exec "
        + shlex.join(command)
        + "\n"
    )
    text = f"""# Prepared scored expansion

New execution: `{receipt["execution_id"]}`. New generations: 1,400.
Existing outcomes reused: 600. Combined collection: 2,000 cases / 10 checkpoints.
No new jobs have been submitted by local preparation; no scores/database were changed.

Upload `small-model-scored-upload.tar.gz` and its `.sha256` file to UVA home using
Open OnDemand. Do not upload the whole project, local credentials or gold files.

Run in the UVA login shell:

```bash
cd "$HOME"
sha256sum -c small-model-scored-upload.tar.gz.sha256
mkdir -p "$HOME/agent-small-model-scored-upload"
tar -xzf small-model-scored-upload.tar.gz -C "$HOME/agent-small-model-scored-upload"
cd "$HOME/agent-small-model-scored-upload/agent-scored-evaluation"
bash scripts/hpc/setup_evaluation.sh
```

Require `cpu_runtime_validated`, then submit once:

```bash
bash scripts/hpc/submit_evaluation.sh --test-only
bash scripts/hpc/submit_evaluation.sh
squeue -u "$USER"
```

Expect seven array entries with a `%1` concurrency limit. A pending array is normal;
do not resubmit while it is queued or running. Once stopped, inspect logs and use
`sacct -j ARRAY_ID --format=JobID,State,ExitCode,Elapsed,MaxRSS`.

When complete, run `bash scripts/hpc/export_evaluation.sh` in the same UVA directory.
Download `agent-evaluation-results-{receipt["execution_id"]}.tar.gz` and `.sha256`
into local `data/raw/hpc_returns/`. Keep the two earlier scored archives there.

Back in the Mac project folder:

```bash
.venv/bin/python -m src.evaluation.cohort_extension --output {output_relative} --verify-returns
bash {output_relative}/score_returned_bundle.sh
```

The helper verifies all three transport checksums and runs one Prefect collection
flow locally with `--target none`. Require **2,000/2,000 captured outcomes** and all
validation gates before publication. Raw outputs and answer keys stay local.

After reviewing the resulting bundle, publish it with:

```bash
.venv/bin/python -m src.orchestration.evaluation_flow \\
  --saved-bundle data/processed/scored_results/COLLECTION_ID/bundle.json --target hosted
```

Replace `COLLECTION_ID` with the ID printed by successful collection. The dashboard
will pick up the publication through its hourly cache check. See
`docs/SMALL_MODEL_EVALUATION.md` for eligibility, date freezing, parameter accounting,
resume rules and interpretation limits. Nanbeige remains deferred; synthetic quality
was not used to remove a candidate.
"""
    (output / "NEXT_STEPS.md").write_text(text)


def validate_smoke(report, model, config, exploration_id, tokenization):
    """Infrastructure and provenance only; answer correctness cannot admit/exclude models."""
    check(
        report.get("report_sha256")
        == digest({k: v for k, v in report.items() if k != "report_sha256"}),
        "Smoke report checksum mismatch",
    )
    check(
        report.get("exploration_id") == exploration_id and report.get("model_key") == model["key"],
        "Smoke source identity mismatch",
    )
    check(
        report.get("status") == "gpu_smoke_pass" and report.get("evaluation_approval") is False,
        "A completed original infrastructure report is required",
    )
    check(
        all(
            report.get(key) == model[key]
            for key in (
                "model_id",
                "revision",
                "reported_parameters",
                "template_kwargs",
                "chat_template_sha256",
            )
        ),
        "Smoke checkpoint/template identity mismatch",
    )
    check(
        report.get("versions") == config["runtime_versions"]
        and report.get("container_sha256") == config["container_sha256"],
        "Smoke container/runtime mismatch",
    )
    check(
        report.get("gpu") == "NVIDIA RTX A6000" and report.get("dtype") == "torch.bfloat16",
        "Smoke hardware/precision mismatch",
    )
    check(report.get("tokenization_sha256") == tokenization, "Smoke tokenization mismatch")
    actual = report["actual_parameters"]
    check(
        type(actual) is int
        and config["size_bounds"]["min_parameters"]
        <= actual
        <= config["size_bounds"]["max_parameters"],
        "Actual parameters outside the small-model cohort",
    )
    check(
        report["parameter_count_matches_reported"] == (actual == model["reported_parameters"]),
        "Parameter-accounting flag mismatch",
    )
    weights = report["weight_files_sha256"]
    check(
        weights.get("config.json") == model["files"]["config.json"]
        and any(n.endswith(".safetensors") for n in weights),
        "Smoke weight/config inventory mismatch",
    )
    check(
        all(
            isinstance(v, str) and len(v) == 64 and all(c in "0123456789abcdef" for c in v)
            for v in weights.values()
        ),
        "Invalid smoke weight hashes",
    )
    generation = report["generation_config"]
    check(
        all(
            generation.get(k) == v
            for k, v in {
                "do_sample": False,
                "num_beams": 1,
                "num_return_sequences": 1,
                "max_new_tokens": 128,
                "max_time": 120,
                "repetition_penalty": 1.0,
                "length_penalty": 1.0,
                "use_cache": True,
            }.items()
        ),
        "Smoke generation configuration mismatch",
    )
    check(
        [t["id"] for t in report["tasks"]] == [p["id"] for p in model["prompts"]],
        "Smoke fixture coverage mismatch",
    )
    for task, prompt in zip(report["tasks"], model["prompts"], strict=True):
        check(
            task["input_tokens"] == prompt["input_tokens"]
            and task["rendered_prompt_sha256"] == prompt["rendered_prompt_sha256"],
            "Smoke input mismatch",
        )
        check(
            isinstance(task["output"], str)
            and type(task["output_tokens"]) is int
            and 0 <= task["output_tokens"] <= 128
            and math.isfinite(task["generation_seconds"])
            and task["generation_seconds"] >= 0,
            "Invalid captured smoke outcome",
        )
        check(
            task["finish_reason"] in {"eos", "timeout", "output_cap"}, "Invalid smoke finish reason"
        )
    return report


def read_smoke_archive(archive, manifest, config, protocol, token_hashes):
    check(
        sha256(archive) == protocol["expected_exploration_archive_sha256"],
        "Exploration archive checksum mismatch",
    )
    expected = {m["key"]: m for m in manifest["models"] if not m.get("previous_smoke_job_id")}
    reports = {}
    with tempfile.TemporaryDirectory() as temporary:
        extract_archives([archive], temporary, {manifest["exploration_id"]: list(expected)})
        root = Path(temporary) / manifest["exploration_id"]
        check(
            {p.name for p in root.iterdir() if p.is_dir()} == set(expected),
            "Exploration return inventory mismatch",
        )
        for key, model in expected.items():
            attempts = sorted((root / key).glob("attempt-*.json"))
            check(
                1 <= len(attempts) <= 3
                and [p.name for p in attempts]
                == [f"attempt-{i}.json" for i in range(1, len(attempts) + 1)],
                "Non-contiguous or excessive exploration attempts",
            )
            records = [read_json(path) for path in attempts]
            for row in records:
                check(
                    row.get("report_sha256")
                    == digest({k: v for k, v in row.items() if k != "report_sha256"})
                    and row.get("exploration_id") == manifest["exploration_id"]
                    and row.get("model_key") == key,
                    "Exploration attempt provenance mismatch",
                )
                check(
                    row.get("status") in {"started", "infrastructure_error", "gpu_smoke_pass"},
                    "Unknown exploration attempt status",
                )
            successes = [r for r in records if r["status"] == "gpu_smoke_pass"]
            check(
                len(successes) == 1 and successes[0] == records[-1],
                "No unique final GPU smoke success",
            )
            reports[key] = validate_smoke(
                records[-1], model, config, manifest["exploration_id"], token_hashes[key]
            )
    return reports


def render_sample(items, tokenizer, model, generation):
    from src.evaluation.adapter import messages_for

    prompts, hashes = [], []
    for item in items:
        text = render_chat(tokenizer, messages_for(item), model)
        ids = tokenizer(text, add_special_tokens=False)["input_ids"]
        check(
            0 < len(ids) <= generation["max_rendered_input_tokens"]
            and len(ids) + generation["max_new_tokens"] <= generation["context_tokens"],
            "A checkpoint cannot fit all frozen cases; do not resample",
        )
        prompts.append(
            {
                "id": item["id"],
                "rendered_prompt": text,
                "input_tokens": len(ids),
                "rendered_prompt_sha256": hashlib.sha256(text.encode()).hexdigest(),
            }
        )
        hashes.append({"id": item["id"], "token_ids_sha256": digest(ids)})
    return prompts, digest(hashes)


def replay_synthetic(root, config, model):
    from transformers import AutoTokenizer

    from src.evaluation.preflight import messages_for

    tokenizer = AutoTokenizer.from_pretrained(
        Path(root) / "tokenizers" / model["key"] / model["revision"],
        local_files_only=True,
        trust_remote_code=False,
    )
    check(
        hashlib.sha256(tokenizer.get_chat_template().encode()).hexdigest()
        == model["chat_template_sha256"],
        "Official template hash mismatch",
    )
    fixtures = read_json(Path(root) / config["fixtures"])["tasks"]
    check(
        [t["id"] for t in fixtures] == [p["id"] for p in model["prompts"]],
        "Synthetic input IDs mismatch",
    )
    hashes = []
    for task, prompt in zip(fixtures, model["prompts"], strict=True):
        text = render_chat(tokenizer, messages_for(task), model)
        ids = tokenizer(text, add_special_tokens=False)["input_ids"]
        check(
            text == prompt["rendered_prompt"] and len(ids) == prompt["input_tokens"],
            "Frozen synthetic replay mismatch",
        )
        hashes.append(digest(ids))
    return tokenizer, digest(hashes)


def review_model(model, report, root, config, rule, items, generation):
    from huggingface_hub import ModelCard
    from transformers import AutoConfig

    from src.datasets.artifacts import ArtifactCache

    path = Path(root) / "tokenizers" / model["key"] / model["revision"]
    card = (path / "README.md").read_text()
    license_value = ModelCard(card).data.to_dict().get("license")
    check(
        license_value == rule["license"] == model["license_declared"]
        and license_value in {"apache-2.0", "mit"},
        "Publisher license declaration needs review",
    )
    if rule["mode"] == "documented_switch":
        check(
            rule["card_evidence"] in card
            and rule["template_kwargs"] == model["template_kwargs"]
            and model["template_kwargs"].get("enable_thinking") is False,
            "Documented non-thinking switch mismatch",
        )
    else:
        check(
            rule["mode"] == "ordinary_instruction_chat" and not model["template_kwargs"],
            "Unreviewed inference mode",
        )
    metadata_cache = ArtifactCache(
        PROJECT_ROOT / "data/raw/model_exploration/metadata", offline=True
    )
    metadata_path, _ = metadata_cache.get(model["metadata_url"], expected=model["metadata_sha256"])
    metadata, raw = read_json(metadata_path), read_json(path / "config.json")
    inventory = {r["rfilename"] for r in metadata["siblings"]}
    check(
        metadata["sha"] == model["revision"]
        and not metadata.get("private")
        and metadata.get("gated") in (None, False),
        "Pinned public access evidence mismatch",
    )
    check(
        raw["model_type"] in config["allowed_model_types"]
        and not any(
            raw.get(k)
            for k in (
                "quantization_config",
                "vision_config",
                "audio_config",
                "num_experts",
                "num_local_experts",
                "num_experts_per_tok",
            )
        )
        and raw["max_position_embeddings"] >= generation["context_tokens"],
        "Architecture/context review failed",
    )
    check(
        bool({"model.safetensors", "model.safetensors.index.json"} & inventory),
        "A complete safetensors checkpoint is required",
    )
    native = AutoConfig.from_pretrained(path, local_files_only=True, trust_remote_code=False)
    check(
        native.__class__.__module__.startswith("transformers.models."),
        "Native configuration support is required",
    )
    check(
        all(not name.endswith((".safetensors", ".bin", ".py")) for name in model["files"]),
        "Only tokenizer and metadata assets may enter this preparation",
    )
    tokenizer, synthetic_hash = replay_synthetic(root, config, model)
    check(synthetic_hash == report["tokenization_sha256"], "Synthetic token replay mismatch")
    parameter_review = "reported_and_loaded_counts_agree"
    if report["actual_parameters"] != model["reported_parameters"]:
        check(
            raw.get("tie_word_embeddings") is True
            and model["reported_parameters"] - report["actual_parameters"]
            == raw["vocab_size"] * raw["hidden_size"],
            "Unresolved parameter-count discrepancy",
        )
        parameter_review = "difference_equals_one_tied_embedding_matrix; actual_unique_count_used_and_both_counts_retained"
    prompts, tokenization = render_sample(items, tokenizer, model, generation)
    reviewed = {
        **{
            key: model[key]
            for key in (
                "key",
                "model_id",
                "revision",
                "family_group",
                "template_kwargs",
                "chat_template_sha256",
                "files",
                "metadata_url",
                "metadata_sha256",
                "max_position_embeddings",
            )
        },
        "parameters": report["actual_parameters"],
        "reported_parameters": model["reported_parameters"],
        "parameter_review": parameter_review,
        "license_declared": license_value,
        "license_source": model["source_card"],
        "access": "public_ungated_at_pinned_metadata_capture",
        "native_config_class": model["native_config_class"],
        "tokenization_sha256": tokenization,
        "max_input_tokens": max(p["input_tokens"] for p in prompts),
        "expected_weight_files_sha256": report["weight_files_sha256"],
        "smoke_report_sha256": report["report_sha256"],
        "reasoning_mode_review": rule,
        "rendering_template_sha256": hashlib.sha256(
            rendering_template(tokenizer, model).encode()
        ).hexdigest(),
        **({"render_clock": model["render_clock"]} if model.get("render_clock") else {}),
    }
    return reviewed, prompts


def prepare(
    frozen=FROZEN, exploration=EXPLORATION, archive=None, output=OUTPUT, protocol_path=PROTOCOL
):
    frozen, exploration, output = Path(frozen), Path(exploration), Path(output).resolve()
    verify_frozen(frozen)
    parent, protocol = read_json(frozen / "manifest.json"), read_json(protocol_path)
    source, config = verify_exploration(exploration)
    check(
        source["exploration_id"] == protocol["expected_exploration_id"]
        and parent["freeze_id"] == protocol["parent_freeze_id"]
        and parent["protocol"]["protocol_id"] == protocol["parent_protocol_id"],
        "Wrong parent freeze or exploration",
    )
    versions = {
        name: config["runtime_versions"][name]
        for name in ("transformers", "huggingface-hub", "tokenizers", "safetensors", "jinja2")
    }
    check(
        all(importlib.metadata.version(k) == v for k, v in versions.items()),
        "Use the isolated pinned evaluation CPU environment",
    )
    archive = (
        Path(archive)
        if archive
        else PROJECT_ROOT
        / "data/raw/hpc_returns"
        / f"model-exploration-results-{source['exploration_id']}.tar.gz"
    )
    expected = {m["key"]: m for m in source["models"] if not m.get("previous_smoke_job_id")}
    clock = protocol["template_clock"]
    check(
        clock["date"] == parent["protocol"]["defined_on"],
        "Template clock must use the parent preparation date",
    )
    expected[clock["model_key"]] = {
        **expected[clock["model_key"]],
        "render_clock": {key: clock[key] for key in ("date", "format")},
    }
    keys = protocol["model_keys"]
    check(
        set(expected) == set(keys) | {d["model_key"] for d in protocol["deferred"]}
        and len(keys) == len(set(keys))
        and set(keys) == set(protocol["admission_review"]),
        "Candidate decisions must partition the returned cohort",
    )
    tokens = {k: replay_synthetic(exploration, config, m)[1] for k, m in expected.items()}
    reports = read_smoke_archive(archive, source, config, protocol, tokens)
    items = read_rows(frozen / "items.jsonl")
    models, artifacts = [], {}
    for key in keys:
        print(f"Checking frozen sample and source evidence: {key}", flush=True)
        model, prompts = review_model(
            expected[key],
            reports[key],
            exploration,
            config,
            protocol["admission_review"][key],
            items,
            parent["protocol"]["generation"],
        )
        models.append(model)
        artifacts[f"prompts-{key}.jsonl"] = json_lines(prompts)
        # Copy existing hashed metadata only. Do not alter previous tokenizers or weights.
        for name, expected_hash in model["files"].items():
            source_path = exploration / "tokenizers" / key / model["revision"] / name
            target = (
                PROJECT_ROOT / "data/raw/evaluation_tokenizers" / key / model["revision"] / name
            )
            check(
                not target.exists() or sha256(target) == expected_hash,
                "Refusing to replace an existing tokenizer asset",
            )
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                shutil.copyfile(source_path, target)
    payload = {
        "schema": "agent-evaluation-cohort-extension-v1",
        "protocol": protocol,
        "protocol_sha256": sha256(protocol_path),
        "parent_freeze_id": parent["freeze_id"],
        "selected_ids_sha256": digest(parent["selected_ids"]),
        "generation_sha256": digest(parent["protocol"]["generation"]),
        "selected_examples": len(items),
        "models": models,
        "exploration_id": source["exploration_id"],
        "exploration_manifest_sha256": sha256(exploration / "exploration_manifest.json"),
        "exploration_archive_sha256": sha256(archive),
        "deferred": protocol["deferred"],
        "prompts_sha256": {
            key: hashlib.sha256(artifacts[f"prompts-{key}.jsonl"].encode()).hexdigest()
            for key in keys
        },
        "preparation_versions": versions,
        "model_generations_performed": 0,
        "evidence_limit": "Checksums verify returned artifact integrity and consistency, not independent authentication of the remote execution.",
    }
    extension_id = digest(payload)
    destination = output / "extensions" / extension_id
    destination.mkdir(parents=True, exist_ok=True)
    for name, content in {
        "manifest.json": json_text({**payload, "extension_id": extension_id}),
        **artifacts,
    }.items():
        target = destination / name
        check(
            not target.exists() or target.read_text() == content,
            "Refusing to overwrite an immutable cohort extension",
        )
        target.write_text(content)
    receipt = package(frozen, output / "small-model-scored-upload.tar.gz", extension=destination)
    upload = output / "executions" / receipt["execution_id"]
    root = upload / "agent-scored-evaluation"
    if root.exists():
        check(
            (root / "EXECUTION_ID").read_text().strip() == receipt["execution_id"],
            "A different upload root already exists; use a new output directory",
        )
    else:
        with tarfile.open(receipt["archive"]) as stream:
            stream.extractall(upload, filter="data")
    collection = read_json(PROJECT_ROOT / protocol["reuse_collection_config"])
    collection["cohort_id"] = "ten-checkpoint-bfcl-exploratory-expansion-v1"
    collection["expected_model_keys"] += keys
    collection["executions"].append(
        {
            "execution_id": receipt["execution_id"],
            "execution_root": root.relative_to(PROJECT_ROOT).as_posix(),
            "model_keys": keys,
            "slurm_array_job_id": None,
        }
    )
    collection["job_observation"] = (
        "Original three scored checkpoints completed and are reused. Added-model archive prepared locally; no new UVA job has been submitted by this command."
    )
    collection_path = output / "collection.json"
    atomic_json(collection_path, collection)
    planned = plan(collection_path)
    result = {
        **receipt,
        "extension_id": extension_id,
        "new_model_keys": keys,
        "new_generations": len(keys) * len(items),
        "reused_scored_generations": 600,
        "combined_expected_cases": planned["planned_cases"],
        "max_input_tokens": {m["key"]: m["max_input_tokens"] for m in models},
        "collection_config": collection_path.relative_to(PROJECT_ROOT).as_posix(),
        "deferred": protocol["deferred"],
        "model_generations_performed": 0,
        "jobs_submitted": 0,
        "database_writes": 0,
    }
    atomic_json(output / "prepared.json", result)
    write_next_steps(output, result, collection)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frozen", type=Path, default=FROZEN)
    parser.add_argument("--exploration", type=Path, default=EXPLORATION)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument(
        "--verify-returns",
        action="store_true",
        help="Check the three returned scored archives; no scoring or database writes",
    )
    parser.add_argument("--returns", type=Path, default=PROJECT_ROOT / "data/raw/hpc_returns")
    args = parser.parse_args()
    try:
        result = (
            verify_return_archives(args.output / "collection.json", args.returns)
            if args.verify_returns
            else prepare(args.frozen, args.exploration, args.archive, args.output)
        )
        print(json.dumps(result, indent=2))
    except Exception as error:
        parser.exit(1, f"Scored expansion preparation failed ({type(error).__name__}): {error}\n")


if __name__ == "__main__":
    main()
