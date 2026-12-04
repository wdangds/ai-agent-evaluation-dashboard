"""Model evidence integrity, atomic replay and separation from benchmark scores."""

import json
from copy import deepcopy

import pytest
from sqlalchemy import create_engine, func, select

from src.app import create_app
from src.dashboard.data import load_model_snapshot
from src.dashboard.views import model_overview
from src.evaluation.model_bundle import DEFAULT_PLAN, build_bundle, identity
from src.evaluation.model_store import bundles, initialize, links, persist, read_snapshot, versions
from tests.test_dashboard import encoded, post_callback


@pytest.fixture
def database():
    engine = create_engine("sqlite://")
    initialize(engine)
    yield engine
    engine.dispose()


def original_report(tmp_path):
    bundle = build_bundle(reports_dir=tmp_path)
    row = bundle["models"][0]
    report = {
        **bundle["preflight_hashes"],
        "mode": "gpu",
        "preflight_id": "development-smoke-v1",
        "versions": {"python": "3.12.3"},
        "models": [
            {
                "key": row["model"]["key"],
                "model_id": row["model"]["model_id"],
                "revision": row["model"]["revision"],
                "status": "gpu_smoke_pass",
                "template_kwargs": row["model"]["template_kwargs"],
                "dtype": "torch.bfloat16",
                "seed": 42,
                "max_new_tokens": 128,
                "actual_parameters": row["model"]["reported_parameters"],
                "gpu": "NVIDIA RTX A6000",
                "chat_template_sha256": "a" * 64,
                "tasks": [
                    {"id": key, "output": '{"calls": []}'}
                    for key in ("dev_add", "dev_choose", "dev_no_tool")
                ],
            }
        ],
    }
    path = tmp_path / "report.json"
    path.write_text(json.dumps(report))
    return report, path


def test_two_model_plan_preserves_deferred_and_transcription_provenance(tmp_path):
    report = build_bundle(reports_dir=tmp_path)
    selected = [r for r in report["models"] if r["deployment_status"] == "selected"]
    assert [r["model"]["key"] for r in selected] == ["smollm2", "granite33"]
    assert report["models"][2]["deployment_status"] == "deferred"
    assert report["scored_benchmark"] is False
    assert all(r["evaluation_status"].startswith("pending_") for r in selected)
    assert all(r["evidence"][0]["original_report_verified"] is False for r in selected)
    assert "/scratch/" not in json.dumps(report)
    assert build_bundle(reports_dir=tmp_path) == report


def test_invalid_cohort_plan_rejected(tmp_path):
    plan = json.loads(DEFAULT_PLAN.read_text())
    plan["selected_model_keys"].append("smollm2")
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(plan))
    with pytest.raises(ValueError, match="partition"):
        build_bundle(path, tmp_path / "reports")


@pytest.mark.parametrize(
    "corruption", ["revision", "runner", "missing_task", "missing_output", "runtime"]
)
def test_report_corruption_rejected_before_database(corruption, tmp_path):
    report, path = original_report(tmp_path)
    if corruption == "revision":
        report["models"][0]["revision"] = "f" * 40
    elif corruption == "runner":
        report["runner_sha256"] = "0" * 64
    elif corruption == "runtime":
        report["models"][0]["dtype"] = "torch.float16"
    elif corruption == "missing_task":
        report["models"][0]["tasks"].pop()
    else:
        del report["models"][0]["tasks"][0]["output"]
    path.write_text(json.dumps(report))
    with pytest.raises(ValueError):
        build_bundle(reports_dir=tmp_path)


def test_original_reports_are_deduplicated_and_do_not_score_outputs(tmp_path):
    _, path = original_report(tmp_path)
    (tmp_path / "copy.json").write_bytes(path.read_bytes())
    report = build_bundle(reports_dir=tmp_path)
    evidence = report["models"][0]["evidence"]
    assert len(evidence) == 2  # one transcription plus one original file digest
    assert sum(e["original_report_verified"] for e in evidence) == 1
    assert "accuracy" not in json.dumps(report)
    assert "output" not in json.dumps(evidence)


def test_database_replay_atomicity_and_no_benchmark_scores(database, tmp_path):
    report = build_bundle(reports_dir=tmp_path)
    first = persist(database, report)
    assert persist(database, report) == first
    assert first["stored_totals"] == {
        "model_pilot_bundles": 1,
        "model_pilot_versions": 3,
        "model_pilot_bundle_models": 3,
    }
    broken = deepcopy(report)
    broken["models"][1]["version_id"] = "bad"
    broken["bundle_id"] = identity({k: v for k, v in broken.items() if k != "bundle_id"})
    with pytest.raises(ValueError, match="version identity"):
        persist(database, broken)
    with database.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(bundles)) == 1
        assert connection.scalar(select(func.count()).select_from(versions)) == 3
        assert connection.scalar(select(func.count()).select_from(links)) == 3
    assert read_snapshot(database)["scored_benchmark"] is False


def test_weekly_replay_cannot_hide_collected_original_reports(database, tmp_path):
    transcription = build_bundle(reports_dir=tmp_path)
    persist(database, transcription)
    _, path = original_report(tmp_path)
    full = build_bundle(reports_dir=tmp_path)
    persist(database, full)
    path.unlink()
    # A later plan import lacks the private local originals, as on GitHub.
    updated = build_bundle(reports_dir=tmp_path)
    updated["purpose"] += " Updated documentation."
    updated["bundle_id"] = identity({k: v for k, v in updated.items() if k != "bundle_id"})
    persist(database, updated)
    snapshot = read_snapshot(database)
    assert snapshot["bundle_id"] == updated["bundle_id"]
    assert any(e["original_report_verified"] for e in snapshot["models"][0]["evidence"])
    assert persist(database, transcription)["stored_totals"]["model_pilot_bundles"] == 3


def test_model_view_and_real_dash_callback_show_evidence_not_accuracy(database, tmp_path):
    persist(database, build_bundle(reports_dir=tmp_path))
    snapshot = load_model_snapshot(database)
    rendered = encoded(model_overview(snapshot))
    assert "2 selected" in rendered
    assert "User transcription" in rendered
    assert "Hermes" in rendered and "deferred" in rendered
    assert "Scored evaluation" in rendered and "Evidence unavailable" in rendered
    assert "3.24 GiB" in rendered and "4.75 GiB" in rendered
    app = create_app(engine=database)
    refreshed = post_callback(app, "poll", [0, 0])
    assert refreshed["model-snapshot"]["data"]["state"] == "ready"
    content = post_callback(app, "model-snapshot", [snapshot])
    assert "GPU smoke passed" in json.dumps(content)
    assert load_model_snapshot(create_engine("sqlite://"))["state"] == "unavailable"
