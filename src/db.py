"""PostgreSQL schema and explicit, lazy connection setup.

create_all creates missing tables; existing schemas require explicit migrations.
"""

import os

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
