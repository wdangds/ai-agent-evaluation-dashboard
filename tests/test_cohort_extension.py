"""Synthetic expansion tests: old freezes, added models, clock stability and collection."""

import hashlib
import json
import os
import shutil
import subprocess
import tarfile
from copy import deepcopy
from datetime import date

import pytest
from jinja2 import Environment

from src.config import PROJECT_ROOT
from src.evaluation.cohort_extension import validate_smoke, verify_return_archives
from src.evaluation.collection import collect, plan
from src.evaluation.execution_bundle import (
    COHORT_FILES,
    COHORT_SCHEMA,
    digest,
    execution_models,
    package,
    read_json,
    read_rows,
    sha256,
    verify_cohort_extension,
    verify_execution,
)
from src.evaluation.template_rendering import render_chat, rendering_template
from tests.test_result_collection import generate
from tests.test_scored_evaluation import bundled as bundled


@pytest.fixture
def added(bundled, tmp_path):
    original, frozen, _, _ = bundled
    project = tmp_path / "project"
    for name in COHORT_FILES:
        target = project / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(PROJECT_ROOT / name, target)
    parent = read_json(frozen / "manifest.json")
    protocol = {
        "parent_freeze_id": parent["freeze_id"],
        "parent_protocol_id": parent["protocol"]["protocol_id"],
        "expected_exploration_id": "a" * 64,
        "expected_exploration_archive_sha256": "b" * 64,
        "expected_container_sha256": "c" * 64,
        "model_keys": ["added_one", "added_two"],
        "admission_review": {k: {"license": "apache-2.0"} for k in ("added_one", "added_two")},
        "deferred": [{"model_key": "deferred_reasoner"}],
    }
    protocol_path = project / "config/small_model_evaluation_extension.json"
    protocol_path.write_text(json.dumps(protocol))
    extension = tmp_path / "extension"
    extension.mkdir()
    models, prompt_hashes = [], {}
    for key in protocol["model_keys"]:
        model = deepcopy(parent["models"][0])
        model.update(
            key=key,
            model_id=f"synthetic/{key}",
            parameters=1_000_000_000,
            max_position_embeddings=8192,
            license_declared="apache-2.0",
            tokenization_sha256="f" * 64,
            expected_weight_files_sha256={
                "config.json": model["files"]["config.json"],
                "model.safetensors": "a" * 64,
            },
        )
        models.append(model)
        destination = project / "data/raw/evaluation_tokenizers" / key / model["revision"]
        destination.mkdir(parents=True)
        shutil.copyfile(
            project / "data/raw/evaluation_tokenizers/smollm2" / model["revision"] / "config.json",
            destination / "config.json",
        )
        target = extension / f"prompts-{key}.jsonl"
        shutil.copyfile(frozen / "prompts-smollm2.jsonl", target)
        prompt_hashes[key] = sha256(target)
    payload = {
        "schema": "agent-evaluation-cohort-extension-v1",
        "protocol": protocol,
        "protocol_sha256": sha256(protocol_path),
        "parent_freeze_id": parent["freeze_id"],
        "selected_ids_sha256": digest(parent["selected_ids"]),
        "generation_sha256": digest(parent["protocol"]["generation"]),
        "selected_examples": len(parent["selected_ids"]),
        "models": models,
        "exploration_id": "a" * 64,
        "exploration_archive_sha256": "b" * 64,
        "prompts_sha256": prompt_hashes,
    }
    manifest = {**payload, "extension_id": digest(payload)}
    (extension / "manifest.json").write_text(json.dumps(manifest))
    archive = tmp_path / "expanded.tar.gz"
    receipt = package(frozen, archive, project, extension)
    unpack = tmp_path / "expanded"
    with tarfile.open(archive) as stream:
        assert all("gold.jsonl" not in n and ".env" not in n for n in stream.getnames())
        stream.extractall(unpack, filter="data")
    return unpack / "agent-scored-evaluation", original, frozen, extension, project, receipt


def test_multiple_added_models_preserve_parent_and_package_deterministically(added, tmp_path):
    root, original, frozen, extension, project, receipt = added
    execution, parent, _ = verify_execution(root)
    assert execution["schema"] == COHORT_SCHEMA
    assert [m["key"] for m in execution_models(execution, parent, root)] == [
        "added_one",
        "added_two",
    ]
    assert (root / "MODEL_KEYS").read_text() == "added_one\nadded_two\n"
    assert read_rows(root / execution["evaluation_directory"] / "items.jsonl") == read_rows(
        frozen / "items.jsonl"
    )
    assert verify_execution(original)[0]["execution_id"] != execution["execution_id"]
    replay = package(frozen, tmp_path / "again.tar.gz", project, extension)
    assert replay["sha256"] == receipt["sha256"]
    (root / "MODEL_KEYS").write_text("added_one\ndeferred_reasoner\n")
    with pytest.raises(ValueError, match="integrity"):
        verify_execution(root)


@pytest.mark.parametrize("mutation", ["generation", "selected_ids", "duplicate", "deferred"])
def test_changed_sample_rules_or_unapproved_models_are_rejected(added, mutation):
    _, _, frozen, extension, project, _ = added
    value = read_json(extension / "manifest.json")
    if mutation == "generation":
        value["generation_sha256"] = "0" * 64
    if mutation == "selected_ids":
        value["selected_ids_sha256"] = "0" * 64
    if mutation == "duplicate":
        value["models"][1] = value["models"][0]
    if mutation == "deferred":
        value["models"][1]["key"] = "deferred_reasoner"
    value["extension_id"] = digest({k: v for k, v in value.items() if k != "extension_id"})
    with pytest.raises(ValueError, match="binding"):
        verify_cohort_extension(
            value,
            read_json(frozen / "manifest.json"),
            extension,
            project / "config/small_model_evaluation_extension.json",
        )


def test_original_and_added_results_collect_together_without_rerunning_original(added, tmp_path):
    root, original, frozen, _, _, _ = added
    entries = []
    results = tmp_path / "returns"
    for source in (original, root):
        execution, parent, _ = verify_execution(source)
        keys = [m["key"] for m in execution_models(execution, parent, source)]
        entries.append(
            {
                "execution_id": execution["execution_id"],
                "execution_root": str(source),
                "model_keys": keys,
            }
        )
        for key in keys:
            generate(source, results, key)
    config = {
        "cohort_id": "synthetic-expanded",
        "freeze_id": parent["freeze_id"],
        "frozen_directory": str(frozen),
        "expected_model_keys": ["smollm2", "granite33", "added_one", "added_two"],
        "executions": entries,
    }
    path = tmp_path / "collection.json"
    path.write_text(json.dumps(config))
    assert plan(path)["planned_cases"] == 800
    output = collect(path, results=results)
    assert output["report"]["complete"] and output["report"]["captured_cases"] == 800
    assert len(output["report"]["models"]) == 4
    assert all(m["summary"]["accuracy"] == 1 for m in output["report"]["models"])
    assert {"model_key", "item_id"} <= output["cases"][0].keys()
    assert "gold" not in output["cases"][0] and "output" not in output["cases"][0]


def test_submission_accepts_exact_added_cohort_but_rejects_unknown_or_duplicate_keys(
    added, tmp_path
):
    root = added[0]
    (root / "runtime_gate.json").write_text("{}")
    scheduler = tmp_path / "sbatch"
    scheduler.write_text('#!/bin/bash\nprintf "%s\\n" "$@"\n')
    scheduler.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"}
    helper = root / "scripts/hpc/submit_evaluation.sh"
    ready = subprocess.run(
        ["bash", str(helper), "--test-only"], env=env, text=True, capture_output=True, check=True
    )
    assert "--array=0-1%1" in ready.stdout.splitlines()
    assert ready.stdout.splitlines()[-2:] == ["added_one", "added_two"]
    for keys in (["smollm2"], ["deferred_reasoner"], ["added_one", "added_one"], ["../outside"]):
        rejected = subprocess.run(
            ["bash", str(helper), "--test-only", *keys], env=env, text=True, capture_output=True
        )
        assert rejected.returncode == 2 and not rejected.stdout


def test_frozen_clock_is_stable_across_days_without_modifying_official_template():
    class Tokenizer:
        template = '{{ strftime_now("%d %B %Y") }} {{ messages[0].content }}'
        today = date(2035, 1, 1)

        def get_chat_template(self):
            return self.template

        def apply_chat_template(self, messages, chat_template, **kwargs):
            return (
                Environment()
                .from_string(chat_template)
                .render(messages=messages, strftime_now=lambda f: self.today.strftime(f))
            )

    tokenizer = Tokenizer()
    model = {"template_kwargs": {}, "render_clock": {"date": "2026-12-04", "format": "%d %B %Y"}}
    fixed = rendering_template(tokenizer, model)
    model["rendering_template_sha256"] = hashlib.sha256(fixed.encode()).hexdigest()
    first = render_chat(tokenizer, [{"content": "unchanged task"}], model)
    tokenizer.today = date(2040, 2, 2)
    assert (
        render_chat(tokenizer, [{"content": "unchanged task"}], model)
        == first
        == "04 December 2026 unchanged task"
    )
    assert "strftime_now" in tokenizer.get_chat_template()
    with pytest.raises(ValueError, match="explicit reviewed clock"):
        rendering_template(tokenizer, {"template_kwargs": {}})
    model["render_clock"]["date"] = "2026-12-05"
    with pytest.raises(ValueError, match="changed"):
        rendering_template(tokenizer, model)


def test_full_sample_tokenization_is_a_cpu_runtime_gate(added, monkeypatch):
    from src.evaluation import gpu_backend

    root = added[0]
    execution, parent, directory = verify_execution(root)
    monkeypatch.setattr(gpu_backend, "versions", lambda _: {"synthetic": "runtime"})
    monkeypatch.setattr(gpu_backend, "sha256", lambda _: "c" * 64)
    monkeypatch.setattr(gpu_backend, "tokenizer_inputs", lambda *args: (None, None, "f" * 64))
    gate = gpu_backend.validate_runtime(
        root, execution, parent, directory, parent["protocol"]["hpc_target"]["container"]
    )
    assert gate["tokenization_sha256"] == {"added_one": "f" * 64, "added_two": "f" * 64}
    monkeypatch.setattr(gpu_backend, "tokenizer_inputs", lambda *args: (None, None, "e" * 64))
    with pytest.raises(ValueError, match="Full-sample tokenization"):
        gpu_backend.validate_runtime(
            root, execution, parent, directory, parent["protocol"]["hpc_target"]["container"]
        )


def test_transport_check_accepts_uva_filename_but_rejects_corruption(tmp_path):
    identifier = "a" * 64
    archive = tmp_path / f"agent-evaluation-results-{identifier}.tar.gz"
    archive.write_bytes(b"synthetic compressed bytes; checksum test only")
    sidecar = archive.with_name(archive.name + ".sha256")
    sidecar.write_text(f"{sha256(archive)}  /sfs/home/example/{archive.name}\n")
    config = tmp_path / "collection.json"
    config.write_text(json.dumps({"executions": [{"execution_id": identifier}]}))
    assert verify_return_archives(config, tmp_path)["status"] == "checksums_verified"
    archive.write_bytes(b"changed during transport")
    with pytest.raises(ValueError, match="checksum or size"):
        verify_return_archives(config, tmp_path)


def test_smoke_answer_correctness_cannot_filter_admission():
    model = {
        "key": "synthetic",
        "model_id": "example/model",
        "revision": "a" * 40,
        "reported_parameters": 1_000_000_000,
        "template_kwargs": {},
        "chat_template_sha256": "b" * 64,
        "files": {"config.json": "c" * 64},
        "prompts": [{"id": "dev", "input_tokens": 3, "rendered_prompt_sha256": "d" * 64}],
    }
    config = {
        "runtime_versions": {"synthetic": "runtime"},
        "container_sha256": "e" * 64,
        "size_bounds": {"min_parameters": 500_000_000, "max_parameters": 4_000_000_000},
    }
    report = {
        **{
            k: model[k]
            for k in (
                "model_id",
                "revision",
                "reported_parameters",
                "template_kwargs",
                "chat_template_sha256",
            )
        },
        "exploration_id": "f" * 64,
        "model_key": "synthetic",
        "status": "gpu_smoke_pass",
        "evaluation_approval": False,
        "versions": config["runtime_versions"],
        "container_sha256": config["container_sha256"],
        "gpu": "NVIDIA RTX A6000",
        "dtype": "torch.bfloat16",
        "tokenization_sha256": "0" * 64,
        "actual_parameters": 1_000_000_000,
        "parameter_count_matches_reported": True,
        "weight_files_sha256": {"config.json": "c" * 64, "model.safetensors": "1" * 64},
        "generation_config": {
            "do_sample": False,
            "num_beams": 1,
            "num_return_sequences": 1,
            "max_new_tokens": 128,
            "max_time": 120,
            "repetition_penalty": 1.0,
            "length_penalty": 1.0,
            "use_cache": True,
        },
        "tasks": [
            {
                **model["prompts"][0],
                "output": "invalid JSON and an incorrect answer",
                "strict_format_parseable": False,
                "output_tokens": 8,
                "generation_seconds": 0.1,
                "finish_reason": "eos",
            }
        ],
    }
    report["report_sha256"] = digest(report)
    assert validate_smoke(report, model, config, "f" * 64, "0" * 64) is report
    report["container_sha256"] = "wrong"
    report["report_sha256"] = digest({k: v for k, v in report.items() if k != "report_sha256"})
    with pytest.raises(ValueError, match="container/runtime mismatch"):
        validate_smoke(report, model, config, "f" * 64, "0" * 64)
