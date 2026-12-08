"""Small read models for the website; sealed pipeline reports stay in PostgreSQL.

Do not use these display projections for ingestion, replay or integrity verification.
Those operations continue to use the complete, immutable reports and validators.
"""

import json
from collections import Counter
from dataclasses import dataclass, field
from functools import cached_property

from sqlalchemy import JSON, case, cast, func, inspect, select, type_coerce
from sqlalchemy.dialects.postgresql import JSONB, JSONPATH

from src.catalog.coverage import annotate, scored_coverage
from src.catalog.discovery import CONFIG, curated_entries
from src.catalog.normalized import read_records as read_normalized_records
from src.catalog.normalized import revision as normalized_revision
from src.catalog.store import entries, runs
from src.datasets import preview_store, quality_store
from src.datasets.profile_store import profiles
from src.evaluation.execution_bundle import digest


@dataclass
class DashboardRepository:
    """Lazy, read-only website boundary; never invokes ingestion or orchestration."""

    engine: object = field(default=None, repr=False)
    local_compose: bool = False
    hosted: bool = False

    @cached_property
    def connection_engine(self):
        from src.dashboard.data import dashboard_engine

        return (
            self.engine
            if self.engine is not None
            else dashboard_engine(self.local_compose, self.hosted)
        )

    def snapshot(self):
        from src.dashboard.data import load_catalog_snapshot, load_snapshot

        return {
            "snapshot": load_snapshot(self.connection_engine),
            "catalog": load_catalog_snapshot(self.connection_engine),
        }

    def version(self):
        return read_version(self.connection_engine)


FILE_LIMIT = 50
PREVIEW_FIELDS = (
    "entry_id",
    "repository",
    "revision",
    "status",
    "reason",
    "coverage",
    "complete_scan",
    "metrics",
    "manifest_file_count",
    "manifest_sha256",
    "profile_id",
)


def read_version(engine):
    """A few scalar IDs replace full hourly reads when no pipeline has published."""
    from src.datasets.profile_store import runs as profile_runs
    from src.evaluation.result_store import collections

    with engine.connect() as connection:
        names = set(inspect(connection).get_table_names())
        columns = [
            select(func.max(table.c[column])).scalar_subquery().label(table.name)
            for table, column in (
                (profile_runs, "run_id"),
                (runs, "run_id"),
                (preview_store.runs, "run_id"),
                (quality_store.runs, "run_id"),
                (collections, "imported_at"),
            )
            if table.name in names
        ]
        row = connection.execute(select(*columns)).mappings().one() if columns else {}
        core_revision = normalized_revision(connection)
    return digest({"tables": sorted(names), "latest": dict(row), "core": core_revision})


def array_length(connection, value):
    if connection.dialect.name == "postgresql":
        return func.coalesce(func.jsonb_array_length(cast(value, JSONB)), 0)
    return func.coalesce(func.json_array_length(value), 0)


def preview_projection(connection, record):
    """Bound file lists inside SQL, before they cross the database connection."""
    fields = [record[key].label(key) for key in PREVIEW_FIELDS]
    if connection.dialect.name == "postgresql":
        value = cast(record, JSONB)
        files = type_coerce(
            func.jsonb_path_query_array(value, cast(f"$.files[0 to {FILE_LIMIT - 1}]", JSONPATH)),
            JSON,
        )
        scanned = func.jsonb_array_length(
            func.jsonb_path_query_array(
                value, cast("$.files[*] ? (@.entire_file_scanned == true)", JSONPATH)
            )
        )
    else:
        # SQLite supports the same projection for offline regression tests.
        items = func.json_each(record["files"]).table_valued("key", "value")
        files = type_coerce(
            select(func.json_group_array(func.json(items.c.value)))
            .where(items.c.key < FILE_LIMIT)
            .scalar_subquery(),
            JSON,
        )
        scanned = (
            select(func.count())
            .select_from(items)
            .where(func.json_extract(items.c.value, "$.entire_file_scanned") == 1)
            .scalar_subquery()
        )
    return fields + [
        files.label("files"),
        scanned.label("scanned_file_count"),
        *[
            array_length(connection, record[key]).label(name)
            for key, name in (
                ("files", "file_outcome_count"),
                ("excluded_files", "excluded_file_count"),
                ("unsupported_files", "unsupported_file_count"),
            )
        ],
    ]


def read_previews(connection):
    """Retain best exact-version evidence and latest-attempt status, without manifests."""
    er, rr = preview_store.entries, preview_store.runs
    if rr.name not in set(inspect(connection).get_table_names()):
        return {"state": "empty", "records": []}
    latest = (
        connection.execute(
            select(rr.c.run_id, rr.c.observed_at, rr.c.report["counts"].label("counts"))
            .where(rr.c.status == "complete")
            .order_by(rr.c.run_id.desc())
            .limit(1)
        )
        .mappings()
        .first()
    )
    if latest is None:
        return {"state": "empty", "records": []}
    attempts = dict(
        connection.execute(
            select(er.c.entry_id, er.c.record["status"].as_string()).where(
                er.c.run_id == latest["run_id"]
            )
        ).all()
    )
    rank = case(
        (
            er.c.record["status"].as_string().in_(["full_profiled", "full_profiled_with_findings"]),
            0,
        ),
        (er.c.record["status"].as_string() == "sample_profiled", 1),
        (er.c.record["status"].as_string() == "schema_preview", 2),
        (er.c.record["status"].as_string() == "existing_full_profile", 3),
        else_=4,
    )
    ranked = (
        select(
            er.c.record,
            rr.c.run_id,
            rr.c.observed_at,
            func.row_number()
            .over(partition_by=er.c.entry_id, order_by=(rank, rr.c.run_id.desc()))
            .label("position"),
        )
        .join(rr, rr.c.run_id == er.c.run_id)
        .where(rr.c.status == "complete", er.c.entry_id.in_(list(attempts)))
        .subquery()
    )
    rows = (
        connection.execute(
            select(
                *preview_projection(connection, ranked.c.record),
                ranked.c.run_id.label("evidence_run_id"),
                ranked.c.observed_at.label("evidence_observed_at"),
            ).where(ranked.c.position == 1)
        )
        .mappings()
        .all()
    )
    reasons = dict(
        connection.execute(
            select(er.c.entry_id, er.c.record["reason"].as_string()).where(
                er.c.run_id == latest["run_id"]
            )
        ).all()
    )
    records = []
    for saved in rows:
        row = dict(saved)
        row["files"] = row["files"] or []
        if row["evidence_run_id"] != latest["run_id"]:
            row["latest_attempt"] = {
                "run_id": latest["run_id"],
                "observed_at": latest["observed_at"],
                "status": attempts[row["entry_id"]],
                "reason": reasons[row["entry_id"]],
            }
        records.append(row)
    return {
        "state": "ready",
        "run_id": latest["run_id"],
        "observed_at": latest["observed_at"],
        "latest_attempt_counts": latest["counts"],
        "counts": dict(Counter(r["status"] for r in records)),
        "records": records,
    }


def read_catalog(engine):
    """One latest record per artifact in SQL; history length cannot multiply payloads."""
    with engine.connect() as connection:
        latest = (
            connection.execute(
                select(
                    runs.c.run_id,
                    runs.c.observed_at,
                    runs.c.report["scope"].as_string().label("scope"),
                )
                .where(runs.c.status == "complete")
                .order_by(runs.c.run_id.desc())
                .limit(1)
            )
            .mappings()
            .first()
        )
        history = [
            dict(r)
            for r in connection.execute(
                select(runs.c.run_id, runs.c.observed_at, runs.c.status)
                .order_by(runs.c.run_id.desc())
                .limit(8)
            ).mappings()
        ]
        if latest is None:
            return {"state": "empty", "history": history}
        core_revision = normalized_revision(connection)
        if core_revision:
            records = read_normalized_records(connection, latest["observed_at"])
        else:
            records = read_legacy_records(connection, latest)
        evidence = scored_coverage(connection, json.loads(CONFIG.read_text()))
        profiled = None
        if profiles.name in set(inspect(connection).get_table_names()):
            sources = {
                r["profile_source_key"]: r["repository"]
                for r in curated_entries()
                if r.get("profile_source_key")
            }
            profiled = {
                (repository or sources.get(key), sha)
                for key, repository, sha in connection.execute(
                    select(
                        profiles.c.profile["spec"]["source_key"].as_string(),
                        profiles.c.profile["spec"]["repository"].as_string(),
                        profiles.c.profile["spec"]["revision"].as_string(),
                    )
                )
                if repository or key in sources
            }
        try:
            with connection.begin_nested():
                previews = read_previews(connection)
        except Exception:
            previews = {"state": "unavailable", "records": []}
        try:
            with connection.begin_nested():
                quality = quality_store.read_snapshot(connection)
        except Exception:
            quality = {"state": "unavailable", "records": []}
    records = annotate(records, evidence, profiled)
    if core_revision:
        for row in records:
            row["_metadata_source"] = "core"
    return {
        "state": "ready",
        **dict(latest),
        "history": history,
        "metadata_backend": "core" if core_revision else "legacy",
        "metadata_revision": core_revision,
        "records": records,
        "evaluation_evidence_state": "unavailable" if evidence is None else "ready",
        "profile_evidence_state": "unavailable" if profiled is None else "ready",
        "coverage": evidence or [],
        "dataset_previews": previews,
        "dataset_quality": quality,
    }


def read_legacy_records(connection, latest):
    """Compatibility for SQLite checks and installations not yet migrated to core."""
    ranked = (
        select(
            entries.c.record,
            func.min(runs.c.observed_at).over(partition_by=entries.c.entry_id).label("first_seen"),
            runs.c.observed_at.label("last_seen"),
            func.row_number()
            .over(partition_by=entries.c.entry_id, order_by=runs.c.run_id.desc())
            .label("position"),
        )
        .join(runs, runs.c.run_id == entries.c.run_id)
        .where(runs.c.status == "complete")
        .subquery()
    )
    return [
        {
            **r["record"],
            "first_seen_at": r["first_seen"],
            "last_seen_at": r["last_seen"],
            "new_this_refresh": r["first_seen"] == latest["observed_at"],
        }
        for r in connection.execute(select(ranked).where(ranked.c.position == 1)).mappings()
    ]
