"""Lossless payloads and an opt-in, isolated real PostgreSQL migration test."""

# ruff: noqa: F811

import json
import os
import uuid
from copy import deepcopy

import pytest
from sqlalchemy import create_engine, event, text

from src.evaluation import case_storage as storage
from src.evaluation.compact_database import compact
from src.evaluation.result_store import initialize, persist, totals
from tests.test_result_collection import cohort, complete, reseal  # noqa: F401
from tests.test_scored_evaluation import bundled  # noqa: F401


@pytest.mark.parametrize(
    "row",
    [
        {"item_id": "a", "state": "completed", "passed": True, "input_tokens": 0},
        {"item_id": "a", "error_type": None, "passed": False, "generation_seconds": 1.23456},
        {"custom_future_metric": {"x": [None, False, 4.0, "雪"]}, "output_sha256": "a" * 64},
    ],
)
def test_codec_preserves_absence_null_types_and_extensions(row):
    assert storage.decode(storage.encode(row)) == row
    with pytest.raises(ValueError):
        storage.decode(b"XX" + storage.encode(row)[2:])


@pytest.fixture
def postgres():
    url = os.getenv("TEST_POSTGRES_URL")
    if not url:
        pytest.skip("Set TEST_POSTGRES_URL for the isolated PostgreSQL storage test")
    schema = "case_test_" + uuid.uuid4().hex
    admin = create_engine(url, hide_parameters=True)
    with admin.begin() as c:
        c.exec_driver_sql("CREATE SCHEMA " + schema)
    engine = create_engine(url, hide_parameters=True)

    @event.listens_for(engine, "connect")
    def set_schema(connection, record):
        connection.execute("SET search_path TO " + schema)
        connection.commit()

    try:
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as c:
            c.exec_driver_sql("DROP SCHEMA " + schema + " CASCADE")
        admin.dispose()


def test_postgres_resumable_compaction_replay_and_conflict(
    postgres, complete, tmp_path, monkeypatch
):
    # First create the legacy layout, then publish two immutable snapshots.
    with monkeypatch.context() as patch:
        patch.setattr(storage, "initialize_empty", lambda c: None)
        initialize(postgres)
    persist(postgres, complete)
    other = deepcopy(complete)
    other["report"]["archives"] = [{"path": "another-return.tar.gz", "sha256": "b" * 64}]
    reseal(other)
    persist(postgres, other)
    for b in (complete, other):
        path = tmp_path / "bundles" / b["report"]["collection_id"] / "bundle.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(b))
    from src.evaluation import compact_database

    original = compact_database.vacuum
    with monkeypatch.context() as patch:
        patch.setattr(
            compact_database, "vacuum", lambda e: (_ for _ in ()).throw(RuntimeError("interrupted"))
        )
        with pytest.raises(RuntimeError, match="interrupted"):
            compact(
                postgres, tmp_path / "bundles", tmp_path / "audit", apply=True, max_bytes=10**12
            )
    monkeypatch.setattr(compact_database, "vacuum", original)
    result = compact(
        postgres, tmp_path / "bundles", tmp_path / "audit", apply=True, max_bytes=10**12
    )
    assert result["case_memberships"] == 1200
    assert result["unique_assessments"] == 600
    assert persist(postgres, complete)["stored_totals"]["evaluation_case_memberships"] == 1200
    changed = deepcopy(complete)
    changed["cases"][0]["record_sha256"] = "f" * 64
    reseal(changed)
    with pytest.raises(ValueError, match="finalized output changed"):
        persist(postgres, changed)
    assert totals(postgres)["evaluation_collections"] == 2
    with postgres.connect() as c:
        rows = c.execute(text("SELECT payload FROM evaluation_case_observations")).scalars().all()
        assert sorted(storage.digest(storage.decode(r)) for r in rows) == sorted(
            storage.digest(r) for r in complete["cases"]
        )
    # Reinitializing the schema must not recreate the old case table.
    initialize(postgres)
    with postgres.connect() as c:
        assert c.scalar(text("SELECT to_regclass('evaluation_case_results')")) is None


def test_version_one_payload_remains_readable():
    # A saved payload protects historical data when the codec implementation evolves.
    payload = bytes.fromhex(
        "4a3178da8b3636b13032d789564aad48cc2dc84955d2514a4e2c4ed5350431f2412225a9294a3a698939c5a93a4a691402a5589d6aa5b4d292d2a25425ab6aa50a25abbcd29c9cdada580059733079"
    )
    assert storage.decode(payload) == {
        "model_key": "example",
        "item_id": "case-1",
        "state": "completed",
        "passed": False,
        "record_sha256": "ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff",
        "future": {"x": None},
    }
