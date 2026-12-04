"""
Enrich HF benchmark source records.

1. Select new or updated sources from PostgreSQL
2. Fetch detailed dataset metadata and README cards.
3. Save raw metadata for reproducibility
4. Upsert the results into hf_source_details
"""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from huggingface_hub import HfApi, hf_hub_download
from sqlalchemy import (
    or_,
    select,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert

from src.config import PROJECT_ROOT as ROOT
from src.db import details, get_engine, metadata, snapshots, sources

RAW_DIR = ROOT / "data/raw/benchmarks/enriched"


def as_list(value):
    if value is None:
        return None
    return value if isinstance(value, list) else [value]


def select_sources(limit, engine=None):
    """Find sources not yet enriched or with changed SHA."""
    engine = engine if engine is not None else get_engine()

    # most recently observed revision for each source
    latest_sha = (
        select(snapshots.c.sha)
        .where(snapshots.c.hf_dataset_id == sources.c.hf_dataset_id)
        .order_by(snapshots.c.collected_at.desc())
        .limit(1)
        .scalar_subquery()
    )
    query = (
        select(sources.c.hf_dataset_id, latest_sha.label("latest_sha"))
        .outerjoin(details, sources.c.hf_dataset_id == details.c.hf_dataset_id)
        .where(
            or_(details.c.hf_dataset_id.is_(None), details.c.repo_sha.is_distinct_from(latest_sha))
        )
        .order_by(sources.c.official_hf_benchmark.desc(), sources.c.created_at.desc().nullslast())
        .limit(limit)
    )
    with engine.connect() as conn:
        return conn.execute(query).all()


def fetch_metadata(dataset_id, revision):
    """Retrieve dataset information at a known revision."""
    api = HfApi()
    info = api.dataset_info(dataset_id, revision=revision)

    card_data = info.card_data.to_dict() if info.card_data is not None else {}
    card_data = json.loads(json.dumps(card_data, default=str))

    readme = None
    readme_status = "missing"

    try:
        readme_path = hf_hub_download(
            repo_id=dataset_id, repo_type="dataset", filename="README.md", revision=info.sha
        )
        readme = Path(readme_path).read_text(encoding="utf-8", errors="replace")
        readme_status = "available"
    except Exception as exc:
        # an absent README - other failures should be retried later
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if status != 404:
            raise

    tags = info.tags or []
    arxiv_ids = sorted({tag.split(":", 1)[1] for tag in tags if tag.startswith("arxiv:")})
    description = getattr(info, "description", None)

    if not description and readme:
        description = readme

    license_value = card_data.get("license")
    if isinstance(license_value, (dict, list)):
        license_value = json.dumps(license_value)

    now = datetime.now(timezone.utc)

    record = {
        "hf_dataset_id": dataset_id,
        "repo_sha": info.sha,
        "pretty_name": (card_data.get("pretty_name") or dataset_id.split("/")[-1]),
        "description": description[:3000] if description else None,
        "license": license_value,
        "languages": as_list(card_data.get("language")),
        "task_categories": as_list(card_data.get("task_categories")),
        "size_categories": as_list(card_data.get("size_categories")),
        "arxiv_ids": arxiv_ids,
        "card_metadata": card_data,
        "card_excerpt": readme[:6000] if readme else None,
        "readme_status": readme_status,
        "enriched_at": now,
    }

    # preserve complete card text outside the database
    raw_record = {**record, "enriched_at": now.isoformat(), "readme": readme}
    filename = dataset_id.replace("/", "__") + f"__{info.sha}.json"
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    (RAW_DIR / filename).write_text(
        json.dumps(raw_record, indent=2, ensure_ascii=False, default=str), encoding="utf-8"
    )

    return record


def save_details(record, engine=None):
    """Insert or update the detailed metadata."""
    engine = engine if engine is not None else get_engine()
    stmt = pg_insert(details).values(record)
    stmt = stmt.on_conflict_do_update(
        index_elements=["hf_dataset_id"],
        set_={
            col.name: getattr(stmt.excluded, col.name)
            for col in details.columns
            if col.name != "hf_dataset_id"
        },
    )
    with engine.begin() as conn:
        conn.execute(stmt)


def main(limit):
    engine = get_engine()
    metadata.create_all(engine)
    selected = select_sources(limit, engine)
    print(f"Sources selected: {len(selected)}")

    successes = 0
    failures = []
    for dataset_id, revision in selected:
        print(f"Enriching {dataset_id}")
        try:
            record = fetch_metadata(dataset_id, revision)
            save_details(record, engine)
            successes += 1
        except Exception as exc:
            failures.append({"hf_dataset_id": dataset_id, "error": str(exc)})
            print(f"Failed: {exc}")
    print(f"\nSuccessfully enriched: {successes}")
    print(f"Failed: {len(failures)}")

    if failures:
        print("Failed source IDs:")
        for failure in failures:
            print(failure["hf_dataset_id"])
        raise RuntimeError(f"Enrichment failed for {len(failures)} sources")


def cli():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()
    main(args.limit)


if __name__ == "__main__":
    cli()
