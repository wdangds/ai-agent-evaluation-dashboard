"""Check or publish a saved profiling bundle to Supabase/Neon, keeping URLs private."""

import argparse
import json
import os
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import create_engine, func, inspect, select, text
from sqlalchemy.engine import make_url

from src.config import PROJECT_ROOT
from src.datasets.artifacts import digest_file
from src.datasets.profile_database import load_and_verify, saved_report_path, verify_stored_bundle
from src.datasets.profile_store import initialize, insert_for, links, migrations, profiles, runs
from src.db import normalize_database_url

ENV_FILE = PROJECT_ROOT / ".env.hosted"
SUPABASE_MIGRATION = PROJECT_ROOT / "migrations/002_supabase_profile_rls.sql"
SUPABASE_VERSION = "002_supabase_profile_rls"


def provider_for(url):
    host = (url.host or "").lower()
    if host.endswith((".supabase.co", ".supabase.com")):
        return "supabase"
    if host.endswith(".neon.tech"):
        return "neon"
    raise ValueError("Use the PostgreSQL URI copied from your Supabase or Neon project")


def validate_hosted_url(value):
    """Validate connection intent without echoing any supplied URL or driver error."""
    try:
        url = make_url(normalize_database_url(value))
    except Exception:
        raise ValueError("DATASET_DATABASE_URL is not a valid PostgreSQL URI") from None
    if url.drivername != "postgresql+psycopg":
        raise ValueError("DATASET_DATABASE_URL must use PostgreSQL with psycopg")
    provider = provider_for(url)
    if not url.username or not url.password or not url.database:
        raise ValueError(
            "The hosted URI must include its database username, password, and database"
        )
    if "YOUR-" in url.password.upper() or "[" in url.password:
        raise ValueError("Replace the database-password placeholder in .env.hosted")
    if "sslmode" not in url.query:
        url = url.update_query_dict({"sslmode": "require"})
    if url.query.get("sslmode") not in ("require", "verify-ca", "verify-full"):
        raise ValueError("Retain sslmode=require (or verify-ca/verify-full) in the hosted URI")
    if provider == "supabase" and url.port == 6543:
        raise ValueError("Choose Supabase Session pooler on port 5432 for this pipeline/dashboard")
    return url


def configured_url(env_file=ENV_FILE):
    value = os.environ.get("DATASET_DATABASE_URL")
    if not value:
        value = dotenv_values(env_file, interpolate=False).get("DATASET_DATABASE_URL")
    if not value and Path(env_file) == ENV_FILE:
        # Accept the user's existing private project .env without changing its
        # local DATABASE_URL or requiring secrets to be copied between files.
        value = dotenv_values(PROJECT_ROOT / ".env", interpolate=False).get("DATASET_DATABASE_URL")
    if not value:
        raise ValueError(
            "Save the Supabase Session pooler URI as DATASET_DATABASE_URL in .env.hosted, "
            "or set it privately in the process environment. API keys are not database passwords."
        )
    return validate_hosted_url(value)


def hosted_engine(*, env_file=ENV_FILE, read_only=False):
    url = configured_url(env_file)
    options = "-c statement_timeout=30000"
    if read_only:
        options += " -c default_transaction_read_only=on"
    engine = create_engine(
        url,
        pool_pre_ping=True,
        pool_size=2,
        max_overflow=1,
        hide_parameters=True,
        connect_args={"connect_timeout": 10, "options": options},
    )
    # Poolers may ignore session-startup options. Psycopg's transaction setting
    # enforces this on every transaction, including a pooled Supabase connection.
    return engine.execution_options(postgresql_readonly=True) if read_only else engine


def initialize_supabase(engine):
    """Protect only this project's four profile tables from anonymous Data API reads.

    The database owner used for server-side loading bypasses RLS. No browser policies
    are added. Keep this provider-specific migration separate from the portable schema.
    """
    checksum = digest_file(SUPABASE_MIGRATION)
    with engine.begin() as connection:
        prior = connection.scalar(
            select(migrations.c.sha256).where(migrations.c.version == SUPABASE_VERSION)
        )
        if prior is not None and prior != checksum:
            raise ValueError("Applied Supabase profiling migration checksum has changed")
        if prior is None:
            for statement in SUPABASE_MIGRATION.read_text().split(";"):
                if statement.strip():
                    connection.exec_driver_sql(statement)
            connection.execute(
                insert_for(engine, migrations).values(version=SUPABASE_VERSION, sha256=checksum)
            )


def ensure_supabase_protection(engine):
    with engine.connect() as connection:
        version = connection.scalar(
            select(migrations.c.sha256).where(migrations.c.version == SUPABASE_VERSION)
        )
        protected = (
            connection.execute(
                text(
                    "SELECT relname FROM pg_class JOIN pg_namespace ON pg_namespace.oid = relnamespace "
                    "WHERE nspname = 'public' AND relrowsecurity = true AND relname IN "
                    "('dataset_profile_migrations', 'dataset_profile_runs', 'dataset_profile_versions', 'dataset_profile_run_units')"
                )
            )
            .scalars()
            .all()
        )
    if version != digest_file(SUPABASE_MIGRATION) or len(protected) != 4:
        raise ValueError(
            "Initialize the hosted profile tables with --publish --init-db before loading"
        )


def check_database(engine):
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    initialized = all(
        inspect(engine).has_table(table.name) for table in (migrations, runs, profiles, links)
    )
    result = {"connection": "ok", "schema_initialized": initialized}
    if initialized:
        with engine.connect() as connection:
            result["stored_totals"] = {
                table.name: connection.scalar(select(func.count()).select_from(table))
                for table in (runs, profiles, links)
            }
    return result


def publish_report(engine, report, *, init_db=False, provider):
    if report["status"] not in ("completed", "completed_with_findings"):
        raise ValueError("Publish a completed profiling bundle")
    if init_db:
        initialize(engine)
        if provider == "supabase":
            initialize_supabase(engine)
    if provider == "supabase":
        ensure_supabase_protection(engine)
    return load_and_verify(engine, report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", action="store_true", help="Read-only connectivity/schema check")
    action.add_argument(
        "--publish", action="store_true", help="Load and verify a saved completed bundle"
    )
    action.add_argument(
        "--verify", action="store_true", help="Read-only verification of a saved bundle"
    )
    parser.add_argument(
        "--init-db",
        action="store_true",
        help="Apply additive schema and Supabase RLS before first publish",
    )
    parser.add_argument("--report", type=Path, help="Defaults to latest_complete.json")
    parser.add_argument("--env-file", type=Path, default=ENV_FILE)
    args = parser.parse_args()
    if args.init_db and not args.publish:
        parser.error("--init-db requires --publish")
    engine = None
    try:
        engine = hosted_engine(env_file=args.env_file, read_only=not args.publish)
        provider = provider_for(engine.url)
        if args.check:
            result = check_database(engine)
        else:
            report = json.loads(saved_report_path(args.report).read_text())
            result = (
                publish_report(engine, report, init_db=args.init_db, provider=provider)
                if args.publish
                else verify_stored_bundle(engine, report)
            )
        print(json.dumps({"destination": provider, **result}, indent=2))
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    except Exception as error:
        parser.exit(
            1,
            f"Hosted database operation failed ({type(error).__name__}). Check the private URI, database password, and network access.\n",
        )
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    main()
