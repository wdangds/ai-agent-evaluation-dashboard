"""Exercise submission arguments and container-path handling without Slurm/GPU access."""

import os
import subprocess

import pytest

from src.config import PROJECT_ROOT


def test_array_submission_preserves_models_and_limits_parallelism(tmp_path):
    sbatch = tmp_path / "sbatch"
    sbatch.write_text('#!/bin/bash\nprintf "%s\\n" "$@"\n')
    sbatch.chmod(0o755)
    environment = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"}
    helper = PROJECT_ROOT / "scripts/hpc/submit_preflight.sh"
    models = ["smollm2", "granite33", "hermes2"]
    result = subprocess.run(
        ["bash", str(helper), *models],
        env=environment,
        capture_output=True,
        text=True,
        check=True,
    )
    arguments = result.stdout.splitlines()
    assert "--array=0-2%1" in arguments
    assert f"--chdir={PROJECT_ROOT}" in arguments
    assert f"--output={PROJECT_ROOT}/preflight-%A_%a.out" in arguments
    assert arguments[-3:] == models
    dry_run = subprocess.run(
        ["bash", str(helper), "--test-only", "--max-parallel", "2", *models],
        env=environment,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "--test-only" in dry_run.stdout.splitlines()
    assert "--array=0-2%2" in dry_run.stdout.splitlines()


@pytest.mark.parametrize("arguments", [[], ["--max-parallel", "0", "smollm2"], ["--bad"]])
def test_invalid_submission_exits_before_calling_scheduler(arguments):
    result = subprocess.run(
        ["bash", str(PROJECT_ROOT / "scripts/hpc/submit_preflight.sh"), *arguments],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2


def test_array_task_uses_one_model_and_accepts_container_only_python(tmp_path):
    scratch = tmp_path / "scratch"
    (scratch / "venv/bin").mkdir(parents=True)
    (scratch / "venv/bin/python").symlink_to("/container-only/python3.12")
    (scratch / "venv/pyvenv.cfg").write_text("home = /container-only\n")
    (tmp_path / "pytorch-2.11.0.sif").touch()
    source = (PROJECT_ROOT / "scripts/hpc/preflight.slurm").read_text()
    # Substitute only the site-specific scratch root; run the real host checks.
    source = source.replace(
        'preflight_scratch="/scratch/$USER/agent-dashboard-preflight"',
        'preflight_scratch="$PREFLIGHT_TEST_SCRATCH"',
    )
    script = tmp_path / "job.sh"
    script.write_text('module() { return 0; }\napptainer() { printf "ARG:%s\\n" "$@"; }\n' + source)
    environment = {
        **os.environ,
        "PREFLIGHT_TEST_SCRATCH": str(scratch),
        "CONTAINERDIR": str(tmp_path),
        "SLURM_SUBMIT_DIR": str(PROJECT_ROOT),
        "SLURM_CPUS_PER_TASK": "4",
        "SLURM_ARRAY_TASK_ID": "1",
    }
    result = subprocess.run(
        ["bash", str(script), "smollm2", "granite33", "hermes2"],
        env=environment,
        capture_output=True,
        text=True,
        check=True,
    )
    arguments = [
        line.removeprefix("ARG:") for line in result.stdout.splitlines() if line.startswith("ARG:")
    ]
    assert arguments[arguments.index("--model-key") + 1] == "granite33"
    assert arguments.count("--model-key") == 1
    environment["SLURM_ARRAY_TASK_ID"] = "3"
    rejected = subprocess.run(
        ["bash", str(script), "smollm2", "granite33", "hermes2"],
        env=environment,
        capture_output=True,
        text=True,
    )
    assert rejected.returncode == 2
    assert "ARG:" not in rejected.stdout
