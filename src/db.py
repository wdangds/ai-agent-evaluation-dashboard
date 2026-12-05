"""PostgreSQL schema and explicit, lazy connection setup.

create_all creates missing tables; existing schemas require explicit migrations.
"""

import os
import subprocess
from dataclasses import dataclass

from dotenv import load_dotenv
from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    MetaData,
    Table,
    Text,
    create_engine,
)
from sqlalchemy.dialects.postgresql import JSONB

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


metadata = MetaData()

# define relational tables
sources = Table(
    "hf_dataset_sources",
    metadata,
    Column("hf_dataset_id", Text, primary_key=True),
    Column("source_url", Text, nullable=False),
    Column("created_at", DateTime(timezone=True)),
    Column("official_hf_benchmark", Boolean, nullable=False),
    Column("verification_status", Text, nullable=False),
)

tags = Table("tags", metadata, Column("tag", Text, primary_key=True))

source_tags = Table(
    "source_tags",
    metadata,
    Column("hf_dataset_id", Text, ForeignKey("hf_dataset_sources.hf_dataset_id"), primary_key=True),
    Column("tag", Text, ForeignKey("tags.tag"), primary_key=True),
)

snapshots = Table(
    "source_snapshots",
    metadata,
    Column("hf_dataset_id", Text, ForeignKey("hf_dataset_sources.hf_dataset_id"), primary_key=True),
    Column("collected_at", DateTime(timezone=True), primary_key=True),
    Column("last_modified", DateTime(timezone=True)),
    Column("sha", Text),
    Column("downloads", BigInteger),
    Column("likes", BigInteger),
)


details = Table(
    "hf_source_details",
    metadata,
    Column("hf_dataset_id", Text, ForeignKey("hf_dataset_sources.hf_dataset_id"), primary_key=True),
    Column("repo_sha", Text),
    Column("pretty_name", Text),
    Column("description", Text),
    Column("license", Text),
    Column("languages", JSONB),
    Column("task_categories", JSONB),
    Column("size_categories", JSONB),
    Column("arxiv_ids", JSONB),
    Column("card_metadata", JSONB),
    Column("card_excerpt", Text),
    Column("readme_status", Text),
    Column("enriched_at", DateTime(timezone=True)),
)


benchmarks = Table(
    "benchmarks",
    metadata,
    Column("benchmark_key", Text, primary_key=True),
    Column("name", Text, nullable=False),
    Column("paper_url", Text),
    Column("github_url", Text),
)

benchmark_sources = Table(
    "benchmark_sources",
    metadata,
    Column("hf_dataset_id", Text, ForeignKey("hf_dataset_sources.hf_dataset_id"), primary_key=True),
    Column("benchmark_key", Text, ForeignKey("benchmarks.benchmark_key"), nullable=False),
)
