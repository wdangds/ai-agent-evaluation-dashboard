"""Exercise submission arguments and container-path handling without Slurm/GPU access."""

import json
import os
import subprocess
import sys

import pytest

from src.config import PROJECT_ROOT


@pytest.mark.parametrize("active,expected", [(False, 100), (True, 60)])
def test_balanced_batch_caps_total_tasks_and_skips_existing_waves(tmp_path, active, expected):
    control = tmp_path / "controls"
    control.mkdir()
    (control / "submit_balanced.sh").write_text(
        (PROJECT_ROOT / "scripts/hpc/submit_balanced.sh").read_text()
    )
    full = tmp_path / "full"
    diversity = tmp_path / "diversity"
    full.mkdir()
    (diversity / "scripts/hpc").mkdir(parents=True)
    (control / "taskbench").mkdir()
    (full / "SUITE_ID").write_text("a" * 64)
    (diversity / "SUITE_ID").write_text("b" * 64)
    (control / "batch.tsv").write_text(
        "engine\ttrack\tquota\tsuite_id\n"
        + f"full\tcalls\t30\t{'a' * 64}\n"
        + f"diversity\tschema\t40\t{'b' * 64}\n"
        + f"recovery\ttaskbench\t30\t{'b' * 64}\n"
    )
    helper = """#!/bin/bash
quota=0
while (( $# )); do
    if [[ "$1" == --limit-tasks ]]; then quota="$2"; shift 2; else shift; fi
done
printf '%s\\n' "$quota" >> "$BALANCED_CALLS"
printf '{\\n  "selected_tasks": %s,\\n  "pending_tasks": 200\\n}\\n' "$quota"
"""
    for path in (
        control / "path_recovery.sh",
        diversity / "scripts/hpc/diversity.sh",
        control / "taskbench/recover_taskbench.sh",
    ):
        path.write_text(helper)
    binary = tmp_path / "bin"
    binary.mkdir()
    (binary / "squeue").write_text("""#!/bin/bash
while (( $# )); do
    if [[ "$1" == -n ]]; then
        if [[ "$2" == "${BALANCED_ACTIVE_NAME:-}" ]]; then printf '12345\\n'; fi
        exit 0
    fi
    shift
done
""")
    (binary / "squeue").chmod(0o755)
    calls = tmp_path / "calls"
    environment = {
        **os.environ,
        "PATH": f"{binary}:{os.environ['PATH']}",
        "AGENT_FULL_SUITE_ROOT": str(full),
        "AGENT_DIVERSITY_ROOT": str(diversity),
        "BALANCED_CALLS": str(calls),
        "BALANCED_ACTIVE_NAME": "ad-schema-bbbbbb" if active else "",
    }
    result = subprocess.run(
        ["bash", str(control / "submit_balanced.sh"), "submit"],
        env=environment,
        text=True,
        capture_output=True,
        check=True,
    )
    assert sum(map(int, calls.read_text().splitlines())) == expected
    assert f"submit: {expected} GPU tasks" in result.stdout
    calls.unlink()
    (control / "batch.tsv").write_text(
        (control / "batch.tsv").read_text().replace("calls\t30", "calls\t31")
    )
    result = subprocess.run(
        ["bash", str(control / "submit_balanced.sh"), "submit"],
        env=environment,
        text=True,
        capture_output=True,
    )
    assert result.returncode == 2 and "exceeds total budget" in result.stderr
    assert not calls.exists()


@pytest.fixture
def full_path_recovery(tmp_path):
    """Emulate the container boundary; reject mixed host/container namespaces."""
    root = tmp_path / "physical project"
    alias = tmp_path / "home-alias"
    (root / "scripts/hpc").mkdir(parents=True)
    (root / "plans/when2call").mkdir(parents=True)
    (root / "datasets/when2call").mkdir(parents=True)
    alias.symlink_to(root, target_is_directory=True)
    (root / "datasets/when2call/coverage.json").write_text("{}")
    (root / "SUITE_ID").write_text("a" * 64)
    (root / "plans/when2call/original.tsv").write_text("when2call/000000\tsmollm2\n")
    (root / "scripts/hpc/full_suite_env.sh").write_text(
        'suite_preflight="$RECOVERY_TEST_ROOT/preflight"\n'
        'suite_output="$RECOVERY_TEST_ROOT/results"\n'
        'suite_image="$RECOVERY_TEST_ROOT/container.sif"\n'
    )
    binary = tmp_path / "bin"
    binary.mkdir()
    apptainer = binary / "apptainer"
    apptainer.write_text(
        f"#!{sys.executable}\n"
        "import json, os, pathlib, sys\n"
        "args = sys.argv[1:]\n"
        "root = pathlib.Path(os.environ['RECOVERY_TEST_ROOT'])\n"
        "assert args[args.index('--pwd')+1] == '/agent-evaluation'\n"
        "assert args[args.index('--root')+1] == '/agent-evaluation'\n"
        "assert args[args.index('--bind')+1].startswith(str(root)+':/agent-evaluation,')\n"
        "if '--task-plan' in args:\n"
        "    assert args[args.index('--task-plan')+1].startswith('/agent-evaluation/plans/')\n"
        "with (root/'calls.jsonl').open('a') as stream:\n"
        "    stream.write(json.dumps(args)+'\\n')\n"
        "if 'src.evaluation.full_suite_control' in args:\n"
        "    plan = root/'plans/when2call/recovery.tsv'\n"
        "    plan.write_text('when2call/000000\\tsmollm2\\nwhen2call/000000\\tgranite33\\n')\n"
        "    plan.with_suffix('.json').write_text('{\"selected_tasks\": 2}')\n"
        "    print('/agent-evaluation/plans/when2call/recovery.tsv')\n"
        "else:\n"
        '    print(\'{"status": "verified"}\')\n'
    )
    apptainer.chmod(0o755)
    (binary / "squeue").write_text('#!/bin/bash\nprintf "%s" "${RECOVERY_ACTIVE:-}"\n')
    (binary / "sbatch").write_text(
        '#!/bin/bash\nprintf "%s\\n" "$@" > "$RECOVERY_TEST_ROOT/sbatch.txt"\nprintf "12345\\n"\n'
    )
    (binary / "squeue").chmod(0o755)
    (binary / "sbatch").chmod(0o755)
    environment = {
        **os.environ,
        "PATH": f"{binary}:{os.environ['PATH']}",
        "AGENT_FULL_SUITE_ROOT": str(alias),
        "RECOVERY_TEST_ROOT": str(root),
        "SLURM_ARRAY_TASK_ID": "1",
        "SLURM_CPUS_PER_TASK": "4",
    }
    return root, alias, environment


def test_recovery_check_and_worker_use_one_container_namespace(full_path_recovery):
    root, alias, environment = full_path_recovery
    helper = PROJECT_ROOT / "scripts/hpc/recover_full_suite_paths.sh"
    original = (root / "plans/when2call/original.tsv").read_bytes()
    for arguments in [("check",), ("worker", str(alias), "plans/when2call/original.tsv")]:
        subprocess.run(
            ["bash", str(helper), *arguments], env=environment, check=True, capture_output=True
        )
    calls = [json.loads(line) for line in (root / "calls.jsonl").read_text().splitlines()]
    assert "--nv" not in calls[0]  # The initial check allocates no GPU and loads no weights.
    assert "--nv" in calls[1]
    assert calls[1][calls[1].index("--task-index") + 1] == "1"
    assert (root / "plans/when2call/original.tsv").read_bytes() == original
    assert not (root / "sbatch.txt").exists()


def test_recovery_submission_preserves_original_job_identity_and_plan(full_path_recovery):
    root, _, environment = full_path_recovery
    helper = PROJECT_ROOT / "scripts/hpc/recover_full_suite_paths.sh"
    subprocess.run(
        ["bash", str(helper), "submit", "when2call", "--limit-tasks", "2", "--test-only"],
        env=environment,
        check=True,
        capture_output=True,
    )
    args = (root / "sbatch.txt").read_text().splitlines()
    assert "--test-only" in args
    assert "--array=0-1%1" in args
    assert "--job-name=af-when2call-aaaaaa" in args
    assert args[-3:] == ["worker", str(root), "plans/when2call/recovery.tsv"]
    assert not (root / "logs/full-submissions.tsv").exists()
    assert not (root / "plans/.submit-when2call.lock").exists()


def test_recovery_blocks_active_waves_and_escaping_plans(full_path_recovery):
    root, alias, environment = full_path_recovery
    helper = PROJECT_ROOT / "scripts/hpc/recover_full_suite_paths.sh"
    for args, extra in [
        (["submit", "when2call"], {"RECOVERY_ACTIVE": "23989881"}),
        (["worker", str(alias), "plans/../../other.tsv"], {}),
    ]:
        result = subprocess.run(
            ["bash", str(helper), *args],
            env={**environment, **extra},
            capture_output=True,
        )
        assert result.returncode == 2
        assert not (root / "sbatch.txt").exists()
        assert not (root / "calls.jsonl").exists()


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
