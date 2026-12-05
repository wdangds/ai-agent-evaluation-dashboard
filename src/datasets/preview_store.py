"""Append-only dataset preview inventories, separate from full-file profiles and scored results."""

from sqlalchemy import JSON, Column, ForeignKey, MetaData, Table, Text, func, select, text

from src.catalog.discovery import revision
from src.config import PROJECT_ROOT
from src.datasets.profile_store import insert_for
from src.evaluation.execution_bundle import digest, sha256

metadata = MetaData()
migrations = Table(
    "dataset_preview_migrations",
    metadata,
    Column("version", Text, primary_key=True),
    Column("sha256", Text, nullable=False),
)
runs = Table(
    "dataset_preview_runs",
    metadata,
    Column("run_id", Text, primary_key=True),
    Column("observed_at", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("report", JSON, nullable=False),
)
entries = Table(
    "dataset_preview_entries",
    metadata,
    Column("run_id", Text, ForeignKey("dataset_preview_runs.run_id"), primary_key=True),
    Column("entry_id", Text, primary_key=True),
    Column("repository", Text, nullable=False),
    Column("revision", Text, nullable=False),
    Column("record", JSON, nullable=False),
)
SCHEMA = PROJECT_ROOT / "migrations/009_dataset_previews.sql"
RLS = PROJECT_ROOT / "migrations/010_supabase_preview_rls.sql"
TABLES = (migrations, runs, entries)


def verify_schema(connection, *, supabase=False):
    for version, path in [("009", SCHEMA)] + ([("010", RLS)] if supabase else []):
        if connection.scalar(
            select(migrations.c.sha256).where(migrations.c.version == version)
        ) != sha256(path):
            raise ValueError("Initialize the expected preview schema first")
    if supabase:
        names = [table.name for table in TABLES]
        protected = (
            connection.execute(
                text(
                    "SELECT relname FROM pg_class JOIN pg_namespace ON pg_namespace.oid = relnamespace "
                    "WHERE nspname = 'public' AND relrowsecurity AND relname = ANY(:names)"
                ),
                {"names": names},
            )
            .scalars()
            .all()
        )
        policies = connection.scalar(
            text(
                "SELECT count(*) FROM pg_policies WHERE schemaname = 'public' AND tablename = ANY(:names)"
            ),
            {"names": names},
        )
        if set(protected) != set(names) or policies:
            raise ValueError("Preview tables require RLS without browser policies")


def initialize(engine, *, supabase=False):
    with engine.begin() as connection:
        for statement in SCHEMA.read_text().split(";"):
            if statement.strip():
                connection.exec_driver_sql(statement)
        for version, path in [("009", SCHEMA)] + ([("010", RLS)] if supabase else []):
            prior = connection.scalar(
                select(migrations.c.sha256).where(migrations.c.version == version)
            )
            if prior is not None and prior != sha256(path):
                raise ValueError("Applied preview migration checksum changed")
            if version == "010" and prior is None:
                for statement in path.read_text().split(";"):
                    if statement.strip():
                        connection.exec_driver_sql(statement)
            connection.execute(
                insert_for(engine, migrations)
                .values(version=version, sha256=sha256(path))
                .on_conflict_do_nothing()
            )
        verify_schema(connection, supabase=supabase)


def validate(report):
    if report.get("schema") != "agent-dataset-previews-v1" or report.get("status") != "complete":
        raise ValueError("Invalid preview report")
    if digest({k: v for k, v in report.items() if k != "report_sha256"}) != report.get(
        "report_sha256"
    ):
        raise ValueError("Preview report identity mismatch")
    expected = report.get("expected_entry_ids", [])
    rows = report.get("records", [])
    if not expected or len(set(expected)) != len(expected) or len(rows) != len(expected):
        raise ValueError("Preview inventory incomplete")
    seen = set()
    for row in rows:
        identity = {"kind": "dataset", **{k: row[k] for k in ("repository", "revision")}}
        if (
            not revision(row["revision"])
            or digest(identity) != row["entry_id"]
            or row["entry_id"] in seen
        ):
            raise ValueError("Invalid preview source identity")
        seen.add(row["entry_id"])
        if row.get("status") not in {
            "sample_profiled",
            "schema_preview",
            "existing_full_profile",
            "deferred",
            "error",
        }:
            raise ValueError("Invalid dataset preview status")
        if row["status"] == "sample_profiled":
            metrics = row.get("metrics", {})
            if not 1 <= metrics.get("sample_rows", 0) <= report["policy"][
                "max_rows_per_dataset"
            ] or not row.get("profile_id"):
                raise ValueError("Invalid sampled profile coverage")
            if row.get("coverage") != "bounded_nonrandom_preview":
                raise ValueError("Preview must not claim full coverage")
    if seen != set(expected):
        raise ValueError("Preview inventory identity mismatch")
    from collections import Counter

    if dict(Counter(r["status"] for r in rows)) != report["counts"]:
        raise ValueError("Preview outcome counts mismatch")


def persist(engine, report, *, supabase=False):
    validate(report)
    with engine.begin() as connection:
        verify_schema(connection, supabase=supabase)
        old = connection.scalar(select(runs.c.report).where(runs.c.run_id == report["run_id"]))
        if old is not None and old != report:
            raise ValueError("Refusing to replace a preview run")
        connection.execute(
            insert_for(engine, runs)
            .values(
                run_id=report["run_id"],
                observed_at=report["observed_at"],
                status=report["status"],
                report=report,
            )
            .on_conflict_do_nothing()
        )
        connection.execute(
            insert_for(engine, entries)
            .values(
                [
                    {
                        "run_id": report["run_id"],
                        **{k: row[k] for k in ("entry_id", "repository", "revision")},
                        "record": row,
                    }
                    for row in report["records"]
                ]
            )
            .on_conflict_do_nothing()
        )
        count = connection.scalar(
            select(func.count()).select_from(entries).where(entries.c.run_id == report["run_id"])
        )
        if count != len(report["records"]):
            raise ValueError("Stored preview inventory mismatch")
    return {
        "run_id": report["run_id"],
        "status": report["status"],
        "stored_entries": count,
        "publication": "verified",
    }


def read_snapshot(connection):
    from sqlalchemy import inspect

    if runs.name not in set(inspect(connection).get_table_names()):
        return {"state": "empty", "records": []}
    report = connection.execute(
        select(runs.c.report)
        .where(runs.c.status == "complete")
        .order_by(runs.c.run_id.desc())
        .limit(1)
    ).scalar_one_or_none()
    if report is None:
        return {"state": "empty", "records": []}
    stored = (
        connection.execute(select(entries.c.record).where(entries.c.run_id == report["run_id"]))
        .scalars()
        .all()
    )
    if {r["entry_id"]: r for r in stored} != {r["entry_id"]: r for r in report["records"]}:
        raise ValueError("Stored preview inventory is incomplete")
    return {"state": "ready", **report}


def read_display(connection):
    """Prefer measured evidence over a later failed attempt; retain both provenances."""
    from collections import Counter

    from sqlalchemy import case

    latest = read_snapshot(connection)
    if latest.get("state") != "ready":
        return latest
    attempts = {r["entry_id"]: r for r in latest["records"]}
    rank = case(
        (entries.c.record["status"].as_string() == "sample_profiled", 0),
        (entries.c.record["status"].as_string() == "schema_preview", 1),
        (entries.c.record["status"].as_string() == "existing_full_profile", 2),
        else_=3,
    )
    ranked = (
        select(
            entries.c.entry_id,
            entries.c.record,
            runs.c.run_id,
            runs.c.observed_at,
            func.row_number()
            .over(partition_by=entries.c.entry_id, order_by=(rank, runs.c.run_id.desc()))
            .label("position"),
        )
        .join(runs, runs.c.run_id == entries.c.run_id)
        .where(
            runs.c.status == "complete",
            entries.c.entry_id.in_(list(attempts)),
        )
        .subquery()
    )
    best = connection.execute(select(ranked).where(ranked.c.position == 1)).mappings().all()
    effective = []
    for saved in best:
        record = dict(saved["record"])
        record.update(evidence_run_id=saved["run_id"], evidence_observed_at=saved["observed_at"])
        if saved["run_id"] != latest["run_id"]:
            attempt = attempts[record["entry_id"]]
            record["latest_attempt"] = {
                "run_id": latest["run_id"],
                "observed_at": latest["observed_at"],
                "status": attempt["status"],
                "reason": attempt.get("reason"),
            }
        effective.append(record)
    return {
        "state": "ready",
        "run_id": latest["run_id"],
        "observed_at": latest["observed_at"],
        "latest_attempt_counts": latest["counts"],
        "counts": dict(Counter(r["status"] for r in effective)),
        "records": effective,
    }
