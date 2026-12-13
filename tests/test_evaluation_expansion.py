"""Full coverage, journal-only resumption, publisher ordering and GPU admission dependencies."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.hpc.expansion_plan import inventory, prepare
from src.config import PROJECT_ROOT
from src.evaluation.checkpoints import Journal
from src.evaluation.execution_bundle import read_json, sha256
from src.evaluation.expansion import inherited_shared


class ExampleExperiment:
    identifier = "a" * 64
    models = {"model": {}}
    manifest = {"tracks": {"first": {"chunks": 2}, "second": {"chunks": 1}}}

    def __init__(self, root):
        self.root = root

    def inputs(self, track, model, chunk):
        return [{"id": f"{track}-{chunk}-{i}"} for i in range(2)], {}

    def request(self, track, model, chunk):
        return {"track": track, "model": model, "chunk": chunk}

    def result(self, output, track, model, chunk):
        return Path(output) / self.identifier / track / str(chunk) / model


def test_resume_retains_incorrect_outcomes_and_marks_exhaustion(tmp_path):
    exp = ExampleExperiment(tmp_path / "experiment")
    exp.root.mkdir()
    results = tmp_path / "results"
    for track, chunk, failed in [("first", 0, False), ("second", 0, True)]:
        ids = [r["id"] for r in exp.inputs(track, "model", chunk)[0]]
        journal = Journal(
            exp.result(results, track, "model", chunk), exp.request(track, "model", chunk), ids
        )
        for item in ids[:1] if failed else ids:
            for _ in range(3 if failed else 1):
                journal.start(item, "r" * 64, "synthetic-job")
                journal.finish(
                    item,
                    {"state": "infrastructure_failure" if failed else "completed", "passed": False},
                )
    rows, report = inventory(exp, results, "model")
    assert rows == [("first", "model", 1)]
    assert report["complete_chunks"] == 1 and report["exhausted_chunks"] == 1
    assert report["complete"] is False
    path = prepare(exp, results, "model", 1)
    saved = read_json(path)
    assert saved["pending_chunks"] == 1
    assert (exp.root / saved["parts"][0]["path"]).read_text() == "first\tmodel\t1\n"


def test_shared_publisher_order_is_preserved_but_values_cannot_change(tmp_path):
    path = tmp_path / "publisher.json"
    path.write_text('{"nodes":[{"z":2,"a":1}]}')
    binding = {"path": path.name, "field": "nodes", "sha256": sha256(path)}
    config = {"shared_sources": {"task": {"domain": binding}}}
    definition = {"source": {"evidence": {"units": [{"sha256": sha256(path)}]}}}
    result = inherited_shared(config, "task", {"domain": [{"a": 1, "z": 2}]}, tmp_path, definition)
    assert list(result["domain"][0]) == ["z", "a"]
    with pytest.raises(ValueError, match="changes values"):
        inherited_shared(config, "task", {"domain": [{"a": 3}]}, tmp_path, definition)


def test_all_614_chunks_are_submitted_and_every_part_requires_smoke(tmp_path):
    root = tmp_path / "experiment"
    controls = tmp_path / "controls"
    binary = tmp_path / "bin"
    for p in (root / "plans/model", controls, binary):
        p.mkdir(parents=True)
    (root / "SUITE_ID").write_text("a" * 64)
    (root / "runtime_gate.json").write_text("{}")
    script = controls / "submit_expansion.sh"
    script.write_text((PROJECT_ROOT / "scripts/hpc/submit_expansion.sh").read_text())
    (binary / "module").write_text("#!/bin/bash\nexit 0\n")
    (binary / "squeue").write_text("#!/bin/bash\nexit 0\n")
    (binary / "scontrol").write_text('#!/bin/bash\nprintf "MaxArraySize = 1001\\n"\n')
    (binary / "mkdir").write_text(
        '#!/bin/bash\ncase "$*" in *"/scratch/"*) exit 0 ;; esac\nexec /bin/mkdir "$@"\n'
    )
    (binary / "apptainer").write_text(f"""#!{sys.executable}
import sys
args=sys.argv
if 'plan' in args: print('/agent-diversity/plans/model/submission.json')
elif 'describe' in args: print('false\\nplans/model/smoke.tsv\\n614\\n0\\nplans/model/part0.tsv\\t500\\nplans/model/part1.tsv\\t114')
else: raise SystemExit('Unexpected container action')
""")
    (binary / "sbatch").write_text(f"""#!{sys.executable}
import json,os,pathlib,sys
p=pathlib.Path(os.environ['CALLS'])
lines=p.read_text().splitlines() if p.exists() else []
with p.open('a') as stream: stream.write(json.dumps(sys.argv[1:])+'\\n')
print(1001+len(lines))
""")
    for command in binary.iterdir():
        command.chmod(0o755)
    log = tmp_path / "calls"
    result = subprocess.run(
        ["bash", str(script), "submit", "model"],
        env={
            **os.environ,
            "PATH": str(binary) + ":" + os.environ["PATH"],
            "CONTAINERDIR": str(tmp_path),
            "AGENT_EXPANSION_ROOT": str(root),
            "CALLS": str(log),
        },
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    assert len(calls) == 3
    assert "--array=0-499%1" in calls[1] and "--array=0-113%1" in calls[2]
    assert "--dependency=afterok:1001" in calls[1]
    assert "--dependency=afterok:1001,afterany:1002" in calls[2]
    assert "--kill-on-invalid-dep=yes" in calls[2]


def test_worker_uses_explicit_root_after_slurm_spools_its_script(tmp_path):
    root = tmp_path / "real-upload"
    (root / "scripts/hpc").mkdir(parents=True)
    native = root / "scripts/hpc/diversity.sh"
    native.write_text('printf "%s\\n" "$@"\n')
    spool = tmp_path / "spool/slurm_script"
    spool.parent.mkdir()
    spool.write_text((PROJECT_ROOT / "scripts/hpc/submit_expansion.sh").read_text())
    result = subprocess.run(
        ["bash", str(spool), "worker", str(root), "plans/model.tsv"],
        text=True,
        capture_output=True,
        check=True,
    )
    assert result.stdout.splitlines() == ["worker", str(root.resolve()), "plans/model.tsv"]


def test_taskbench_worker_receives_resources_outside_slurm_spool(tmp_path):
    root = tmp_path / "upload"
    resources = tmp_path / "recovery"
    spool = tmp_path / "spool/slurm_script"
    binary = tmp_path / "bin"
    for path in (root, resources, spool.parent, binary):
        path.mkdir(parents=True)
    (root / "SUITE_ID").write_text("a" * 64)
    spool.write_text((PROJECT_ROOT / "scripts/hpc/recover_taskbench.sh").read_text())
    (binary / "apptainer").write_text(
        f"#!{sys.executable}\nimport sys,json;print(json.dumps(sys.argv[1:]))\n"
    )
    (binary / "apptainer").chmod(0o755)
    launch = """
module() { :; }; test() { return 0; }; mkdir() { :; }
export -f module test mkdir
exec bash "$@"
"""
    result = subprocess.run(
        [
            "bash",
            "-c",
            launch,
            "--",
            str(spool),
            "worker",
            str(root),
            "plans/taskbench/test.tsv",
            str(resources),
        ],
        env={
            **os.environ,
            "PATH": str(binary) + ":" + os.environ["PATH"],
            "CONTAINERDIR": str(tmp_path),
            "SLURM_ARRAY_TASK_ID": "0",
        },
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr
    args = json.loads(result.stdout)
    assert str(resources.resolve()) + ":/taskbench-recovery:ro" in args[2]
    assert str(spool.parent) + ":/taskbench-recovery:ro" not in args[2]


def test_registered_model_pins_are_visible_to_weekly_catalog():
    from src.catalog.discovery import curated_entries

    configuration = read_json(PROJECT_ROOT / "config/evaluation_expansion.json")
    catalog = {
        (row["repository"], row["revision"]): row
        for row in curated_entries()
        if row["kind"] == "model"
    }
    for model in configuration["models"]:
        saved = catalog[(model["model_id"], model["revision"])]
        assert saved["parameter_count_reported"] == model["parameters"]
        assert saved["family_group"] == model["family_group"]
