"""Shared database URL handling and import-time connection safety."""

import subprocess
import sys

import pytest

from src import db


@pytest.mark.parametrize("prefix", ["postgres://", "postgresql://", "postgresql+psycopg://"])
def test_database_url_selects_psycopg_and_retains_ssl(prefix):
    url = prefix + "user:placeholder@host/db?sslmode=require"
    assert (
        db.normalize_database_url(url)
        == "postgresql+psycopg://user:placeholder@host/db?sslmode=require"
    )


def test_pipeline_imports_do_not_open_database():
    script = """
import importlib
import sqlalchemy

def unexpected_connection(*args, **kwargs):
    raise AssertionError("Import attempted database setup")

sqlalchemy.create_engine = unexpected_connection
for module in ["src.db", "src.datasets.hosted_database", "src.catalog.store"]:
    importlib.import_module(module)
"""
    subprocess.run([sys.executable, "-c", script], check=True)
