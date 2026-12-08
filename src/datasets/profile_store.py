"""Explicit additive migration and transactional, idempotent profile ingestion."""

from sqlalchemy import JSON, Column, ForeignKey, MetaData, Table, Text, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from src.config import PROJECT_ROOT
from src.datasets.artifacts import digest_file

metadata = MetaData()
migrations = Table(
    "dataset_profile_migrations",
    metadata,
    Column("version", Text, primary_key=True),
    Column("sha256", Text, nullable=False),
)
runs = Table(
    "dataset_profile_runs",
    metadata,
    Column("run_id", Text, primary_key=True),
    Column("status", Text, nullable=False),
    Column("report", JSON, nullable=False),
)
profiles = Table(
    "dataset_profile_versions",
    metadata,
    Column("profile_id", Text, primary_key=True),
    Column("canonical_id", Text, nullable=False),
    Column("unit_key", Text, nullable=False),
    Column("profile", JSON, nullable=False),
)
links = Table(
    "dataset_profile_run_units",
    metadata,
    Column("run_id", Text, ForeignKey("dataset_profile_runs.run_id"), primary_key=True),
    Column("unit_key", Text, primary_key=True),
    Column("profile_id", Text, ForeignKey("dataset_profile_versions.profile_id"), nullable=False),
)
MIGRATION = PROJECT_ROOT / "migrations/001_dataset_profiles.sql"


def insert_for(engine, table):
    if engine.dialect.name == "postgresql":
        return pg_insert(table)
    if engine.dialect.name == "sqlite":
        return sqlite_insert(table)
    raise ValueError("Profile ingestion supports PostgreSQL and SQLite test databases")


def initialize(engine):
    """Apply only the additive profiling migration; never alter legacy tables."""
    checksum = digest_file(MIGRATION)
    with engine.begin() as connection:
        for statement in MIGRATION.read_text().split(";"):
            if statement.strip():
                connection.exec_driver_sql(statement)
        prior = connection.scalar(select(migrations.c.sha256).where(migrations.c.version == "001"))
        if prior is not None and prior != checksum:
            raise ValueError("Applied profiling migration checksum has changed")
        connection.execute(
            insert_for(engine, migrations)
            .values(version="001", sha256=checksum)
            .on_conflict_do_nothing()
        )


def persist(engine, report):
    """One transaction; same report/profile replay cannot duplicate data."""
    with engine.begin() as connection:
        from src.warehouse import available, register_profile_spec, register_sources

        normalized = available(connection)
        if normalized:
            register_sources(connection)
        version = connection.scalar(
            select(migrations.c.sha256).where(migrations.c.version == "001")
        )
        if version != digest_file(MIGRATION):
            raise ValueError("Initialize the expected profiling schema with --init-db")
        previous = connection.scalar(select(runs.c.report).where(runs.c.run_id == report["run_id"]))
        if previous is not None and previous != report:
            raise ValueError("Refusing to replace a run with different evidence")
        connection.execute(
            insert_for(engine, runs)
            .values(run_id=report["run_id"], status=report["status"], report=report)
            .on_conflict_do_nothing()
        )
        for unit in report["units"]:
            if "profile_id" not in unit:
                continue
            if normalized:
                register_profile_spec(connection, unit["spec"])
            previous = connection.scalar(
                select(profiles.c.profile).where(profiles.c.profile_id == unit["profile_id"])
            )
            stable = {
                key: unit[key]
                for key in (
                    "profile_id",
                    "canonical_id",
                    "unit_key",
                    "spec",
                    "metrics",
                    "input_sha256",
                    "gold_sha256",
                )
            }
            if previous is not None and previous != stable:
                raise ValueError("Profile identity collision or nondeterministic metrics")
            connection.execute(
                insert_for(engine, profiles)
                .values(
                    profile_id=unit["profile_id"],
                    canonical_id=unit["canonical_id"],
                    unit_key=unit["unit_key"],
                    profile=stable,
                )
                .on_conflict_do_nothing()
            )
            connection.execute(
                insert_for(engine, links)
                .values(
                    run_id=report["run_id"],
                    unit_key=unit["unit_key"],
                    profile_id=unit["profile_id"],
                )
                .on_conflict_do_nothing()
            )
