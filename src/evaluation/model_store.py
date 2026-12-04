"""Additive, transactional storage of pinned model deployment evidence."""

from datetime import UTC, datetime

from sqlalchemy import JSON, Column, ForeignKey, MetaData, Table, Text, func, select, text

from src.config import PROJECT_ROOT
from src.datasets.profile_store import insert_for
from src.evaluation.model_bundle import identity
from src.evaluation.preflight import file_hash

metadata = MetaData()
migrations = Table(
    "model_pilot_migrations",
    metadata,
    Column("version", Text, primary_key=True),
    Column("sha256", Text, nullable=False),
)
bundles = Table(
    "model_pilot_bundles",
    metadata,
    Column("bundle_id", Text, primary_key=True),
    Column("imported_at", Text, nullable=False),
    Column("report", JSON, nullable=False),
)
versions = Table(
    "model_pilot_versions",
    metadata,
    Column("version_id", Text, primary_key=True),
    Column("model_id", Text, nullable=False),
    Column("revision", Text, nullable=False),
    Column("model", JSON, nullable=False),
)
links = Table(
    "model_pilot_bundle_models",
    metadata,
    Column("bundle_id", Text, ForeignKey("model_pilot_bundles.bundle_id"), primary_key=True),
    Column("model_key", Text, primary_key=True),
    Column("version_id", Text, ForeignKey("model_pilot_versions.version_id"), nullable=False),
    Column("evidence", JSON, nullable=False),
)
SCHEMA = PROJECT_ROOT / "migrations/003_model_pilot.sql"
RLS = PROJECT_ROOT / "migrations/004_supabase_model_pilot_rls.sql"


def initialize(engine, *, supabase=False):
    with engine.begin() as connection:
        # All DDL and RLS complete before any evidence is inserted.
        for version, path in [("003", SCHEMA)] + ([("004", RLS)] if supabase else []):
            if version == "003":
                for statement in path.read_text().split(";"):
                    if statement.strip():
                        connection.exec_driver_sql(statement)
            prior = connection.scalar(
                select(migrations.c.sha256).where(migrations.c.version == version)
            )
            if prior is not None and prior != file_hash(path):
                raise ValueError("Applied model pilot migration checksum has changed")
            if version == "004" and prior is None:
                for statement in path.read_text().split(";"):
                    if statement.strip():
                        connection.exec_driver_sql(statement)
            connection.execute(
                insert_for(engine, migrations)
                .values(version=version, sha256=file_hash(path))
                .on_conflict_do_nothing()
            )


def verify_schema(connection, *, supabase):
    for version, path in [("003", SCHEMA)] + ([("004", RLS)] if supabase else []):
        recorded = connection.scalar(
            select(migrations.c.sha256).where(migrations.c.version == version)
        )
        if recorded != file_hash(path):
            raise ValueError("Initialize the expected model pilot schema with --init-db")
    if supabase:
        protected = (
            connection.execute(
                text(
                    "SELECT relname FROM pg_class JOIN pg_namespace ON pg_namespace.oid = relnamespace "
                    "WHERE nspname = 'public' AND relrowsecurity = true AND relname IN "
                    "('model_pilot_migrations', 'model_pilot_bundles', 'model_pilot_versions', 'model_pilot_bundle_models')"
                )
            )
            .scalars()
            .all()
        )
        if len(protected) != 4:
            raise ValueError("Model pilot tables require Supabase row-level security")


def persist(engine, report, *, supabase=False):
    payload = {key: value for key, value in report.items() if key != "bundle_id"}
    if report["bundle_id"] != identity(payload) or report.get("scored_benchmark") is not False:
        raise ValueError("Invalid development bundle identity")
    keys = [row["model"]["key"] for row in report["models"]]
    if len(keys) != len(set(keys)):
        raise ValueError("Duplicate model keys")
    with engine.begin() as connection:
        verify_schema(connection, supabase=supabase)
        previous = connection.scalar(
            select(bundles.c.report).where(bundles.c.bundle_id == report["bundle_id"])
        )
        if previous is not None and previous != report:
            raise ValueError("Refusing to overwrite bundle evidence")
        connection.execute(
            insert_for(engine, bundles)
            .values(
                bundle_id=report["bundle_id"],
                imported_at=datetime.now(UTC).isoformat(),
                report=report,
            )
            .on_conflict_do_nothing()
        )
        for row in report["models"]:
            model = row["model"]
            if identity(model) != row["version_id"]:
                raise ValueError("Invalid model version identity")
            previous = connection.scalar(
                select(versions.c.model).where(versions.c.version_id == row["version_id"])
            )
            if previous is not None and previous != model:
                raise ValueError("Model identity collision")
            connection.execute(
                insert_for(engine, versions)
                .values(
                    version_id=row["version_id"],
                    model_id=model["model_id"],
                    revision=model["revision"],
                    model=model,
                )
                .on_conflict_do_nothing()
            )
            connection.execute(
                insert_for(engine, links)
                .values(
                    bundle_id=report["bundle_id"],
                    model_key=model["key"],
                    version_id=row["version_id"],
                    evidence=row,
                )
                .on_conflict_do_nothing()
            )
        stored = dict(
            connection.execute(
                select(links.c.model_key, links.c.evidence).where(
                    links.c.bundle_id == report["bundle_id"]
                )
            ).all()
        )
        if stored != {r["model"]["key"]: r for r in report["models"]}:
            raise ValueError("Stored model bundle links do not match the report")
        totals = {
            table.name: connection.scalar(select(func.count()).select_from(table))
            for table in (bundles, versions, links)
        }
    return {"bundle_id": report["bundle_id"], "publication": "verified", "stored_totals": totals}


def read_snapshot(engine):
    """Read latest imported plan; retain original evidence from earlier exact-version imports."""
    with engine.connect() as connection:
        latest = connection.execute(
            select(bundles.c.imported_at, bundles.c.report)
            .order_by(bundles.c.imported_at.desc(), bundles.c.bundle_id.desc())
            .limit(1)
        ).first()
        if latest is None:
            return {"state": "empty"}
        imported_at, report = latest
        stored = dict(
            connection.execute(
                select(links.c.model_key, links.c.evidence).where(
                    links.c.bundle_id == report["bundle_id"]
                )
            ).all()
        )
        if stored != {r["model"]["key"]: r for r in report["models"]}:
            raise ValueError("Incomplete stored model bundle")
        rows = []
        for row in report["models"]:
            # Preserve original reports across weekly replays of the transcription.
            parent_rows = (
                connection.execute(
                    select(bundles.c.report)
                    .join(links, links.c.bundle_id == bundles.c.bundle_id)
                    .where(links.c.version_id == row["version_id"])
                )
                .scalars()
                .all()
            )
            evidence = {
                identity(e): e
                for parent in parent_rows
                if parent["preflight_hashes"] == report["preflight_hashes"]
                for old in parent["models"]
                if old["version_id"] == row["version_id"]
                for e in old["evidence"]
            }
            rows.append({**row, "evidence": sorted(evidence.values(), key=identity)})
    return {
        "state": "ready",
        "bundle_id": report["bundle_id"],
        "pilot_id": report["pilot_id"],
        "imported_at": imported_at,
        "models": rows,
        "scored_benchmark": False,
        "deferred_reason": report["deferred_reason"],
    }
