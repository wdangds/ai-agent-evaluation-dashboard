"""Shared lazy database connections; schema ownership lives in stores and migrations."""

import os
import subprocess
from dataclasses import dataclass

from dotenv import load_dotenv
from sqlalchemy import create_engine

from src.config import PROJECT_ROOT


def normalize_database_url(url):
    """Select psycopg 3 for plain PostgreSQL URLs, preserving SSL options."""
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


def get_engine():
    """Read local .env only when a database operation is requested."""
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    url = os.getenv("DATABASE_URL")
    if not url:
        raise ValueError("DATABASE_URL is required; see .env.example")
    return create_engine(normalize_database_url(url), pool_pre_ping=True, hide_parameters=True)


@dataclass(frozen=True)
class Database:
    """Lazy connection factory shared by services, Prefect tasks and the website.

    Only target names cross orchestration boundaries; credentials stay inside the
    connection factory. Infrastructure never imports a Prefect flow.
    """

    target: str
    read_only: bool = False

    def __post_init__(self):
        if self.target not in {"hosted", "local-compose", "local"}:
            raise ValueError("Choose hosted, local-compose, or local")

    def engine(self):
        if self.target == "hosted":
            from src.datasets.hosted_database import hosted_engine

            return hosted_engine(read_only=self.read_only)
        configured = get_engine()
        url = configured.url
        configured.dispose()
        if self.target == "local-compose":
            from src.datasets.profile_database import local_compose_url

            published = subprocess.run(
                ["docker", "compose", "port", "db", "5432"],
                cwd=PROJECT_ROOT,
                capture_output=True,
                text=True,
                check=True,
                timeout=10,
            )
            url = local_compose_url(url, published.stdout)
        options = {}
        if url.get_backend_name() == "postgresql":
            options = {"connect_timeout": 8, "options": "-c statement_timeout=30000"}
        engine = create_engine(url, connect_args=options, pool_pre_ping=True, hide_parameters=True)
        if self.read_only and url.get_backend_name() == "postgresql":
            engine = engine.execution_options(postgresql_readonly=True)
        return engine
