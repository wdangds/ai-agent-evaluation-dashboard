"""Project schema, review persistence, and database configuration regressions."""

import csv
import subprocess
import sys

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from src import db
from src.datasets import registry


@pytest.mark.parametrize("prefix", ["postgres://", "postgresql://", "postgresql+psycopg://"])
def test_database_url_selects_psycopg_and_retains_ssl(prefix):
    url = prefix + "user:placeholder@host/db?sslmode=require"
    assert (
        db.normalize_database_url(url)
        == "postgresql+psycopg://user:placeholder@host/db?sslmode=require"
    )


def test_all_postgres_tables_have_resolvable_foreign_keys():
    assert len(db.metadata.tables) == 7
    for table in db.metadata.sorted_tables:
        assert str(CreateTable(table).compile(dialect=postgresql.dialect()))
        for fk in table.foreign_keys:
            assert fk.column.table.name in db.metadata.tables


def test_pipeline_imports_do_not_open_database():
    # A fresh process catches import-time setup without polluting other tests.
    script = """
import importlib
import sqlalchemy

def unexpected_connection(*args, **kwargs):
    raise AssertionError("Import attempted database setup")

sqlalchemy.create_engine = unexpected_connection
for module in ["src.db", "src.datasets.load", "src.datasets.enrich", "src.datasets.registry"]:
    importlib.import_module(module)
"""
    subprocess.run([sys.executable, "-c", script], check=True)


def test_export_preserves_manual_review_edits(tmp_path, monkeypatch):
    review_file = tmp_path / "review_queue.csv"
    monkeypatch.setattr(registry, "REVIEW_FILE", review_file)
    candidate = dict(
        hf_dataset_id="example/tools",
        official_hf_benchmark=True,
        pretty_name="Tools",
        description="",
        card_excerpt="",
        arxiv_ids=[],
        verification_status="unreviewed",
        benchmark_key=None,
        benchmark_name=None,
        paper_url=None,
        github_url=None,
    )
    monkeypatch.setattr(registry, "get_candidates", lambda engine=None: [candidate])
    registry.export_review_queue()
    with review_file.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    rows[0].update(review_status="verified", benchmark_key="tools", benchmark_name="Tool Tasks")
    with review_file.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=registry.FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    registry.export_review_queue()
    with review_file.open(newline="") as stream:
        row = next(csv.DictReader(stream))
    assert row["review_status"] == "verified"
    assert row["benchmark_name"] == "Tool Tasks"


def test_apply_reviews_stores_display_name_and_is_repeatable(tmp_path, monkeypatch):
    # Exercise the actual transaction and upserts on portable registry tables.
    # PostgreSQL-specific JSONB/snapshot loading still needs a PostgreSQL integration check.
    engine = create_engine("sqlite://")
    db.metadata.create_all(engine, tables=[db.sources, db.benchmarks, db.benchmark_sources])
    with engine.begin() as conn:
        conn.execute(
            db.sources.insert().values(
                hf_dataset_id="example/tools",
                source_url="https://example.test",
                official_hf_benchmark=False,
                verification_status="unreviewed",
            )
        )
    review_file = tmp_path / "review_queue.csv"
    monkeypatch.setattr(registry, "REVIEW_FILE", review_file)
    with review_file.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=registry.FIELDS)
        writer.writeheader()
        writer.writerow(
            dict(
                hf_dataset_id="example/tools",
                review_status="verified",
                benchmark_key="tools",
                benchmark_name="Tool Tasks",
                paper_url="",
                github_url="",
            )
        )
    registry.apply_reviews(engine)
    registry.apply_reviews(engine)
    with engine.connect() as conn:
        assert conn.execute(select(db.benchmarks.c.name)).scalars().all() == ["Tool Tasks"]
        assert conn.scalar(select(db.sources.c.verification_status)) == "verified"
        assert len(conn.execute(select(db.benchmark_sources)).all()) == 1
