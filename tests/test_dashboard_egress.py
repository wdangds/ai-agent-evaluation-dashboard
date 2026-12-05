"""Egress regressions: shared cache, outages and SQL-side file/history bounds."""

import gzip
import json
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import create_engine, event

from src.dashboard.cache import SCHEMA, SnapshotCache
from src.dashboard.profiles import discovery_profile
from src.dashboard.repository import read_catalog, read_previews
from src.dashboard.views import profile_details
from src.datasets import preview_store
from tests.test_catalog import OLD, entry, report
from tests.test_dashboard import database as database
from tests.test_dashboard import encoded, post_callback


def sections():
    return {key: {"state": "ready", "run_id": "real-run"} for key in ("snapshot", "catalog")}


def test_legacy_seed_discards_unused_smoke_model_payload(tmp_path):
    seed = tmp_path / "snapshot.json"
    saved = {**sections(), "models": {"state": "ready", "models": ["old-smoke-evidence"]}}
    seed.write_text(
        json.dumps(
            {
                "schema": SCHEMA,
                "version": "same",
                "sections": {k: {"fetched_at": 1000, "value": v} for k, v in saved.items()},
            }
        )
    )
    cache = SnapshotCache(lambda: {}, seed=seed, version_loader=lambda: "same", clock=lambda: 1000)
    values, status = cache.get()
    assert values == sections()
    assert status["state"] == "ready"
    assert "models" not in cache.record["sections"]


def test_all_visitors_and_refresh_clicks_share_one_load_and_unchanged_versions_skip_reload():
    now, calls = [1000], []
    version = ["first"]
    cache = SnapshotCache(
        lambda: calls.append("load") or sections(),
        version_loader=lambda: version[0],
        clock=lambda: now[0],
    )
    with ThreadPoolExecutor(max_workers=8) as pool:
        values = list(pool.map(lambda _: cache.get(), range(20)))
    assert len(calls) == 1
    values[0][0]["snapshot"]["run_id"] = "browser mutation"
    assert cache.get()[0]["snapshot"]["run_id"] == "real-run"
    now[0] += 3601
    assert cache.get()[1]["state"] == "ready"
    assert len(calls) == 1  # Only the scalar version check is needed.
    version[0] = "new-publication"
    now[0] += 3601
    cache.get()
    assert len(calls) == 2


def test_database_outage_keeps_real_disk_evidence_labels_staleness_and_backs_off(tmp_path):
    now, calls = [1000], []
    path = tmp_path / "snapshot.json"
    good = SnapshotCache(sections, path=path, clock=lambda: now[0])
    good.get()

    def unavailable():
        calls.append("attempt")
        raise RuntimeError("private connection details must never reach the browser")

    now[0] += 3601
    cache = SnapshotCache(unavailable, path=path, clock=lambda: now[0])
    values, status = cache.get()
    assert values == sections()
    assert status["state"] == "stale" and "saved evidence" in status["message"]
    assert "private" not in json.dumps(status)
    for _ in range(20):
        cache.get()
    assert len(calls) == 1
    now[0] += 301
    cache.get()
    assert len(calls) == 2
    cache.loader = sections
    now[0] += 301
    assert cache.get()[1]["state"] == "ready"


def test_seed_is_only_fallback_and_partial_catalog_failure_does_not_erase_good_evidence(tmp_path):
    seed = tmp_path / "seed.json.gz"
    with gzip.open(seed, "wt") as stream:
        json.dump(
            {
                "schema": SCHEMA,
                "sections": {k: {"fetched_at": 1000, "value": v} for k, v in sections().items()},
            },
            stream,
        )
    broken = sections()
    broken["catalog"]["dataset_previews"] = {"state": "unavailable"}
    cache = SnapshotCache(lambda: broken, seed=seed, clock=lambda: 5000)
    values, status = cache.get()
    assert values["catalog"] == sections()["catalog"]
    assert status["state"] == "stale"


def test_projection_preserves_full_denominators_and_previous_success_but_transfers_only_50_files():
    engine = create_engine("sqlite://")
    preview_store.initialize(engine)
    full = {
        "entry_id": "test",
        "repository": "test/data",
        "revision": OLD,
        "status": "full_profiled",
        "complete_scan": True,
        "coverage": "all_rows_all_supported_manifest_files",
        "manifest_file_count": 70,
        "manifest": [{"path": "must-not-be-transferred"}] * 1000,
        "excluded_files": ["a", "b"],
        "unsupported_files": ["c"],
        "files": [
            {
                "path": f"{i}.json",
                "url": "https://example.org/data",
                "status": "scanned",
                "entire_file_scanned": True,
            }
            for i in range(70)
        ],
    }
    failed = {**full, "status": "error", "reason": "ReadTimeout"}
    with engine.begin() as connection:
        for run_id, row in [("20260101", full), ("20260102", failed)]:
            connection.execute(
                preview_store.runs.insert().values(
                    run_id=run_id,
                    observed_at=run_id,
                    status="complete",
                    report={"records": [row], "counts": {row["status"]: 1}},
                )
            )
            connection.execute(
                preview_store.entries.insert().values(
                    run_id=run_id,
                    entry_id="test",
                    repository="test/data",
                    revision=OLD,
                    record=row,
                )
            )
    statements = []
    event.listen(
        engine, "before_cursor_execute", lambda c, cur, s, p, ctx, many: statements.append(s)
    )
    with engine.connect() as connection:
        result = read_previews(connection)
    row = result["records"][0]
    assert len(row["files"]) == 50
    assert row["scanned_file_count"] == row["file_outcome_count"] == 70
    assert row["excluded_file_count"] == 2 and row["unsupported_file_count"] == 1
    assert row["latest_attempt"]["status"] == "error"
    assert row["evidence_run_id"] == "20260101"
    assert not {"manifest", "unsupported_files", "excluded_files"} & row.keys()
    record = {
        "entry_id": row["entry_id"],
        "repository": row["repository"],
        "revision": row["revision"],
        "content_preview": row,
    }
    profile = discovery_profile(record)
    rendered = encoded(profile_details({"dataset_records": [record]}, profile["unit_key"]))
    assert "70 / 70" in rendered and "70 recorded file outcomes; 50 shown" in rendered
    assert all(s.lstrip().startswith(("SELECT", "PRAGMA")) for s in statements)
    assert not any(s.startswith("SELECT dataset_preview_runs.report ") for s in statements)
    engine.dispose()


def test_compact_catalog_retains_old_versions_and_first_last_seen():
    from src.catalog.store import initialize, persist

    engine = create_engine("sqlite://")
    initialize(engine)
    old = entry("model", "test/model", OLD, origin="search")
    new = entry("model", "test/model", "b" * 40, origin="search")
    persist(engine, report("20260101", [old]))
    persist(engine, report("20260102", [old, new]))
    persist(engine, report("20260103", [new]))
    result = read_catalog(engine)
    rows = {r["revision"]: r for r in result["records"]}
    assert len(rows) == 2
    assert rows[OLD]["first_seen_at"] == "20260101"
    assert rows[OLD]["last_seen_at"] == "20260102"
    assert rows["b" * 40]["first_seen_at"] == "20260102"
    engine.dispose()


def test_actual_dash_refresh_button_does_not_bypass_cache(database):
    from src.app import create_app

    app = create_app(engine=database)
    statements = []
    event.listen(
        database, "before_cursor_execute", lambda c, cur, s, p, ctx, many: statements.append(s)
    )
    first = post_callback(app, "poll", [0, 0])
    queries = len(statements)
    for values in ([1, 0], [1, 1], [0, 0]):
        assert post_callback(app, "poll", values)["snapshot"] == first["snapshot"]
    # An existing browser receives only the status message, not MB of unchanged stores.
    version = first["delivery-version"]["data"]
    unchanged = post_callback(app, "poll", [2, 1], [version])
    assert set(unchanged) == {"data-status"}
    assert len(statements) == queries
