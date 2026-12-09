"""Metadata history, exact-revision coverage, partial refresh isolation and real Dash callbacks."""

import json
from copy import deepcopy
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, event, func, select

from src.catalog import discovery
from src.catalog.coverage import annotate, read_snapshot, source_identity
from src.catalog.discovery import entry
from src.catalog.pipeline import promote, publish
from src.catalog.store import entries, initialize, persist, runs, validate
from src.dashboard.data import load_catalog_snapshot
from src.evaluation.execution_bundle import digest
from src.evaluation.result_store import collections, models, samples
from tests.test_dashboard import post_callback

OLD, NEW = "a" * 40, "b" * 40
DATASET = "github:ShishirPatil/gorilla/bfcl-v4"


def seal(report):
    report.pop("report_sha256", None)
    return {**report, "report_sha256": digest(report)}


def report(run_id="20261201", records=None, partial=False):
    return seal(
        {
            "schema": "agent-discovery-catalog-v1",
            "run_id": run_id,
            "observed_at": run_id,
            "status": "partial" if partial else "complete",
            "failures": [{"query": "x", "error_type": "Timeout"}] if partial else [],
            "scope": "Bounded metadata only",
            "records": records or [entry("model", "test/model", OLD, origin="search")],
        }
    )


@pytest.fixture
def database():
    engine = create_engine("sqlite://")
    initialize(engine)
    yield engine
    engine.dispose()


def test_catalog_replay_history_partial_failure_and_identity(database):
    first = report()
    persist(database, first)
    assert persist(database, first)["stored_entries"] == 1
    bad = report("20261203", partial=True)
    persist(database, bad)
    assert read_snapshot(database)["run_id"] == first["run_id"]
    second = report("20261202", [entry("model", "test/model", NEW, origin="search")])
    persist(database, second)
    snapshot = read_snapshot(database)
    assert len(snapshot["records"]) == 2
    assert snapshot["history"][0]["status"] == "partial"
    assert {r["revision"]: r["new_this_refresh"] for r in snapshot["records"]} == {
        OLD: False,
        NEW: True,
    }
    assert all(r["evaluation_status"] == "unknown" for r in snapshot["records"])
    with database.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(runs)) == 3
        assert connection.scalar(select(func.count()).select_from(entries)) == 3
    changed = deepcopy(first)
    changed["scope"] = "changed"
    with pytest.raises(ValueError, match="identity"):
        persist(database, changed)
    with pytest.raises(ValueError, match="replace"):
        persist(database, seal(changed))
    duplicate = deepcopy(first)
    duplicate["records"] *= 2
    with pytest.raises(ValueError, match="duplicate"):
        validate(seal(duplicate))


def imported(engine, *, complete, collection_id, model_sha=OLD, dataset_sha=OLD, captured=10):
    from src.evaluation.result_store import initialize as initialize_results

    initialize_results(engine)
    source = {
        "revision": dataset_sha,
        "units": [
            {
                "url": f"https://raw.githubusercontent.com/ShishirPatil/gorilla/{dataset_sha}/berkeley-function-call-leaderboard/bfcl_eval/data/BFCL_v4_multiple.json"
            }
        ],
    }
    # Synthetic database rows exercise reading only; no fixture is published externally.
    with engine.begin() as connection:
        if (
            connection.scalar(select(samples.c.freeze_id).where(samples.c.freeze_id == dataset_sha))
            is None
        ):
            connection.execute(samples.insert().values(freeze_id=dataset_sha, definition={}))
        connection.execute(
            collections.insert().values(
                collection_id=collection_id,
                freeze_id=dataset_sha,
                cohort_id="test",
                imported_at="now",
                complete=complete,
                captured_cases=captured,
                report={
                    "collection_id": collection_id,
                    "freeze_id": dataset_sha,
                    "scorer_id": "test-scorer",
                    "sample": {"source": source, "categories": ["multiple"]},
                },
            )
        )
        connection.execute(
            models.insert().values(
                collection_id=collection_id,
                model_key="test",
                model_id="test/model",
                revision=model_sha,
                execution_id="test",
                summary={
                    "status": "complete" if complete else "incomplete",
                    "coverage": 1 if complete else 0.1,
                    "accuracy": 0.0 if complete else None,
                    "states": {"completed": captured},
                },
            )
        )


def test_coverage_requires_complete_scored_pair_exact_versions_and_no_mirror_equivalence(database):
    rows = [entry("model", "test/model", sha, origin="search") for sha in (OLD, NEW)] + [
        entry("dataset", DATASET, OLD, origin="profile_pin"),
        entry("dataset", DATASET, NEW, origin="weekly_head"),
        entry("dataset", "gorilla-llm/Berkeley-Function-Calling-Leaderboard", OLD, origin="search"),
    ]
    persist(database, report(records=rows))
    imported(database, complete=False, collection_id="partial")
    snapshot = read_snapshot(database)
    assert sum(r["evaluation_status"] == "partially_evaluated" for r in snapshot["records"]) == 2
    assert not any(r["evaluation_status"] == "evaluated" for r in snapshot["records"])
    imported(database, complete=True, collection_id="complete")
    imported(database, complete=False, collection_id="later-partial", captured=2)
    snapshot = read_snapshot(database)
    status = {(r["kind"], r["repository"], r["revision"]): r for r in snapshot["records"]}
    assert status[("model", "test/model", OLD)]["evaluation_status"] == "evaluated"
    assert status[("model", "test/model", NEW)]["evaluation_status"] == "not_evaluated"
    assert status[("model", "test/model", NEW)]["evaluated_other_revision"]
    assert status[("dataset", DATASET, OLD)]["completed_counterparts"] == 1
    assert status[("dataset", DATASET, NEW)]["completed_counterparts"] == 0
    assert (
        status[("dataset", "gorilla-llm/Berkeley-Function-Calling-Leaderboard", OLD)][
            "evaluation_status"
        ]
        == "not_evaluated"
    )
    assert snapshot["coverage"][0]["accuracy"] == 0.0
    assert len(snapshot["coverage"]) == 1
    # Coverage remains an exact-revision database property even though run inspection was removed.
    assert status[("dataset", DATASET, OLD)]["completed_counterparts"] == 1


def test_smoke_and_profiling_are_not_scored_evaluation_and_missing_evidence_is_unknown():
    rows = [
        entry("dataset", DATASET, OLD, origin="profile_pin"),
        entry("model", "test/model", OLD, origin="gpu_smoke_pass"),
    ]
    values = annotate(rows, [], {(DATASET, OLD)})
    assert all(r["evaluation_status"] == "not_evaluated" for r in values)
    assert values[0]["profile_status"] == "profiled"
    assert all(r["evaluation_status"] == "unknown" for r in annotate(rows, None, None))
    assert all(r["completed_counterparts"] is None for r in annotate(rows, None, None))
    assert (
        source_identity(
            {"revision": OLD, "units": [{"url": "https://wrong.example/source"}]},
            json.loads(discovery.CONFIG.read_text()),
        )
        is None
    )


def test_catalog_dashboard_callback_and_database_read_only(database):
    from src.app import create_app

    imported(database, complete=False, collection_id="empty", captured=0)
    persist(database, report())
    statements = []
    event.listen(
        database,
        "before_cursor_execute",
        lambda conn, cursor, statement, params, context, many: statements.append(statement),
    )
    snapshot = read_snapshot(database)
    assert snapshot["records"][0]["evaluation_status"] == "not_evaluated"
    assert not any(
        s.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE", "CREATE", "ALTER"))
        for s in statements
    )
    app = create_app(engine=database)
    refreshed = post_callback(app, "poll", [0, 0])
    assert refreshed["catalog-snapshot"]["data"]["state"] == "ready"
    rendered = post_callback(app, "catalog-status", [snapshot, "all", None])
    selected = rendered["model-profile-select"]["value"]
    detail = post_callback(app, "model-profile-select", [snapshot, selected])
    assert "test/model" in json.dumps(detail)
    assert "model-profile-summary" in json.dumps(detail)
    assert "Unevaluated checkpoints" not in json.dumps(detail)
    styles = post_callback(app, "view", ["catalog"])
    assert styles["catalog-page"]["style"]["display"] == "block"
    assert styles["performance-page"]["style"]["display"] == "none"


def test_partial_or_failed_database_publication_never_promotes(tmp_path, monkeypatch):
    from src.orchestration import catalog_flow as workflow

    path = tmp_path / "partial.json"
    path.write_text(json.dumps(report(partial=True)))
    pointer = tmp_path / "latest_complete.json"
    pointer.write_text("unchanged")
    with pytest.raises(RuntimeError, match="partial"):
        promote(path, tmp_path)
    assert pointer.read_text() == "unchanged"
    path.write_text(json.dumps(report()))
    monkeypatch.setattr(
        workflow,
        "publish_catalog",
        lambda *args: (_ for _ in ()).throw(RuntimeError("database failed")),
    )
    monkeypatch.setattr(
        workflow,
        "promote_catalog",
        lambda *args: pytest.fail("must not promote before publication"),
    )
    with pytest.raises(RuntimeError, match="database failed"):
        workflow.catalog_flow.fn(target="hosted", report_path=str(path))
    monkeypatch.setattr(
        "src.catalog.pipeline.database",
        lambda target: (_ for _ in ()).throw(RuntimeError("postgresql://secret")),
    )
    with pytest.raises(RuntimeError) as error:
        publish(path, "hosted")
    assert "secret" not in str(error.value)


def test_public_discovery_bounded_queries_heads_and_failure_receipt(tmp_path, monkeypatch):
    pins = [
        entry("model", "test/model", OLD, origin="reviewed_pin"),
        entry("dataset", "test/dataset", OLD, origin="profile_pin"),
    ]
    monkeypatch.setattr(discovery, "curated_entries", lambda: pins)
    calls = []

    class API:
        def list_models(self, **params):
            calls.append(params)
            assert params["limit"] == 2
            return [
                SimpleNamespace(
                    id="test/model",
                    sha=NEW,
                    safetensors={"total": 1_000_000_000},
                    private=False,
                    gated=False,
                    card_data={"license": "mit"},
                )
            ]

        def list_datasets(self, **params):
            assert params["limit"] == 3
            return [SimpleNamespace(id="test/dataset", sha=NEW, card_data={}, gated=False)]

        def model_info(self, repository):
            return self.list_models(limit=2)[0]

        def dataset_info(self, repository):
            raise RuntimeError("do not expose this upstream exception")

    config = json.loads(discovery.CONFIG.read_text())
    config.update(model_limit_per_query=2, dataset_limit_per_query=3)
    path = tmp_path / "config.json"
    path.write_text(json.dumps(config))
    result = discovery.collect(path, api=API())
    assert len(calls) == 12
    assert result["status"] == "partial"
    assert len(result["records"]) == 4
    assert "do not expose" not in json.dumps(result)
    validate(result)


def test_unavailable_catalog_has_safe_error_and_empty_differs(database):
    assert read_snapshot(database)["state"] == "empty"
    missing = create_engine("sqlite://")
    assert load_catalog_snapshot(missing)["state"] == "unavailable"
    missing.dispose()


def test_github_head_uses_workflow_token_only_on_known_endpoint_and_never_stores_it(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("GITHUB_TOKEN", "synthetic-token-not-a-credential")
    monkeypatch.setattr(
        discovery, "curated_entries", lambda: [entry("dataset", DATASET, OLD, origin="pin")]
    )
    monkeypatch.setattr("src.models.discovery.collect_catalog", lambda *args: ([], [], []))

    class API:
        def list_datasets(self, **kwargs):
            return []

    calls = []

    def get(url, **kwargs):
        calls.append((url, kwargs))
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"sha": NEW})

    result = discovery.collect(api=API(), get=get)
    assert result["status"] == "complete"
    assert (
        len(calls) == 1
        and calls[0][0] == "https://api.github.com/repos/ShishirPatil/gorilla/commits/main"
    )
    assert calls[0][1]["headers"]["Authorization"] == "Bearer synthetic-token-not-a-credential"
    assert "synthetic-token" not in json.dumps(result)


def test_discovery_tracks_independent_configured_github_repositories(monkeypatch):
    pins = [
        entry(
            "dataset",
            f"github:{repo}/tasks",
            OLD,
            origin="pin",
            source={
                "provider": "github",
                "repository": repo,
                "path": path,
                "head_ref": ref,
            },
        )
        for repo, path, ref in [
            ("team/first", "benchmarks/tasks", "release"),
            ("lab/second", "data", "HEAD"),
        ]
    ]
    monkeypatch.setattr(discovery, "curated_entries", lambda: pins)
    monkeypatch.setattr("src.models.discovery.collect_catalog", lambda *args: ([], [], []))
    calls = []

    def get(url, **kwargs):
        calls.append(url)
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"sha": NEW})

    result = discovery.collect(api=SimpleNamespace(list_datasets=lambda **kwargs: []), get=get)
    assert result["status"] == "complete"
    assert set(calls) == {
        "https://api.github.com/repos/team/first/commits/release",
        "https://api.github.com/repos/lab/second/commits/HEAD",
    }
    heads = {r["repository"]: r for r in result["records"] if r["revision"] == NEW}
    assert heads["github:team/first/tasks"]["source_url"].endswith(f"/{NEW}/benchmarks/tasks")
    assert heads["github:lab/second/tasks"]["source_url"].endswith(f"/{NEW}/data")


def test_evaluation_cache_paths_do_not_become_upstream_dataset_paths():
    from src.datasets.sources import DatasetSource

    source = DatasetSource.from_config(
        {
            "repository": "publisher/data",
            "source": {"kind": "cached_huggingface", "path": "data/raw/local-cache.json"},
        }
    )
    assert source.path == ""
    assert source.web_url(NEW) == f"https://huggingface.co/datasets/publisher/data/tree/{NEW}"
