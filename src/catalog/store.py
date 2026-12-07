"""Append-only catalog snapshots. Failed refreshes cannot displace the last complete run."""

from sqlalchemy import JSON, Column, ForeignKey, MetaData, Table, Text, func, select, text

from src.catalog.discovery import revision
from src.config import PROJECT_ROOT
from src.datasets.profile_store import insert_for
from src.evaluation.execution_bundle import digest, sha256

metadata = MetaData()
migrations = Table(
    "discovery_catalog_migrations",
    metadata,
    Column("version", Text, primary_key=True),
    Column("sha256", Text, nullable=False),
)
runs = Table(
    "discovery_catalog_runs",
    metadata,
    Column("run_id", Text, primary_key=True),
    Column("observed_at", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("report", JSON, nullable=False),
)
entries = Table(
    "discovery_catalog_entries",
    metadata,
    Column("run_id", Text, ForeignKey("discovery_catalog_runs.run_id"), primary_key=True),
    Column("entry_id", Text, primary_key=True),
    Column("kind", Text, nullable=False),
    Column("repository", Text, nullable=False),
    Column("revision", Text, nullable=False),
    Column("record", JSON, nullable=False),
)
SCHEMA = PROJECT_ROOT / "migrations/007_discovery_catalog.sql"
RLS = PROJECT_ROOT / "migrations/008_supabase_discovery_rls.sql"
TABLES = (migrations, runs, entries)


def verify_schema(connection, *, supabase=False):
    for version, path in [("007", SCHEMA)] + ([("008", RLS)] if supabase else []):
        if connection.scalar(
            select(migrations.c.sha256).where(migrations.c.version == version)
        ) != sha256(path):
            raise ValueError("Initialize the expected catalog schema first")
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
            raise ValueError("Catalog tables require RLS without browser policies")


def initialize(engine, *, supabase=False):
    with engine.begin() as connection:
        for statement in SCHEMA.read_text().split(";"):
            if statement.strip():
                connection.exec_driver_sql(statement)
        for version, path in [("007", SCHEMA)] + ([("008", RLS)] if supabase else []):
            prior = connection.scalar(
                select(migrations.c.sha256).where(migrations.c.version == version)
            )
            if prior is not None and prior != sha256(path):
                raise ValueError("Applied catalog migration checksum changed")
            if version == "008" and prior is None:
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
    if report.get("schema") != "agent-discovery-catalog-v1" or report.get("status") not in {
        "complete",
        "partial",
    }:
        raise ValueError("Invalid catalog report")
    if digest({k: v for k, v in report.items() if k != "report_sha256"}) != report["report_sha256"]:
        raise ValueError("Catalog report identity mismatch")
    seen = set()
    for row in report["records"]:
        identity = {key: row[key] for key in ("kind", "repository", "revision")}
        if (
            row["kind"] not in {"model", "dataset"}
            or not revision(row["revision"])
            or digest(identity) != row["entry_id"]
            or row["entry_id"] in seen
        ):
            raise ValueError("Invalid or duplicate catalog version")
        seen.add(row["entry_id"])
    if not seen or (report["status"] == "complete") != (not report["failures"]):
        raise ValueError("Catalog coverage/status mismatch")


def persist(engine, report, *, supabase=False):
    validate(report)
    with engine.begin() as connection:
        verify_schema(connection, supabase=supabase)
        old = connection.scalar(select(runs.c.report).where(runs.c.run_id == report["run_id"]))
        if old is not None and old != report:
            raise ValueError("Refusing to replace a catalog run")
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
                        **{k: row[k] for k in ("entry_id", "kind", "repository", "revision")},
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
            raise ValueError("Stored catalog inventory mismatch")
        if report["status"] == "complete":
            from src.warehouse import sync_catalog

            sync_catalog(connection, report["records"], report["run_id"])
    return {
        "run_id": report["run_id"],
        "status": report["status"],
        "stored_entries": count,
        "publication": "verified",
    }
