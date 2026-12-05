"""Bounded model exploration, transfer integrity and scheduler behavior without GPUs."""

import json
import os
import subprocess
import tarfile
from copy import deepcopy

import pytest

from src.evaluation import exploration as runtime
from src.evaluation.execution_bundle import read_json, sha256
from src.models import exploration as builder


def test_default_selection_is_ten_small_models_seven_families_and_skips_incompatible():
    selected, excluded = builder.select(read_json(builder.CONFIG))
    assert len(selected) == 10 and len({m["family_group"] for m in selected}) == 7
    assert sum(not m["previous_smoke_job_id"] for m in selected) == 8
    assert all(500_000_000 <= m["reported_parameters"] <= 4_000_000_000 for m in selected)
    assert any(
        r["model_key"] == "danube3_05b" and r["reason"] == "deferred_adapter_review"
        for r in excluded
    )
    assert "hermes2" not in [m["key"] for m in selected]


def test_selection_rejects_duplicate_unpinned_and_uncontrolled_thinking():
    config = read_json(builder.CONFIG)
    for mutation in ("duplicate", "revision", "thinking"):
        value = deepcopy(config)
        if mutation == "duplicate":
            value["models"].append(value["models"][0])
        elif mutation == "revision":
            value["models"][0]["revision"] = "main"
        else:
            value["models"][3]["template_kwargs"] = {}
        with pytest.raises(ValueError):
            builder.select(value)
    with pytest.raises(ValueError, match="configured max_models"):
        builder.select(config, limit=11)
    selected, excluded = builder.select(config, limit=6, max_parameters=2_000_000_000)
    assert len(selected) == 5 and all(m["reported_parameters"] <= 2_000_000_000 for m in selected)
    assert any(e["reason"] == "outside_size_cap" for e in excluded)


@pytest.fixture
def bundle(tmp_path):
    config = read_json(builder.CONFIG)
    selected, excluded = builder.select(config)
    cache = tmp_path / "cache"
    models = []
    for source in selected:
        path = cache / source["key"] / source["revision"]
        path.mkdir(parents=True)
        (path / "config.json").write_text("{}")
        models.append(
            {**source, "files": {"config.json": sha256(path / "config.json")}, "prompts": []}
        )
    output = tmp_path / "output"
    receipt = builder.package(
        builder.CONFIG, models, [], excluded, output, cache, 10, 4_000_000_000
    )
    with tarfile.open(receipt["archive"]) as archive:
        assert not any(
            name.endswith((".safetensors", ".bin")) or "/.env" in name or "gold.jsonl" in name
            for name in archive.getnames()
        )
        archive.extractall(tmp_path / "unpacked", filter="data")
    return tmp_path / "unpacked/agent-model-exploration", receipt, models, cache, output, excluded


def test_archive_replays_identically_and_detects_tampering(bundle):
    root, receipt, models, cache, output, excluded = bundle
    manifest, _ = builder.verify(root)
    assert manifest["exploration_id"] == receipt["exploration_id"]
    replay = builder.package(builder.CONFIG, models, [], excluded, output, cache, 10, 4_000_000_000)
    assert receipt["sha256"] == replay["sha256"]
    assert (root / "PENDING_KEYS").read_text().splitlines() == [m["key"] for m in models[2:]]
    (root / "MODEL_KEYS").write_text("hermes2\n")
    with pytest.raises(ValueError, match="model-key list mismatch"):
        builder.verify(root)


def scheduler(root, tmp_path):
    (root / "runtime_gate.json").write_text("{}")
    binary = tmp_path / "bin"
    binary.mkdir()
    stub = binary / "sbatch"
    stub.write_text('#!/bin/bash\nprintf "%s\\n" "$@"\n')
    stub.chmod(0o755)
    env = {**os.environ, "PATH": f"{binary}:{os.environ['PATH']}"}
    return ["bash", str(root / "scripts/hpc/submit_exploration.sh")], env


def test_array_defaults_to_eight_new_models_with_optional_dependencies(bundle, tmp_path):
    root, _, _, _, _, _ = bundle
    command, env = scheduler(root, tmp_path)
    result = subprocess.run(
        command + ["--test-only", "--after-jobs", "23918736,23919346"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    args = result.stdout.splitlines()
    assert "--array=0-7%1" in args
    assert "--dependency=afterany:23918736:23919346" in args
    assert "smollm2" not in args and "granite33" not in args
    assert args[-1] == "minicpm5_1b"
    all_models = subprocess.run(
        command + ["--test-only", "--include-known"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "--array=0-9%1" in all_models.stdout
    for options in (
        ["hermes2"],
        ["qwen3_06b", "qwen3_06b"],
        ["--after-jobs", "bad;command"],
        ["--max-parallel", "3"],
    ):
        result = subprocess.run(command + ["--test-only", *options], env=env, capture_output=True)
        assert result.returncode == 2
    for path in (root / "scripts/hpc").iterdir():
        subprocess.run(["bash", "-n", str(path)], check=True)


def test_array_reuses_container_only_python_without_installing_packages(bundle, tmp_path):
    root, _, _, _, _, _ = bundle
    preflight = tmp_path / "preflight"
    (preflight / "venv/bin").mkdir(parents=True)
    (preflight / "venv/bin/python").symlink_to("/container-only/python3.12")
    (preflight / "venv/pyvenv.cfg").write_text("home = /container-only\n")
    (root / "runtime_gate.json").write_text("{}")
    (tmp_path / "pytorch-2.11.0.sif").touch()
    text = (root / "scripts/hpc/exploration.slurm").read_text()
    text = text.replace(
        'explore_preflight="/scratch/$USER/agent-dashboard-preflight"',
        'explore_preflight="$EXPLORE_TEST_PREFLIGHT"',
    )
    text = text.replace(
        'explore_reports="/scratch/$USER/agent-dashboard-model-exploration"',
        'explore_reports="$EXPLORE_TEST_REPORTS"',
    )
    script = tmp_path / "job.sh"
    script.write_text('module() { return 0; }\napptainer() { printf "ARG:%s\\n" "$@"; }\n' + text)
    env = {
        **os.environ,
        "EXPLORE_TEST_PREFLIGHT": str(preflight),
        "EXPLORE_TEST_REPORTS": str(tmp_path / "reports"),
        "CONTAINERDIR": str(tmp_path),
        "SLURM_SUBMIT_DIR": str(root),
        "SLURM_JOB_ID": "synthetic",
        "SLURM_ARRAY_TASK_ID": "1",
        "SLURM_CPUS_PER_TASK": "4",
    }
    result = subprocess.run(
        ["bash", str(script), "qwen25_15b", "qwen3_06b"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    args = [
        line.removeprefix("ARG:") for line in result.stdout.splitlines() if line.startswith("ARG:")
    ]
    assert args[args.index("--model-key") + 1] == "qwen3_06b"
    assert "--nv" in args
    assert "pip install" not in (root / "scripts/hpc/setup_exploration.sh").read_text()


def test_gpu_worker_reuses_completed_report_and_bounds_failed_attempts(
    bundle, tmp_path, monkeypatch
):
    root, _, _, _, _, _ = bundle
    manifest, config = builder.verify(root)
    image = tmp_path / "image.sif"
    image.write_bytes(b"synthetic")
    gate = {"exploration_id": manifest["exploration_id"], "container_sha256": sha256(image)}
    runtime.bind(root / "runtime_gate.json", gate)
    calls = []

    def success(*args):
        calls.append("load")
        return {"status": "gpu_smoke_pass", "evaluation_approval": False}

    monkeypatch.setattr(runtime, "infer", success)
    reports = tmp_path / "reports"
    args = (root, manifest, config, "qwen3_06b", image, tmp_path / "hub", reports)
    first, status = runtime.gpu_run(*args)
    assert status == 0 and first["status"] == "gpu_smoke_pass"
    assert runtime.gpu_run(*args)[0]["status"] == "already_completed" and calls == ["load"]
    record = read_json(first["report"])
    assert record["evaluation_approval"] is False
    changed = json.loads(json.dumps(record))
    changed["job_id"] = "tampered"
    from pathlib import Path

    Path(first["report"]).write_text(json.dumps(changed))
    with pytest.raises(ValueError, match="identity mismatch"):
        runtime.gpu_run(*args)

    def fail(*args):
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(runtime, "infer", fail)
    other = (root, manifest, config, "phi35_mini", image, tmp_path / "hub", reports)
    for _ in range(3):
        assert runtime.gpu_run(*other)[1] == 1
    with pytest.raises(ValueError, match="Three exploration attempts"):
        runtime.gpu_run(*other)
