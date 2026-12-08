"""Expansion contracts: no GPU/network, real sealing/journals/scoring/SQL validators."""

import ast
import hashlib
import json
import os
import subprocess
import sys
import tarfile
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine

from src.catalog.coverage import scored_coverage, source_identity
from src.dashboard.capabilities import dataset_capabilities
from src.evaluation import service, suite_prepare
from src.evaluation.checkpoints import Journal, bind
from src.evaluation.execution_bundle import digest, read_json, read_rows, sha256
from src.evaluation.full_suite_bundle import verify_suite as verify_full
from src.evaluation.registry import DatasetRegistry, ModelCohort
from src.evaluation.result_store import initialize, persist, totals
from src.evaluation.scored_runner import request_binding, run_items
from src.evaluation.suite_bundle import verify_suite
from tests.test_scored_evaluation import FakeBackend

REPO = Path(__file__).resolve().parents[1]


class Tokenizer:
    @classmethod
    def from_pretrained(cls, *args, **kwargs):
        return cls()

    def apply_chat_template(self, messages, **kwargs):
        return json.dumps(messages, sort_keys=True)

    def get_chat_template(self):
        return "fixture-template"

    def __call__(self, text, **kwargs):
        return {"input_ids": list(text.encode())}


@pytest.fixture
def expanded_suite(tmp_path, monkeypatch):
    project = tmp_path / "project"
    bindings = (
        "src/evaluation/service.py",
        "src/evaluation/suite_datasets.py",
        "src/evaluation/adapter.py",
        "src/evaluation/bfcl_scorer.py",
        "src/evaluation/full_suite_collect.py",
    )
    for name in set(suite_prepare.FILES) | set(bindings):
        target = project / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((REPO / name).read_bytes())
    models = []
    for i in range(12):
        model = {
            "key": f"m{i}",
            "model_id": f"test/model{i}",
            "revision": f"{i:040x}",
            "files": {},
            "template_kwargs": {},
            "parameters": 1,
            "chat_template_sha256": hashlib.sha256(b"fixture-template").hexdigest(),
        }
        path = (
            project
            / "data/raw/evaluation_tokenizers"
            / model["key"]
            / model["revision"]
            / "config.json"
        )
        path.parent.mkdir(parents=True)
        path.write_text("{}")
        model["files"] = {"config.json": sha256(path)}
        models.append(model)
    versions = {"transformers": "fixture", "huggingface-hub": "fixture", "tokenizers": "fixture"}
    parent = {
        "models": models,
        "protocol": {
            "generation": {"max_new_tokens": 512, "seed": 42, "max_rendered_input_tokens": 7680},
            "hpc_target": {"observed_preflight_versions": versions},
        },
    }
    (project / "parent").mkdir()
    (project / "parent/manifest.json").write_text(json.dumps(parent))
    config = {
        "sample_seed": 42,
        "examples_per_dataset": 3,
        "parent_frozen": "parent",
        "model_manifests": ["parent/manifest.json"],
        "expected_container_sha256": "c" * 64,
        "interpretation": "Synthetic diagnostic",
        "terms_review": "Synthetic test only",
        "datasets": [
            {
                "key": f"source{i}",
                "repository": f"test/source{i}",
                "revision": "a" * 40,
                "adapter": "toolace",
                "purpose": "training_reference_diagnostic",
                "metric": "exact_reference_call_multiset",
                "license": "Apache-2.0",
                "split": "synthetic",
            }
            for i in range(6)
        ],
    }
    path = project / "config.json"
    path.write_text(json.dumps(config))
    monkeypatch.setattr(suite_prepare, "PROJECT_ROOT", project)
    monkeypatch.setattr(service, "PROJECT_ROOT", project)
    monkeypatch.setattr(suite_prepare, "models_for", lambda cfg: ModelCohort(cfg, project).load())
    monkeypatch.setitem(sys.modules, "transformers", SimpleNamespace(AutoTokenizer=Tokenizer))
    original_version = suite_prepare.importlib.metadata.version
    monkeypatch.setattr(
        suite_prepare.importlib.metadata,
        "version",
        lambda name: versions.get(name) or original_version(name),
    )

    def candidates(spec, *_, **kwargs):
        rows = [
            {
                "id": f"{spec['key']}-{i}",
                "category": "simple_python",
                "input_fingerprint": digest(i),
                "messages": [{"role": "user", "content": f"Add one, test {i}."}],
                "tools": [
                    {
                        "name": "add",
                        "parameters": {
                            "type": "object",
                            "properties": {"a": {"type": "integer"}},
                            "required": ["a"],
                        },
                    }
                ],
                "gold": [{"name": "add", "arguments": {"a": 1}}],
            }
            for i in range(5)
        ]
        return (
            rows,
            Counter(),
            {
                "url": f"https://huggingface.co/datasets/{spec['repository']}/resolve/{spec['revision']}/data.json",
                "sha256": "e" * 64,
            },
        )

    monkeypatch.setattr(suite_prepare, "source_candidates", candidates)
    output = tmp_path / "prepared"
    receipt = suite_prepare.prepare(output, path)
    return project, output, receipt


def returned_archive(prepared, returns, dataset, *, full=False):
    root = prepared / ("agent-full-dataset-evaluation" if full else "agent-five-dataset-evaluation")
    suite, execution, manifest, directory = (verify_full if full else verify_suite)(root, dataset)
    staging = returns / "staging" / dataset
    versions = {
        **manifest["protocol"]["hpc_target"]["observed_preflight_versions"],
        "safetensors": "0.8.0",
        "jinja2": "3.1.6",
    }
    gate = {
        "execution_id": execution["execution_id"],
        "container_sha256": "c" * 64,
        "versions": versions,
        "tokenization_sha256": {m["key"]: m["tokenization_sha256"] for m in manifest["models"]},
    }
    for model in manifest["models"]:
        target = staging / model["key"]
        bind(target / "runtime_gate.json", gate)
        runtime = {
            "container_sha256": "c" * 64,
            "versions": versions,
            "tokenization_sha256": model["tokenization_sha256"],
            "weights_sha256": {**model["files"], "model.safetensors": "f" * 64},
            "gpu": "NVIDIA RTX A6000",
            "dtype": "bfloat16",
            "attention_implementation": "eager",
            "seed_per_item": 42,
            "generation_config": {
                "max_new_tokens": 512,
                "do_sample": False,
                "num_beams": 1,
                "num_return_sequences": 1,
            },
        }
        runtime_hash = bind(target / "runtime.json", runtime)
        journal = Journal(
            target, request_binding(execution, manifest, model, gate), manifest["selected_ids"]
        )
        run_items(
            journal,
            read_rows(directory / f"prompts-{model['key']}.jsonl"),
            FakeBackend(),
            runtime_hash,
            "test",
            time.monotonic() + 1000,
            lambda: False,
        )
    archive = returns / f"suite-{dataset.replace('/', '-')}-{suite['suite_sha256']}.tar.gz"
    label = dataset.split("/")[-1] if full else dataset
    with tarfile.open(archive, "w:gz") as stream:
        for path in sorted(staging.rglob("*.json")):
            stream.add(path, arcname=label + "/" + path.relative_to(staging).as_posix())
    archive.with_name(archive.name + ".sha256").write_text(f"{sha256(archive)}  {archive.name}\n")


def test_twelve_models_six_sources_and_variable_counts_through_collect_store_and_display(
    expanded_suite, tmp_path
):
    _, prepared, receipt = expanded_suite
    assert (receipt["model_count"], receipt["dataset_count"], receipt["planned_generations"]) == (
        12,
        6,
        216,
    )
    root = prepared / "agent-five-dataset-evaluation"
    returns = tmp_path / "returns"
    returns.mkdir()
    database = create_engine("sqlite://")
    initialize(database)
    for dataset in read_json(root / "suite.json")["dataset_keys"]:
        returned_archive(prepared, returns, dataset)
        bundle = service.ResultCollector().collect_dataset(prepared, returns, dataset)
        assert bundle["report"]["complete"] and bundle["report"]["expected_cases"] == 36
        assert all(m["summary"]["accuracy"] == 1 for m in bundle["report"]["models"])
        persist(database, bundle)
        persist(database, bundle)  # Idempotent publication.
    assert totals(database)["evaluation_case_results"] == 216
    with database.connect() as connection:
        edges = scored_coverage(connection, {"evaluation_sources": []})
    assert len(edges) == 72 and {e["dataset_id"] for e in edges} == {
        f"test/source{i}" for i in range(6)
    }
    assert dataset_capabilities("test/source0", measurements=edges[:1]) == ["single_call"]
    database.dispose()


def test_submission_reads_frozen_model_inventory_instead_of_ten(expanded_suite, tmp_path):
    _, prepared, _ = expanded_suite
    root = prepared / "agent-five-dataset-evaluation"
    (root / "gates").mkdir()
    (root / "gates/source0.json").write_text("{}")
    binary = tmp_path / "bin"
    binary.mkdir()
    for name, script in (("squeue", "exit 0"), ("sbatch", 'printf "%s\\n" "$@"')):
        path = binary / name
        path.write_text("#!/bin/bash\n" + script + "\n")
        path.chmod(0o755)
    result = subprocess.run(
        ["bash", str(root / "scripts/hpc/submit_suite.sh"), "source0", "--test-only"],
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, "PATH": str(binary) + os.pathsep + os.environ["PATH"]},
    )
    assert "--array=0-11%1" in result.stdout


def test_full_extension_reuses_pilot_and_collects_dynamic_cohort(
    expanded_suite, tmp_path, monkeypatch
):
    from src.evaluation import full_suite_prepare as builder

    project, pilot, _ = expanded_suite
    for name in set(builder.UPLOAD_FILES) | set(builder.BINDINGS):
        target = project / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((REPO / name).read_bytes())
    monkeypatch.setattr(builder, "PROJECT_ROOT", project)
    monkeypatch.setattr(builder, "models_for", suite_prepare.models_for)
    monkeypatch.setattr(builder, "source_candidates", suite_prepare.source_candidates)
    config = read_json(project / "config.json")
    config.update(chunk_size=2, pilot_prepared=str(pilot))
    config_path = project / "full-config.json"
    config_path.write_text(json.dumps(config))
    prepared = tmp_path / "full"
    receipt = builder.prepare(prepared, config_path)
    assert receipt["new_array_tasks"] == 72
    returns = tmp_path / "full-returns"
    prior_returns = tmp_path / "pilot-returns"
    returns.mkdir()
    prior_returns.mkdir()
    suite = read_json(prepared / "agent-full-dataset-evaluation/suite.json")
    for key in suite["chunk_keys"]:
        returned_archive(prepared, returns, key, full=True)
    for key in suite["dataset_keys"]:
        returned_archive(pilot, prior_returns, key)
        bundle = service.ResultCollector().collect_full(
            prepared, returns, pilot, prior_returns, key
        )
        assert bundle["report"]["complete"]
        assert bundle["report"]["expected_cases"] == 60
        assert all(m["summary"]["accuracy"] == 1 for m in bundle["report"]["models"])


def test_layers_and_registry_reject_implicit_or_incompatible_evaluation():
    for directory in ("dashboard", "catalog", "datasets", "models"):
        for path in (REPO / "src" / directory).glob("*.py"):
            tree = ast.parse(path.read_text())
            entrypoint = next(
                (n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main"),
                None,
            )
            imports = [n for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
            for node in imports:
                # The historical CLI forwards only to its orchestration entry point.
                # All profiling functions and every other domain module stay independent.
                if (
                    path == REPO / "src/datasets/pipeline.py"
                    and entrypoint is not None
                    and node in entrypoint.body
                    and node.module == "src.orchestration.dataset_flow"
                    and [(n.name, n.asname) for n in node.names] == [("pipeline_main", None)]
                ):
                    continue
                assert not (node.module or "").startswith(("prefect", "src.orchestration")), path
    registry = DatasetRegistry()
    with pytest.raises(ValueError, match="Unreviewed"):
        registry.resolve({"key": "unknown"})
    with pytest.raises(ValueError, match="metric"):
        registry.resolve({"key": "new_data", "adapter": "toolace", "metric": "mcq"})
    assert (
        source_identity(
            {
                "repository": "new/data",
                "revision": "a" * 40,
                "units": [{"url": "https://untrusted.invalid/data.json"}],
            },
            {"evaluation_sources": []},
        )
        is None
    )


def test_oversized_pilot_fails_before_creating_a_gpu_bundle(expanded_suite, tmp_path):
    project, _, _ = expanded_suite
    path = project / "config.json"
    config = read_json(path)
    config["examples_per_dataset"] = 10000
    path.write_text(json.dumps(config))
    output = tmp_path / "oversized"
    with pytest.raises(ValueError, match="bounded return capacity"):
        suite_prepare.prepare(output, path)
    assert not output.exists()


@pytest.mark.parametrize("problem", ("overlap", "weights", "missing_parameters"))
def test_bad_model_manifests_fail_before_gpu_preparation(expanded_suite, problem):
    project, _, _ = expanded_suite
    config = read_json(project / "config.json")
    parent = read_json(project / "parent/manifest.json")
    if problem == "overlap":
        config["model_manifests"] *= 2
        config["model_keys"] = ["m0"]
    elif problem == "weights":
        parent["models"][0]["files"]["model.safetensors"] = "a" * 64
    else:
        del parent["models"][0]["parameters"]
    (project / "parent/manifest.json").write_text(json.dumps(parent))
    with pytest.raises(ValueError):
        ModelCohort(config, project).load()
