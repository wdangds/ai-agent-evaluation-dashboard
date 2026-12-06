"""One report preserves legacy evidence, catalog breadth and honest missing values."""

import base64
import csv
import gzip
import hashlib
import io
import json
import zipfile
from copy import deepcopy
from pathlib import Path

import pytest
import yaml

from src.app import create_app
from src.dashboard.profiles import explorer_units
from src.datasets.reporting import DatasetReport
from tests.test_dashboard import post_callback
from tests.test_dataset_groups import row, snapshot_with


def saved():
    return DatasetReport.from_file("data/sample/dashboard_snapshot.json.gz")


def test_all_datasets_and_original_schema_profiles_use_one_report_without_changed_metrics():
    report = saved()
    before = deepcopy(report.input)
    assert report.summary["counts"] == {
        "repositories": 286,
        "recorded_versions": 312,
        "preferred_profiles": 289,
    }
    assert len({d["repository"] for d in report.summary["datasets"]}) == 286
    profiles = {p["unit_key"]: p for d in report.summary["datasets"] for p in d["profiles"]}
    for unit in report.input["units"]:
        measured = profiles[unit["unit_key"]]
        assert measured["rows"] == unit["metrics"]["rows_seen"]
        assert measured["distributions"] == unit["metrics"]["distributions"]
        assert measured["issues"] == unit["metrics"]["issues"]
        assert measured["reference_coverage"] == unit["metrics"]["reference_coverage"]
    assert (
        sum(p["rows"] for p in profiles.values() if p["method"] == "Schema-specific file checks")
        == 125300
    )
    assert report.summary["exact_input_overlaps"] == report.input["overlaps"]
    assert len(report.summary["exact_input_overlaps"]) == 15
    files = report.files()
    assert files["DATASET_PROFILES.md"].count(b"### Reference coverage") == 286
    assert len(list(csv.DictReader(io.StringIO(files["profiles.csv"].decode())))) == 289
    assert report.input == before


def test_preferred_versions_scopes_and_zero_measurements_are_not_pooled_or_invented():
    snapshot = snapshot_with(
        row("Team/full", rows=0, recognized=0, repeats=0),
        row(
            "Team/full",
            "b",
            rows=8,
            recognized=4,
            repeats=2,
            status="sample_profiled",
            complete=False,
        ),
        row(
            "Team/sample",
            rows=10,
            recognized=5,
            repeats=1,
            status="sample_profiled",
            complete=False,
        ),
        row("Team/partial", rows=50, recognized=30, repeats=3, status="error", complete=False),
        row("Team/pending"),
    )
    original = deepcopy(snapshot)
    report = DatasetReport(snapshot)
    assert report.summary["counts"] == {
        "repositories": 4,
        "recorded_versions": 5,
        "preferred_profiles": 4,
    }
    assert sum(v["preferred"] for v in report.summary["recorded_versions"]) == 4
    complete = {r["field"]: r for r in report.summary["completeness"]}
    assert complete["rows"]["available"] == 3 and complete["rows"]["missing"] == 1
    assert complete["duplicate_rate_pct"]["available"] == 2
    assert complete["classified_capabilities"]["available"] == 0
    stats = {(r["scope"], r["metric"]): r for r in report.summary["statistics"]}
    assert stats["Full supported-file manifest", "rows"]["p50"] == 0
    assert stats["Nonrandom content sample", "rows"]["p50"] == 10
    assert stats["Partial supported-file manifest", "rows"]["p50"] == 50
    unknown = stats["Metadata only · measurements pending", "rows"]
    assert unknown["n"] == 0 and unknown["missing"] == 1
    profile = next(
        d["profiles"][0] for d in report.summary["datasets"] if d["repository"] == "Team/full"
    )
    assert profile["rows"] == 0 and profile["duplicate_rate_pct"] is None
    assert snapshot == original


def test_exports_are_hashed_replayable_and_do_not_publish_private_paths(tmp_path):
    report = saved()
    result = report.write(tmp_path)
    directory = Path(result["output"])
    manifest = json.loads((directory / "manifest.json").read_text())
    for name, expected in manifest["files"].items():
        assert hashlib.sha256((directory / name).read_bytes()).hexdigest() == expected
    replay = DatasetReport.from_file(directory / "input.json.gz")
    assert replay.summary["input_sha256"] == report.summary["input_sha256"]
    assert replay.summary["datasets"] == report.summary["datasets"]
    pointer = (tmp_path / "latest_complete.json").read_bytes()
    report.input["dataset_records"][0]["private"] = "postgresql://private-password@example/db"
    with pytest.raises(ValueError, match="private path"):
        report.write(tmp_path)
    assert (tmp_path / "latest_complete.json").read_bytes() == pointer


def test_dashboard_zip_uses_delivered_data_and_matches_the_report(tmp_path, monkeypatch):
    report = saved()
    monkeypatch.setattr(
        DatasetReport,
        "from_database",
        lambda *_: pytest.fail("Dashboard downloads must not query PostgreSQL"),
    )
    response = post_callback(create_app(), "download-dataset-report", [1], [report.input])
    payload = response["dataset-report-download"]["data"]
    assert payload["filename"] == "dataset-report.zip"
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(payload["content"]))) as archive:
        summary = json.loads(archive.read("summary.json"))
        assert summary["counts"] == report.summary["counts"]
        completeness = list(csv.DictReader(io.StringIO(archive.read("completeness.csv").decode())))
        assert next(r for r in completeness if r["field"] == "rows")["available"] == "249"
        assert len(explorer_units(report.input)) == 289


def test_report_task_uses_saved_input_and_redacts_database_errors(tmp_path, monkeypatch):
    from src.orchestration import profiles

    result = profiles.generate_database_report.fn(
        "none", "data/sample/dashboard_snapshot.json.gz", str(tmp_path)
    )
    assert result["repositories"] == 286

    def fail(*_):
        raise RuntimeError("postgresql://secret-password@example/db")

    monkeypatch.setattr(DatasetReport, "from_database", fail)
    with pytest.raises(RuntimeError) as error:
        profiles.generate_database_report.fn("hosted", None, str(tmp_path))
    assert "secret-password" not in str(error.value)
    assert error.value.__suppress_context__


def test_weekly_report_runs_after_profiling_and_report_only_skips_source_jobs():
    jobs = yaml.safe_load(Path(".github/workflows/dataset-profiles.yml").read_text())["jobs"]
    assert jobs["dataset-report"]["needs"] == [
        "profile-bundle",
        "discovery-catalog",
        "dataset-previews",
    ]
    assert "!cancelled()" in jobs["dataset-report"]["if"]
    for key in ["profile-bundle", "model-evidence", "discovery-catalog", "dataset-previews"]:
        assert "inputs.report_only != true" in jobs[key]["if"]
    steps = jobs["dataset-report"]["steps"]
    assert any(
        "src.orchestration.profiles report --target hosted" in s.get("run", "") for s in steps
    )
    with pytest.raises(ValueError, match="complete catalog"):
        DatasetReport({"state": "ready", "units": []})


def test_database_export_is_read_only_and_retries_when_publications_change(monkeypatch):
    from types import SimpleNamespace

    from src import db
    from src.dashboard import repository

    sections = json.loads(
        gzip.decompress(Path("data/sample/dashboard_snapshot.json.gz").read_bytes())
    )["sections"]
    calls = []
    engine = SimpleNamespace(dispose=lambda: calls.append("disposed"))

    def database(target, **options):
        assert target == "hosted" and options == {"read_only": True}
        return SimpleNamespace(engine=lambda: engine)

    monkeypatch.setattr(db, "Database", database)
    versions = iter(["old", "new", "new", "new"])

    class Repository:
        def __init__(self, connection):
            assert connection is engine

        def version(self):
            return next(versions)

        def snapshot(self):
            calls.append("read")
            return {k: v["value"] for k, v in sections.items()}

    monkeypatch.setattr(repository, "DashboardRepository", Repository)
    result = DatasetReport.from_database("hosted")
    assert result.summary["counts"]["repositories"] == 286
    assert calls == ["read", "read", "disposed"]


@pytest.mark.parametrize(
    "blocked,generate", [(("dash", "plotly"), False), (("ijson", "pyarrow"), True)]
)
def test_profiling_and_report_modes_keep_their_runtime_dependencies_separate(
    tmp_path, blocked, generate
):
    import subprocess
    import sys

    code = """
import importlib.abc,sys
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self,fullname,path=None,target=None):
        if fullname.split('.')[0] in BLOCKED:
            raise ModuleNotFoundError('Unavailable in this worker: '+fullname)
sys.meta_path.insert(0,Block())
from src.orchestration import profiles
if GENERATE:
    result=profiles.generate_database_report.fn('none','data/sample/dashboard_snapshot.json.gz',DESTINATION)
    assert result['repositories']==286
"""
    code = (
        code.replace("BLOCKED", repr(blocked))
        .replace("GENERATE", repr(generate))
        .replace("DESTINATION", repr(str(tmp_path)))
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
