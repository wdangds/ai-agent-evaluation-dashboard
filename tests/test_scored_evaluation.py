"""Offline execution tests use synthetic prompts/results, never benchmark generations."""

import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from src.config import PROJECT_ROOT
from src.evaluation.checkpoints import Journal, bind, exclusive, read_record
from src.evaluation.execution_bundle import (
    EXTENSION_FILES,
    EXTENSION_SCHEMA,
    RUNNER_FILES,
    digest,
    execution_models,
    package,
    read_json,
    read_rows,
    safe_path,
    sha256,
    verify_execution,
)
from src.evaluation.frozen_bundle import json_lines, json_text, write_frozen
from src.evaluation.gpu_backend import Backend
from src.evaluation.score_results import score
from src.evaluation.scored_runner import request_binding, run_items


@pytest.fixture
def bundled(tmp_path):
    project = tmp_path / "project"
    for name in (*RUNNER_FILES, "src/evaluation/adapter.py", "config/pilot_evaluation.json"):
        target = project / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(PROJECT_ROOT / name, target)
    protocol = read_json(project / "config/pilot_evaluation.json")
    items, gold, prompts = [], [], []
    for category in protocol["categories"]:
        for index in range(50):
            item_id = f"{category}_{index}"
            items.append(
                {
                    "id": item_id,
                    "category": category,
                    "input_fingerprint": digest(item_id),
                    "messages": [{"role": "user", "content": f"Synthetic {item_id}"}],
                    "tools": [
                        {
                            "name": "add",
                            "parameters": {
                                "type": "dict",
                                "properties": {"a": {"type": "integer"}},
                                "required": ["a"],
                            },
                        }
                    ],
                }
            )
            gold.append(
                {
                    "id": item_id,
                    "category": category,
                    "gold": [] if category == "irrelevance" else [{"add": {"a": [1]}}],
                }
            )
            import hashlib

            text = f"Synthetic prompt {item_id}"
            prompts.append(
                {
                    "id": item_id,
                    "input_tokens": 4,
                    "rendered_prompt": text,
                    "rendered_prompt_sha256": hashlib.sha256(text.encode()).hexdigest(),
                }
            )
    models = []
    for key in ("smollm2", "granite33"):
        tokenizer = project / "data/raw/evaluation_tokenizers" / key / ("a" * 40)
        tokenizer.mkdir(parents=True)
        (tokenizer / "config.json").write_text("{}")
        models.append(
            {
                "key": key,
                "model_id": f"synthetic/{key}",
                "revision": "a" * 40,
                "files": {"config.json": sha256(tokenizer / "config.json")},
            }
        )
    artifacts = {
        "items.jsonl": json_lines(items),
        "gold.jsonl": json_lines(gold),
        "exclusions.jsonl": "",
        "scorer_validation.json": json_text({"status": "passed"}),
        "preparation_report.json": "{}\n",
        **{f"prompts-{m['key']}.jsonl": json_lines(prompts) for m in models},
    }
    payload = {
        "protocol": protocol,
        "models": models,
        "selected_ids": [r["id"] for r in items],
        "protocol_sha256": sha256(project / "config/pilot_evaluation.json"),
        "bindings": {"src/evaluation/adapter.py": sha256(project / "src/evaluation/adapter.py")},
        "configuration_bindings": {},
        "selection": {"selected_by_category": {c: 50 for c in protocol["categories"]}},
    }
    frozen = write_frozen(tmp_path / "frozen", payload, artifacts)
    archive = tmp_path / "upload.tar.gz"
    receipt = package(frozen, archive, project)
    with tarfile.open(archive) as stream:
        names = stream.getnames()
        assert all("gold.jsonl" not in name and ".env" not in name for name in names)
        stream.extractall(tmp_path / "unpacked", filter="data")
    root = tmp_path / "unpacked/agent-scored-evaluation"
    return root, frozen, receipt, archive


def test_bundle_identity_determinism_and_tamper(bundled, tmp_path):
    root, frozen, receipt, archive = bundled
    execution, manifest, _ = verify_execution(root)
    assert execution["execution_id"] == receipt["execution_id"]
    assert len(manifest["selected_ids"]) * 2 == 400
    replay = package(frozen, tmp_path / "replay.tar.gz", tmp_path / "project")
    assert replay["sha256"] == sha256(archive)
    (root / "src/evaluation/adapter.py").write_text("tampered")
    with pytest.raises(ValueError, match="integrity"):
        verify_execution(root)


@pytest.mark.parametrize("name", ["../secret", "/tmp/secret", "a/../../secret", "./a"])
def test_bundle_paths_are_confined(tmp_path, name):
    with pytest.raises(ValueError, match="path"):
        safe_path(tmp_path, name)


class FakeBackend:
    def __init__(self, state="completed", fail=False):
        self.calls = []
        self.state = state
        self.fail = fail

    def generate(self, prompt):
        self.calls.append(prompt["id"])
        if self.fail:
            raise RuntimeError("simulated infrastructure failure")
        output = (
            '{"calls":[]}'
            if prompt["id"].startswith("irrelevance")
            else ('{"calls":[{"name":"add","arguments":{"a":1}}]}')
        )
        return {
            "state": self.state,
            "output": output,
            "output_tokens": 1,
            "output_token_ids": [1],
            "generation_seconds": 0.01,
            "input_tokens": prompt["input_tokens"],
            "rendered_prompt_sha256": prompt["rendered_prompt_sha256"],
        }


@pytest.mark.parametrize("state", ["completed", "timeout", "truncated"])
def test_resume_never_regenerates_captured_outputs(tmp_path, state):
    request = {"synthetic": True}
    journal = Journal(tmp_path, request, ["case"])
    backend = FakeBackend(state)
    prompts = [{"id": "case", "input_tokens": 4, "rendered_prompt_sha256": "f" * 64}]
    result = run_items(
        journal, prompts, backend, "runtime", "job1", time.monotonic() + 1000, lambda: False
    )
    assert result["status"] == "complete"
    resumed = Journal(tmp_path, request, ["case"])
    run_items(resumed, prompts, backend, "runtime", "job2", time.monotonic() + 1000, lambda: False)
    assert backend.calls == ["case"]


def test_interruption_and_bounded_infrastructure_retries(tmp_path):
    journal = Journal(tmp_path, {"synthetic": True}, ["case"])
    journal.start("case", "runtime", "killed_job")
    journal = Journal(tmp_path, {"synthetic": True}, ["case"])
    journal.recover()
    assert journal.records["case"]["attempts"][0]["error_type"] == "interrupted_worker"
    prompts = [{"id": "case"}]
    for _ in range(2):
        with pytest.raises(RuntimeError, match="simulated"):
            run_items(
                journal,
                prompts,
                FakeBackend(fail=True),
                "runtime",
                "job",
                time.monotonic() + 1000,
                lambda: False,
            )
    with pytest.raises(ValueError, match="retry limit"):
        journal.start("case", "runtime", "fourth_job")
    assert journal.summary()["status"] == "incomplete"
    assert len(journal.records["case"]["attempts"]) == 3


def test_locks_binding_and_checksum_fail_closed(tmp_path):
    with exclusive(tmp_path):
        with pytest.raises(ValueError, match="Another runner"):
            with exclusive(tmp_path):
                pass
    bind(tmp_path / "runtime.json", {"container": "one"})
    with pytest.raises(ValueError, match="binding mismatch"):
        bind(tmp_path / "runtime.json", {"container": "two"})
    journal = Journal(tmp_path, {"request": 1}, ["case"])
    with pytest.raises(ValueError, match="binding mismatch"):
        Journal(tmp_path, {"request": 2}, ["case"])
    journal.start("case", "runtime", "job")
    path = journal.cases / journal.filename("case")
    value = read_json(path)
    value["attempts"][0]["job_id"] = "changed"
    path.write_text(json.dumps(value))
    with pytest.raises(ValueError, match="checksum"):
        read_record(path, journal.binding)


def test_wall_budget_leaves_unseen_items(tmp_path):
    journal = Journal(tmp_path, {}, ["case"])
    backend = FakeBackend()
    report = run_items(
        journal, [{"id": "case"}], backend, "runtime", "job", time.monotonic() + 140, lambda: False
    )
    assert report["unseen"] == 1 and report["captured_outcomes"] == 0
    assert backend.calls == []


def populate(root, results, model_key, state="completed"):
    execution, manifest, directory = verify_execution(root)
    models = execution_models(execution, manifest, root)
    model = next(m for m in models if m["key"] == model_key)
    target = results / execution["execution_id"] / model_key
    gate = {
        "execution_id": execution["execution_id"],
        "container_sha256": "c" * 64,
        "versions": {"synthetic": "test"},
        "tokenization_sha256": {m["key"]: "t" * 64 for m in models},
    }
    bind(target / "runtime_gate.json", gate)
    request = request_binding(execution, manifest, model, gate)
    journal = Journal(target, request, manifest["selected_ids"])
    runtime = {
        "container_sha256": gate["container_sha256"],
        "versions": gate["versions"],
        "tokenization_sha256": gate["tokenization_sha256"][model_key],
    }
    runtime_sha = bind(target / "runtime.json", runtime)
    prompts = read_rows(directory / f"prompts-{model_key}.jsonl")
    run_items(
        journal,
        prompts,
        FakeBackend(state),
        runtime_sha,
        "synthetic_job",
        time.monotonic() + 1000,
        lambda: False,
    )
    return target


def test_scoring_coverage_and_budget_failures(bundled, tmp_path):
    root, frozen, _, _ = bundled
    results = tmp_path / "results"
    populate(root, results, "smollm2")
    report, cases = score(frozen, root, results)
    assert report["comparison_ready"] is False
    assert report["models"][0]["accuracy"] == 1
    assert report["models"][1]["accuracy"] is None
    assert len(cases) == 200
    populate(root, results, "granite33", state="timeout")
    report, cases = score(frozen, root, results)
    assert report["comparison_ready"] is True
    assert report["models"][1]["accuracy"] == 0
    assert all(c["error_type"] == "timeout" for c in cases if c["model_key"] == "granite33")
    target = results / report["execution_id"] / "granite33"
    next((target / "cases").glob("*.json")).unlink()
    report, _ = score(frozen, root, results)
    assert report["comparison_ready"] is False
    assert report["models"][1]["accuracy"] is None
    assert report["models"][1]["coverage"] == 199 / 200


def test_bundle_submission_validates_and_submits_one_array(bundled, tmp_path):
    root, _, _, _ = bundled
    (root / "runtime_gate.json").write_text("{}")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stub = bin_dir / "sbatch"
    stub.write_text('#!/bin/bash\nprintf "%s\\n" "$@"\n')
    stub.chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
    command = ["bash", str(root / "scripts/hpc/submit_evaluation.sh"), "--test-only"]
    result = subprocess.run(command, env=env, capture_output=True, text=True, check=True)
    assert "--array=0-1%1" in result.stdout
    assert result.stdout.splitlines()[-2:] == ["smollm2", "granite33"]
    result = subprocess.run(command + ["hermes2"], env=env, capture_output=True, text=True)
    assert result.returncode == 2 and "not in this frozen pilot" in result.stderr
    result = subprocess.run(
        command + ["smollm2", "smollm2"], env=env, capture_output=True, text=True
    )
    assert result.returncode == 2 and "Duplicate" in result.stderr
    for script in (root / "scripts/hpc").iterdir():
        subprocess.run(["bash", "-n", str(script)], check=True)


def test_scored_array_accepts_container_only_python(bundled, tmp_path):
    root, _, _, _ = bundled
    scratch = tmp_path / "preflight"
    (scratch / "venv/bin").mkdir(parents=True)
    (scratch / "venv/bin/python").symlink_to("/container-only/python3.12")
    (scratch / "venv/pyvenv.cfg").write_text("home = /container-only\n")
    (root / "runtime_gate.json").write_text("{}")
    (tmp_path / "pytorch-2.11.0.sif").touch()
    source = (root / "scripts/hpc/evaluation.slurm").read_text()
    source = source.replace(
        'evaluation_preflight="/scratch/$USER/agent-dashboard-preflight"',
        'evaluation_preflight="$EVAL_TEST_PREFLIGHT"',
    )
    source = source.replace(
        'evaluation_output="/scratch/$USER/agent-dashboard-evaluation"',
        'evaluation_output="$EVAL_TEST_OUTPUT"',
    )
    script = tmp_path / "job.sh"
    script.write_text('module() { return 0; }\napptainer() { printf "ARG:%s\\n" "$@"; }\n' + source)
    environment = {
        **os.environ,
        "EVAL_TEST_PREFLIGHT": str(scratch),
        "EVAL_TEST_OUTPUT": str(tmp_path / "output"),
        "CONTAINERDIR": str(tmp_path),
        "SLURM_SUBMIT_DIR": str(root),
        "SLURM_CPUS_PER_TASK": "4",
        "SLURM_ARRAY_TASK_ID": "1",
        "SLURM_JOB_ID": "fake_job",
    }
    result = subprocess.run(
        ["bash", str(script), "smollm2", "granite33"],
        env=environment,
        capture_output=True,
        text=True,
        check=True,
    )
    args = [
        line.removeprefix("ARG:") for line in result.stdout.splitlines() if line.startswith("ARG:")
    ]
    assert args[args.index("--model-key") + 1] == "granite33"
    assert args[args.index("--mode") + 1] == "run"
    assert "--nv" in args


@pytest.mark.parametrize(
    "new_ids,elapsed,expected",
    [
        ([2], 1, "completed"),  # EOS at the exact cap is still a normal completion.
        ([3], 1, "truncated"),
        ([2], 121, "timeout"),
    ],
)
def test_generation_classifies_eos_cap_and_deadline(monkeypatch, new_ids, elapsed, expected):
    from src.evaluation import gpu_backend

    class Tensor:
        shape = (1, 4)

        def __getitem__(self, _key):
            return self

        def tolist(self):
            return new_ids

    class Encoded(dict):
        def to(self, _device):
            return self

    class Tokenizer:
        def __call__(self, *_args, **_kwargs):
            return Encoded(input_ids=Tensor())

        def decode(self, ids, **kwargs):
            assert ids == new_ids and kwargs == {"skip_special_tokens": True}
            return '{"calls":[]}'

    def generate(**kwargs):
        assert kwargs["stopping_criteria"][0](Tensor(), None) == (elapsed >= 120)
        return Tensor()

    ticks = iter([0, elapsed, elapsed])
    monkeypatch.setattr(gpu_backend.time, "monotonic", lambda: next(ticks))
    monkeypatch.setitem(
        sys.modules,
        "transformers",
        SimpleNamespace(
            StoppingCriteria=object,
            StoppingCriteriaList=list,
            set_seed=lambda seed: None,
        ),
    )
    backend = Backend.__new__(Backend)
    backend.settings = {"seed": 42, "item_inference_timeout_seconds": 120, "max_new_tokens": 1}
    backend.torch = SimpleNamespace(
        cuda=SimpleNamespace(
            synchronize=lambda: None,
            reset_peak_memory_stats=lambda: None,
            max_memory_allocated=lambda: 100,
            max_memory_reserved=lambda: 200,
        ),
        inference_mode=nullcontext,
    )
    backend.tokenizer = Tokenizer()
    backend.network = SimpleNamespace(generate=generate)
    backend.generation = SimpleNamespace(eos_token_id=[2])
    backend.first = True
    result = backend.generate(
        {"rendered_prompt": "synthetic", "input_tokens": 4, "rendered_prompt_sha256": "f" * 64}
    )
    assert result["state"] == expected
    assert result["generation_seconds"] == elapsed
    assert result["first_generation_in_process"] is True and backend.first is False


def extension_archive(bundled, tmp_path):
    root, frozen, _, _ = bundled
    project = tmp_path / "project"
    for name in EXTENSION_FILES:
        target = project / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(PROJECT_ROOT / name, target)
    parent = read_json(frozen / "manifest.json")
    protocol_path = project / "config/hermes_evaluation_extension.json"
    protocol = read_json(protocol_path)
    protocol["parent_freeze_id"] = parent["freeze_id"]
    protocol_path.write_text(json_text(protocol))
    tokenizer = project / "data/raw/evaluation_tokenizers/hermes2" / ("b" * 40)
    tokenizer.mkdir(parents=True)
    (tokenizer / "config.json").write_text("{}")
    prompts = (frozen / "prompts-smollm2.jsonl").read_text()
    extension = tmp_path / "extension"
    extension.mkdir()
    (extension / "prompts-hermes2.jsonl").write_text(prompts)
    payload = {
        "schema": "agent-evaluation-extension-v1",
        "protocol": protocol,
        "protocol_sha256": sha256(protocol_path),
        "parent_freeze_id": parent["freeze_id"],
        "selected_ids_sha256": digest(parent["selected_ids"]),
        "generation_sha256": digest(parent["protocol"]["generation"]),
        "selected_examples": 200,
        "prompts_sha256": sha256(extension / "prompts-hermes2.jsonl"),
        "model": {
            "key": "hermes2",
            "model_id": "synthetic/hermes2",
            "revision": "b" * 40,
            "files": {"config.json": sha256(tokenizer / "config.json")},
        },
    }
    (extension / "manifest.json").write_text(
        json_text({**payload, "extension_id": digest(payload)})
    )
    archive = tmp_path / "hermes.tar.gz"
    receipt = package(frozen, archive, project, extension=extension)
    with tarfile.open(archive) as stream:
        assert not any(name.endswith("gold.jsonl") for name in stream.getnames())
        stream.extractall(tmp_path / "hermes-unpacked", filter="data")
    return tmp_path / "hermes-unpacked/agent-scored-evaluation", extension, receipt


def test_hermes_extension_preserves_parent_and_scores_only_added_model(bundled, tmp_path):
    old_root, frozen, receipt, _ = bundled
    original_manifest = (frozen / "manifest.json").read_bytes()
    root, _, added = extension_archive(bundled, tmp_path)
    execution, parent, directory = verify_execution(root)
    assert execution["schema"] == EXTENSION_SCHEMA
    assert execution["execution_id"] != receipt["execution_id"]
    assert execution["execution_id"] == added["execution_id"]
    assert [m["key"] for m in execution_models(execution, parent, root)] == ["hermes2"]
    assert [p["id"] for p in read_rows(directory / "prompts-hermes2.jsonl")] == parent[
        "selected_ids"
    ]
    assert (frozen / "manifest.json").read_bytes() == original_manifest
    assert verify_execution(old_root)[0]["execution_id"] == receipt["execution_id"]
    results = tmp_path / "hermes-results"
    populate(root, results, "hermes2")
    report, cases = score(frozen, root, results)
    assert report["execution_complete"] is True and report["comparison_ready"] is False
    assert report["extension_id"] == execution["extension_id"]
    assert report["models"][0]["accuracy"] == 1 and len(cases) == 200


def test_extension_refuses_generation_or_sample_change(bundled, tmp_path):
    _, frozen, _, _ = bundled
    _, extension, _ = extension_archive(bundled, tmp_path)
    manifest = read_json(extension / "manifest.json")
    manifest["generation_sha256"] = digest({"max_new_tokens": 1})
    manifest["extension_id"] = digest({k: v for k, v in manifest.items() if k != "extension_id"})
    (extension / "manifest.json").write_text(json_text(manifest))
    with pytest.raises(ValueError, match="extension binding"):
        package(frozen, tmp_path / "bad.tar.gz", tmp_path / "project", extension=extension)


def test_existing_sample_is_never_reselected_for_hermes():
    from src.evaluation.hermes_extension import render_existing

    class LongTokenizer:
        def apply_chat_template(self, *_args, **_kwargs):
            return "synthetic"

        def __call__(self, *_args, **_kwargs):
            return {"input_ids": [1] * 7681}

    item = {"id": "synthetic", "messages": [{"role": "user", "content": "test"}], "tools": []}
    with pytest.raises(ValueError, match="refusing to resample"):
        render_existing(
            [item],
            LongTokenizer(),
            {"template_kwargs": {}},
            {"max_rendered_input_tokens": 7680, "context_tokens": 8192, "max_new_tokens": 512},
        )


def test_hermes_submit_defaults_to_one_model_and_rejects_parent_keys(bundled, tmp_path):
    root, _, _ = extension_archive(bundled, tmp_path)
    (root / "runtime_gate.json").write_text("{}")
    bin_dir = tmp_path / "hermes-bin"
    bin_dir.mkdir()
    stub = bin_dir / "sbatch"
    stub.write_text('#!/bin/bash\nprintf "%s\\n" "$@"\n')
    stub.chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
    command = ["bash", str(root / "scripts/hpc/submit_evaluation.sh"), "--test-only"]
    result = subprocess.run(command, env=env, capture_output=True, text=True, check=True)
    assert "--array=0-0%1" in result.stdout and result.stdout.splitlines()[-1] == "hermes2"
    rejected = subprocess.run(command + ["smollm2"], env=env, capture_output=True, text=True)
    assert rejected.returncode == 2 and "not in this frozen pilot" in rejected.stderr


def test_hermes_runtime_requires_previously_validated_container(bundled, tmp_path, monkeypatch):
    from src.evaluation import gpu_backend

    root, _, _ = extension_archive(bundled, tmp_path)
    execution, parent, directory = verify_execution(root)
    image = parent["protocol"]["hpc_target"]["container"]
    monkeypatch.setattr(gpu_backend, "versions", lambda manifest: {"synthetic": "test"})
    monkeypatch.setattr(gpu_backend, "tokenizer_inputs", lambda *args: (None, None, "tokens"))
    monkeypatch.setattr(gpu_backend, "sha256", lambda path: "different_container")
    with pytest.raises(ValueError, match="container already validated"):
        gpu_backend.validate_runtime(root, execution, parent, directory, image)
    protocol = read_json(root / "config/hermes_evaluation_extension.json")
    monkeypatch.setattr(gpu_backend, "sha256", lambda path: protocol["expected_container_sha256"])
    gate = gpu_backend.validate_runtime(root, execution, parent, directory, image)
    assert gate["container_sha256"] == protocol["expected_container_sha256"]
    assert gate["tokenization_sha256"] == {"hermes2": "tokens"}
