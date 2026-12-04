"""
Load normalized HF source metadata into PostgreSQL using SQLAlchemy
"""

import json
from datetime import datetime

from sqlalchemy import (
    delete,
    func,
    select,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert

from src.config import PROJECT_ROOT as ROOT
from src.db import get_engine, metadata, snapshots, source_tags, sources, tags

DATA_DIR = ROOT / "data" / "processed" / "benchmarks" / "tables"


def read_table(name):
    path = DATA_DIR / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def parse_datetime(value):
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def load_database(engine=None):
    engine = engine if engine is not None else get_engine()
    source_rows = read_table("hf_dataset_sources")
    tag_rows = read_table("tags")
    link_rows = read_table("source_tags")
    snapshot_rows = read_table("source_snapshots")

    # convert date strings to Python datetime objects
    for row in source_rows:
        row["created_at"] = parse_datetime(row["created_at"])
    for row in snapshot_rows:
        row["collected_at"] = parse_datetime(row["collected_at"])
        row["last_modified"] = parse_datetime(row["last_modified"])

    # create tables on first execution
    metadata.create_all(engine)

    # a transaction: either all changes succeed, or none do
    with engine.begin() as conn:
        # insert or update source records
        if source_rows:
            stmt = pg_insert(sources).values(source_rows)
            stmt = stmt.on_conflict_do_update(
                index_elements=["hf_dataset_id"],
                set_={
                    "source_url": stmt.excluded.source_url,
                    "created_at": stmt.excluded.created_at,
                    "official_hf_benchmark": stmt.excluded.official_hf_benchmark,
                },
            )
            conn.execute(stmt)

        # insert unique tags
        if tag_rows:
            stmt = pg_insert(tags).values(tag_rows)
            stmt = stmt.on_conflict_do_nothing(index_elements=["tag"])
            conn.execute(stmt)

        # synchronize tag relationships
        # remove old relationships for sources in this batch
        # reinsert their current tags
        source_ids = [row["hf_dataset_id"] for row in source_rows]
        if source_ids:
            conn.execute(delete(source_tags).where(source_tags.c.hf_dataset_id.in_(source_ids)))

        if link_rows:
            conn.execute(source_tags.insert(), link_rows)

        # preserve historical observations
        if snapshot_rows:
            stmt = pg_insert(snapshots).values(snapshot_rows)
            stmt = stmt.on_conflict_do_nothing(index_elements=["hf_dataset_id", "collected_at"])
            conn.execute(stmt)

    # report row counts
    print("\nDatabase contents:")
    with engine.connect() as conn:
        for table in [sources, tags, source_tags, snapshots]:
            count = conn.scalar(select(func.count()).select_from(table))
            print(f"{table.name}: {count} rows")


if __name__ == "__main__":
    load_database()
