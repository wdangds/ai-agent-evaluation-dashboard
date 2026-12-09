"""Neutral operational IDs must not alter frozen scoring or transfer contracts."""

import subprocess
from pathlib import Path

import pytest

from src.dashboard.names import ExperimentNames
from src.evaluation.experiment import HPC_SCRIPT, SCHEMA, Experiments, write


def registry(tmp_path, rows=()):
    path = tmp_path / "config/experiments.json"
    write(path, {"schema": SCHEMA, "experiments": list(rows)})
    return Experiments(path, tmp_path)


def test_existing_experiments_have_neutral_names_and_keep_comparison_aliases():
    experiments = Experiments()
    assert list(experiments.rows) == [f"experiment-{i:03}" for i in range(1, 5)]
    assert all(
        experiments.path_for(row["configuration"]).is_file() for row in experiments.rows.values()
    )
    freeze = experiments.get("experiment-001")["panels"][0]
    edge = {
        "dataset_id": "source",
        "dataset_revision": "revision",
        "freeze_id": freeze,
        "protocol_id": "unchanged",
    }
    assert ExperimentNames([edge]).suffix(edge) == " · Experiment 001"
    assert edge["protocol_id"] == "unchanged"
    # The later model bridge belongs to the original comparison, not a duplicate alias.
    assert not set(experiments.get("experiment-003")["panels"]) & set(
        experiments.get("experiment-004")["panels"]
    )


def test_duplicate_panels_and_reuse_cycles_are_rejected(tmp_path):
    a = {"id": "experiment-001", "prepared": "a", "panels": ["frozen"]}
    b = {"id": "experiment-002", "prepared": "b", "panels": ["frozen"]}
    with pytest.raises(ValueError, match="one experiment alias"):
        registry(tmp_path, [a, b])
    a["reuse"] = a["id"]
    with pytest.raises(ValueError, match="acyclic"):
        registry(tmp_path, [a])


def test_new_preparation_uses_neutral_directory_archive_and_preserves_source_config(
    tmp_path, monkeypatch
):
    experiments = registry(tmp_path)
    config = tmp_path / "config/reviewed.json"
    write(config, {"examples_per_dataset": 20})
    original = config.read_bytes()
    calls = []

    def prepare(arguments):
        calls.append(arguments)
        output = Path(arguments[arguments.index("--output") + 1])
        write(
            output / "agent-five-dataset-evaluation/suite.json",
            {"schema": "agent-evaluation-suite-v3", "dataset_keys": ["source"]},
        )
        write(
            output / "agent-five-dataset-evaluation/datasets/source/manifest.json",
            {"freeze_id": "same-frozen-input"},
        )
        archive = output / "five-dataset-upload.tar.gz"
        archive.write_bytes(b"original archive bytes")
        write(output / "prepared.json", {"archive": str(archive)})

    monkeypatch.setattr(experiments, "execute", prepare)
    result = experiments.prepare("experiment-005", config)
    assert calls[0][0] == "src.evaluation.suite_prepare"
    archive = Path(result["archive"])
    assert archive.name == "experiment-005-upload.tar.gz"
    assert archive.parent.name == "experiment-005"
    assert archive.read_bytes() == b"original archive bytes"
    assert (
        archive.with_name(archive.name + ".sha256")
        .read_text()
        .endswith("  experiment-005-upload.tar.gz\n")
    )
    assert config.read_bytes() == original
    assert Experiments(experiments.path, tmp_path).get("experiment-005")["panels"] == [
        "same-frozen-input"
    ]
    with pytest.raises(ValueError, match="immutable"):
        experiments.prepare("experiment-005", config)


def test_collection_requires_reused_results_and_forwards_original_workspaces(tmp_path, monkeypatch):
    experiments = registry(
        tmp_path,
        [
            {"id": "experiment-001", "prepared": "original"},
            {"id": "experiment-002", "prepared": "next", "reuse": "experiment-001"},
        ],
    )
    write(
        tmp_path / "next/agent-full-dataset-evaluation/suite.json",
        {"schema": "agent-full-eligible-suite-v2", "pilot_suite_sha256": "unchanged"},
    )
    calls = []
    monkeypatch.setattr(experiments, "execute", calls.append)
    with pytest.raises(ValueError, match="reuse-returns"):
        experiments.collect("experiment-002", "returns")
    experiments.collect("experiment-002", "returns", ["source"], "original-returns")
    assert calls[0][0] == "src.evaluation.service"
    assert calls[0][calls[0].index("--pilot-prepared") + 1] == tmp_path / "original"
    assert calls[0][calls[0].index("--pilot-returns") + 1] == tmp_path / "original-returns"


def test_pinned_collector_is_isolated_and_missing_scoring_bytes_are_rejected(tmp_path):
    from src.evaluation.execution_bundle import sha256

    experiments = registry(tmp_path)
    for name in ("src", "third_party"):
        (tmp_path / name).mkdir()
    current = tmp_path / "src/check.py"
    current.write_text("current source")
    (tmp_path / ".env").write_text("PRIVATE=not-for-collection")
    frozen = tmp_path / "data/processed/evaluation/original"
    original = frozen / "src/check.py"
    original.parent.mkdir(parents=True)
    original.write_text("pinned source")
    manifest = {
        "files": {"src/check.py": sha256(original)},
        "tracks": {"source": {"sample": {"scorer_bindings": {}}}},
    }
    with experiments.collector_workspace(frozen, manifest, "source") as workspace:
        assert (workspace / "src/check.py").read_text() == "pinned source"
        assert not (workspace / ".env").exists()
    assert not workspace.exists()
    assert current.read_text() == "current source" and original.read_text() == "pinned source"
    original.write_text("changed source")
    with pytest.raises(ValueError, match="Missing pinned collection source"):
        with experiments.collector_workspace(frozen, manifest, "source"):
            pytest.fail("Must not execute an unpinned replacement")


@pytest.mark.parametrize(
    "marker,target",
    [
        ("setup_evaluation.sh", "submit_evaluation.sh"),
        ("setup_suite.sh", "submit_suite.sh"),
        ("diversity.sh", "diversity.sh"),
        ("setup_full_suite.sh", "path_recovery.sh"),
    ],
)
def test_generic_hpc_control_routes_without_python_modules_or_slurm(tmp_path, marker, target):
    root = tmp_path / "extracted root/frozen workspace"
    scripts = root / "scripts/hpc"
    scripts.mkdir(parents=True)
    (scripts / marker).write_text("#!/bin/bash\n")
    launcher = tmp_path / "experiment.sh"
    launcher.write_text(HPC_SCRIPT)
    path = tmp_path / target if target == "path_recovery.sh" else scripts / target
    path.write_text('#!/bin/bash\nprintf "%s\\n" "$@"\n')
    original = path.read_bytes()
    result = subprocess.run(
        ["bash", str(launcher), "--root", str(root.parent), "submit", "source", "--test-only"],
        check=True,
        capture_output=True,
        text=True,
    )
    expected = ["source", "--test-only"]
    if marker in {"diversity.sh", "setup_full_suite.sh"}:
        expected.insert(0, "submit")
    assert result.stdout.splitlines() == expected
    assert path.read_bytes() == original
