"""Publication ordering and failure recovery for the Prefect bundle flow."""

import json

import pytest
from sqlalchemy import create_engine

from src.datasets.profile_store import initialize
from src.orchestration import dataset_flow as workflow


def save_report(path, *, status="completed_with_findings"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"run_id": "synthetic-run", "status": status, "units": []}))
    return path


@pytest.fixture
def undecorated_tasks(monkeypatch):
    for name in ("validate_inputs", "inspect_report", "publish_pointer"):
        monkeypatch.setattr(workflow, name, getattr(workflow, name).fn)


def test_saved_replay_is_verified_without_reprofiling_or_replacing_pointer(
    monkeypatch, tmp_path, undecorated_tasks
):
    report = save_report(tmp_path / "saved/report.json")
    output = tmp_path / "output"
    output.mkdir()
    pointer = output / "latest_complete.json"
    pointer.write_text("old-pointer")
    calls = []
    monkeypatch.setattr(
        workflow,
        "publish_bundle",
        lambda *args: calls.append(args) or {"verified_bundle_profiles": 0},
    )
    monkeypatch.setattr(
        workflow, "profile_bundle", lambda *args: pytest.fail("saved replay must not reprofile")
    )
    result = workflow.dataset_bundle_flow.fn(
        report_path=str(report), output_dir=str(output), target="hosted"
    )
    assert result["publication"] == "verified"
    assert pointer.read_text() == "old-pointer"
    assert calls[0][1] == "hosted"
    receipt = json.loads((report.parent / "orchestration.json").read_text())
    assert receipt["flow_status"] == "completed" and receipt["saved_report_replay"] is True


def test_database_failure_preserves_previous_complete_pointer(
    monkeypatch, tmp_path, undecorated_tasks
):
    report = save_report(tmp_path / "new/report.json")
    output = tmp_path / "output"
    output.mkdir()
    pointer = output / "latest_complete.json"
    pointer.write_text("old-pointer")
    monkeypatch.setattr(workflow, "profile_bundle", lambda *args: str(report))

    def fail(*args):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(workflow, "publish_bundle", fail)
    with pytest.raises(RuntimeError, match="database unavailable"):
        workflow.dataset_bundle_flow.fn(output_dir=str(output), target="hosted")
    assert pointer.read_text() == "old-pointer"
    assert json.loads((report.parent / "orchestration.json").read_text())["flow_status"] == "failed"


def test_failed_scan_is_a_failed_flow_after_audit_persistence(
    monkeypatch, tmp_path, undecorated_tasks
):
    report = save_report(tmp_path / "failed/report.json", status="failed")
    calls = []
    monkeypatch.setattr(workflow, "profile_bundle", lambda *args: str(report))
    monkeypatch.setattr(
        workflow, "publish_bundle", lambda *args: calls.append("audit-stored") or {}
    )
    with pytest.raises(RuntimeError, match="previous complete pointer"):
        workflow.dataset_bundle_flow.fn(output_dir=str(tmp_path), target="hosted")
    assert calls == ["audit-stored"]
    assert not (tmp_path / "latest_complete.json").exists()


def test_success_promotes_only_after_database_verification(
    monkeypatch, tmp_path, undecorated_tasks
):
    report = save_report(tmp_path / "new/report.json")
    calls = []
    monkeypatch.setattr(workflow, "profile_bundle", lambda *args: str(report))

    def verify(*args):
        assert not (tmp_path / "latest_complete.json").exists()
        calls.append("verified")
        return {}

    monkeypatch.setattr(workflow, "publish_bundle", verify)
    workflow.dataset_bundle_flow.fn(output_dir=str(tmp_path), target="hosted")
    pointer = json.loads((tmp_path / "latest_complete.json").read_text())
    assert calls == ["verified"] and pointer["run_id"] == "synthetic-run"


def test_database_task_replays_and_redacts_driver_errors(monkeypatch, tmp_path):
    engine = create_engine("sqlite://")
    initialize(engine)
    report = save_report(tmp_path / "report.json")
    monkeypatch.setattr(workflow, "local_engine", lambda: engine)
    # Keep the in-memory SQLite test database across task teardown.
    monkeypatch.setattr(engine, "dispose", lambda: None)
    first = workflow.publish_bundle.fn(str(report), "local-compose", False)
    assert workflow.publish_bundle.fn(str(report), "local-compose", False) == first

    def private_failure():
        raise RuntimeError("postgresql://user:private-password@private-host/db")

    monkeypatch.setattr(workflow, "hosted_engine", private_failure)
    with pytest.raises(RuntimeError) as error:
        workflow.publish_bundle.fn(str(report), "hosted", False)
    assert "private-password" not in str(error.value) and error.value.__suppress_context__


def test_task_parameters_have_no_credentials_and_no_result_cache():
    import inspect

    parameters = inspect.signature(workflow.dataset_bundle_flow.fn).parameters
    assert not {"password", "database_url", "api_key"}.intersection(parameters)
    assert workflow.publish_bundle.persist_result is False


def test_github_secret_setup_uses_stdin_not_arguments(monkeypatch):
    from types import SimpleNamespace

    from sqlalchemy.engine import URL

    from src.orchestration import github_setup

    url = URL.create(
        "postgresql+psycopg",
        username="example",
        password="private-database-password",
        host="example.supabase.co",
        database="postgres",
    )
    monkeypatch.setattr(github_setup, "configured_url", lambda: url)
    settings = SimpleNamespace(
        api=SimpleNamespace(
            url="https://api.prefect.cloud/api/accounts/example/workspaces/example",
            key=SimpleNamespace(get_secret_value=lambda: "private-prefect-key"),
        )
    )
    monkeypatch.setattr(github_setup, "get_current_settings", lambda: settings)
    calls = []
    monkeypatch.setattr(
        github_setup.subprocess,
        "run",
        lambda arguments, **kwargs: calls.append((arguments, kwargs)),
    )
    result = github_setup.configure_secrets("example/project", include_prefect_cloud=True)
    assert len(calls) == 3
    assert all("private-" not in " ".join(arguments) for arguments, _ in calls)
    assert calls[0][1]["input"] == url.render_as_string(hide_password=False)
    assert "private-" not in json.dumps(result)
