"""Focused PostgreSQL constraints/trigger check. All synthetic writes roll back."""

import json
import os
from contextlib import nullcontext

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from src.catalog.discovery import entry
from src.catalog.normalized import read_records
from src.dashboard.datasets import merge_snapshot
from src.dashboard.repository import read_version
from src.db import Database
from src.evaluation.execution_bundle import digest
from src.warehouse import register_profile_spec


@pytest.mark.skipif(
    os.getenv("WAREHOUSE_TEST_TARGET") != "local-compose", reason="Opt-in local PostgreSQL check"
)
def test_custom_profile_source_reaches_core_and_cannot_reassign_an_existing_source_key():
    engine = Database("local-compose").engine()
    try:
        with engine.connect() as c:
            transaction = c.begin()
            try:
                spec = {
                    "repository": "github:test/configurable/tasks",
                    "revision": "a" * 40,
                    "source_key": "test_configurable",
                    "source": {
                        "provider": "github",
                        "repository": "test/configurable",
                        "path": "data",
                    },
                }
                register_profile_spec(c, spec)
                profile = {
                    "spec": spec,
                    "metrics": {"rows_seen": 2, "duplicate_initial_input_rows": 1},
                }
                c.execute(
                    text(
                        "INSERT INTO public.dataset_profile_versions VALUES ('test-configurable-profile','test','test-configurable-unit',CAST(:payload AS json))"
                    ),
                    {"payload": json.dumps(profile)},
                )
                measured = c.execute(
                    text(
                        "SELECT r.repository,p.rows_scanned FROM core.dataset_profiles p JOIN core.versions v USING(version_id) JOIN core.repositories r USING(repository_id) WHERE p.bundle_profile_id='test-configurable-profile'"
                    )
                ).one()
                assert measured.repository == spec["repository"] and measured.rows_scanned == 2
                with pytest.raises(ValueError, match="already bound"), c.begin_nested():
                    register_profile_spec(
                        c,
                        {
                            **spec,
                            "repository": "test/different",
                            "source": {"provider": "huggingface", "repository": "test/different"},
                        },
                    )
            finally:
                transaction.rollback()
    finally:
        engine.dispose()


@pytest.mark.skipif(
    os.getenv("WAREHOUSE_TEST_TARGET") != "local-compose", reason="Opt-in local PostgreSQL check"
)
def test_normalized_catalog_triggers_constraints_and_measurements():
    engine = Database("local-compose").engine()
    try:
        with engine.connect() as c:
            transaction = c.begin()
            try:
                for repository in ("test/schema", 'test/naïve-"quoted"'):
                    assert c.scalar(
                        text("SELECT core.version_key('dataset',:repo,:sha)"),
                        dict(repo=repository, sha="a" * 40),
                    ) == digest(dict(kind="dataset", repository=repository, revision="a" * 40))
                dataset = entry(
                    "dataset",
                    "test/schema",
                    "a" * 40,
                    origin="test",
                    title_reported="New metadata",
                    license_reported=["one", "two"],
                    languages_reported=["en", "en"],
                )
                model = entry(
                    "model",
                    "test/schema",
                    "a" * 40,
                    origin="test",
                    family_group="Test family",
                    parameter_count_reported=123,
                )
                for run_id in ("warehouse-test-2", "warehouse-test-1"):
                    c.execute(
                        text(
                            "INSERT INTO discovery_catalog_runs VALUES (:id,'2026-12-06','complete','{}')"
                        ),
                        {"id": run_id},
                    )
                for row in (dataset, model):
                    c.execute(
                        text(
                            "INSERT INTO discovery_catalog_entries VALUES (:run,:id,:kind,:repo,:sha,CAST(:payload AS json))"
                        ),
                        dict(
                            run="warehouse-test-2",
                            id=row["entry_id"],
                            kind=row["kind"],
                            repo=row["repository"],
                            sha=row["revision"],
                            payload=json.dumps(row),
                        ),
                    )
                c.execute(
                    text(
                        "INSERT INTO discovery_catalog_entries VALUES (:run,:id,'dataset',:repo,:sha,CAST(:payload AS json))"
                    ),
                    dict(
                        run="warehouse-test-1",
                        id=dataset["entry_id"],
                        repo=dataset["repository"],
                        sha=dataset["revision"],
                        payload=json.dumps({**dataset, "title_reported": "Old metadata"}),
                    ),
                )
                assert (
                    c.scalar(
                        text("SELECT title FROM core.versions WHERE version_id=:id"),
                        {"id": dataset["entry_id"]},
                    )
                    == "New metadata"
                )
                assert (
                    c.scalar(
                        text("SELECT count(*) FROM core.version_licenses WHERE version_id=:id"),
                        {"id": dataset["entry_id"]},
                    )
                    == 2
                )
                assert (
                    c.scalar(
                        text("SELECT count(*) FROM core.dataset_languages WHERE version_id=:id"),
                        {"id": dataset["entry_id"]},
                    )
                    == 1
                )
                assert (
                    c.scalar(
                        text(
                            "SELECT parameter_count FROM core.model_versions WHERE version_id=:id"
                        ),
                        {"id": model["entry_id"]},
                    )
                    == 123
                )
                preview = {
                    "status": "full_profiled",
                    "coverage": "all_rows_all_supported_manifest_files",
                    "complete_scan": True,
                    "metrics": {
                        "rows_scanned": 100,
                        "initial_input_tokens": {"p95": 88.5},
                        "duplicate_initial_input_rows": 2,
                        "recognized_input_rows": 80,
                    },
                }
                c.execute(
                    text(
                        "INSERT INTO dataset_preview_runs VALUES ('warehouse-test','2026-12-06','complete','{}')"
                    )
                )
                c.execute(
                    text(
                        "INSERT INTO dataset_preview_entries VALUES ('warehouse-test',:id,:repo,:sha,CAST(:payload AS json))"
                    ),
                    dict(
                        id=dataset["entry_id"],
                        repo=dataset["repository"],
                        sha=dataset["revision"],
                        payload=json.dumps(preview),
                    ),
                )
                c.execute(
                    text(
                        "SELECT core.sync_preview('warehouse-test',:id,:repo,:sha,CAST(:payload AS jsonb))"
                    ),
                    dict(
                        id=dataset["entry_id"],
                        repo=dataset["repository"],
                        sha=dataset["revision"],
                        payload=json.dumps(preview),
                    ),
                )
                measured = c.execute(
                    text(
                        "SELECT rows_scanned,input_tokens_p95,repeated_input_percent FROM core.profile_measurements WHERE version_id=:id"
                    ),
                    {"id": dataset["entry_id"]},
                ).one()
                assert measured.rows_scanned == 100 and measured.input_tokens_p95 == 88.5
                assert float(measured.repeated_input_percent) == 2.5
                # A repeated sync must not create another profile observation.
                assert (
                    c.scalar(
                        text("SELECT count(*) FROM core.dataset_profiles WHERE version_id=:id"),
                        {"id": dataset["entry_id"]},
                    )
                    == 1
                )
                c.execute(
                    text(
                        "INSERT INTO core.dataset_reviews (version_id,decision,mapping_status,mapping_scope,rationale,summary,limitations,next_step,reviewed_on,review_sha256) VALUES (:id,'candidate','mapped','documented_tasks','test',NULL,NULL,NULL,'2026-12-06','test')"
                    ),
                    {"id": dataset["entry_id"]},
                )
                c.execute(
                    text("INSERT INTO core.dataset_capabilities VALUES (:id,'single_call')"),
                    {"id": dataset["entry_id"]},
                )
                for capability in ("single_call", "nonexistent-capability"):
                    with pytest.raises(IntegrityError), c.begin_nested():
                        c.execute(
                            text("INSERT INTO core.dataset_capabilities VALUES (:id,:cap)"),
                            dict(id=dataset["entry_id"], cap=capability),
                        )
                assert (
                    c.scalar(
                        text(
                            "SELECT count(*) FROM pg_tables WHERE schemaname='core' AND NOT rowsecurity"
                        )
                    )
                    == 0
                )
                # The read projection and browser merge must preserve SQL values
                # even when the bundled review configuration says something else.
                toolace = c.scalar(
                    text(
                        "SELECT v.version_id FROM core.versions v JOIN core.repositories r USING(repository_id) WHERE r.repository='Team-ACE/ToolACE' LIMIT 1"
                    )
                )
                c.execute(
                    text(
                        "UPDATE core.dataset_reviews SET summary='SQL-only summary' WHERE version_id=:id"
                    ),
                    {"id": toolace},
                )
                c.execute(
                    text("DELETE FROM core.dataset_capabilities WHERE version_id=:id"),
                    {"id": toolace},
                )
                c.execute(
                    text("INSERT INTO core.dataset_capabilities VALUES (:id,'single_call')"),
                    {"id": toolace},
                )
                projected = read_records(c, "2026-12-06")
                registered = next(r for r in projected if r["repository"] == "nvidia/When2Call")
                assert registered["title_reported"] == "When2Call"
                assert registered["license_reported"] == "CC-BY-4.0"
                assert len(registered["splits_reported"]) == 4
                smollm = next(
                    r for r in projected if r["repository"] == "HuggingFaceTB/SmolLM2-1.7B-Instruct"
                )
                assert smollm["family_mapping_status"] == "supported_declared_lineage"
                assert (
                    c.scalar(
                        text("SELECT metadata_run_id FROM core.versions WHERE version_id=:id"),
                        {"id": registered["entry_id"]},
                    )
                    is None
                )
                row = next(r for r in projected if r["entry_id"] == toolace)
                assert row["documentation_review"]["summary"] == "SQL-only summary"
                assert row["documentation_review"]["capability_mapping"]["capabilities"] == [
                    "single_call"
                ]
                merged = merge_snapshot(
                    {"state": "ready", "units": []},
                    {"state": "ready", "metadata_backend": "core", "records": [row]},
                )
                assert (
                    merged["dataset_records"][0]["documentation_review"]["summary"]
                    == "SQL-only summary"
                )
                assert merged["dataset_records"][0]["documentation_review"]["capability_mapping"][
                    "capabilities"
                ] == ["single_call"]
                assert (
                    next(r for r in projected if r["entry_id"] == model["entry_id"])[
                        "parameter_count_reported"
                    ]
                    == 123
                )

                class BoundEngine:
                    def connect(self):
                        return nullcontext(c)

                before = read_version(BoundEngine())
                c.execute(
                    text(
                        "UPDATE core.catalog_state SET revision='review-only-test' WHERE singleton"
                    )
                )
                assert read_version(BoundEngine()) != before
            finally:
                transaction.rollback()
    finally:
        engine.dispose()
