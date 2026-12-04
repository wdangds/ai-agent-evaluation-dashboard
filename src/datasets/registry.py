"""
Build a verified benchmark registry.

Usage:
    python src/build_benchmark_registry.py export
    python src/build_benchmark_registry.py apply
"""

import argparse
import csv
import re

from sqlalchemy import (
    func,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert

from src.config import PROJECT_ROOT as ROOT
from src.db import benchmark_sources, benchmarks, details, get_engine, metadata, sources

REVIEW_FILE = ROOT / "data" / "processed" / "benchmarks" / "review_queue.csv"

FIELDS = [
    "hf_dataset_id",
    "official_hf_benchmark",
    "suggested_name",
    "description_preview",
    "arxiv_candidates",
    "github_candidates",
    "review_status",
    "benchmark_key",
    "benchmark_name",
    "paper_url",
    "github_url",
]


def get_candidates(engine=None):
    """Retrieve source information and existing reviews."""
    engine = engine if engine is not None else get_engine()
    query = (
        select(
            sources.c.hf_dataset_id,
            sources.c.official_hf_benchmark,
            sources.c.verification_status,
            details.c.pretty_name,
            details.c.description,
            details.c.card_excerpt,
            details.c.arxiv_ids,
            benchmarks.c.benchmark_key,
            benchmarks.c.name.label("benchmark_name"),
            benchmarks.c.paper_url,
            benchmarks.c.github_url,
        )
        .select_from(
            sources.outerjoin(details, sources.c.hf_dataset_id == details.c.hf_dataset_id)
            .outerjoin(
                benchmark_sources, sources.c.hf_dataset_id == benchmark_sources.c.hf_dataset_id
            )
            .outerjoin(benchmarks, benchmark_sources.c.benchmark_key == benchmarks.c.benchmark_key)
        )
        .order_by(sources.c.official_hf_benchmark.desc(), details.c.pretty_name.asc().nullslast())
    )
    with engine.connect() as conn:
        return conn.execute(query).mappings().all()


def export_review_queue(engine=None):
    candidates = get_candidates(engine)
    # preserve manual edits when the export runs again
    previous = {}
    if REVIEW_FILE.exists():
        with REVIEW_FILE.open(encoding="utf-8", newline="") as f:
            previous = {row["hf_dataset_id"]: row for row in csv.DictReader(f)}
    rows = []

    editable = ["review_status", "benchmark_key", "benchmark_name", "paper_url", "github_url"]

    for item in candidates:
        dataset_id = item["hf_dataset_id"]

        text = " ".join([item["description"] or "", item["card_excerpt"] or ""])
        githubs = sorted(
            set(
                re.findall(
                    r"https?://(?:www\.)?github\.com/"
                    r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",
                    text,
                )
            )
        )
        arxiv_ids = item["arxiv_ids"] or []
        row = {
            "hf_dataset_id": dataset_id,
            "official_hf_benchmark": item["official_hf_benchmark"],
            "suggested_name": item["pretty_name"] or dataset_id.split("/")[-1],
            "description_preview": " ".join(text.split())[:300],
            "arxiv_candidates": " | ".join(str(x) for x in arxiv_ids),
            "github_candidates": " | ".join(githubs[:5]),
            "review_status": item["verification_status"] or "unreviewed",
            "benchmark_key": item["benchmark_key"] or "",
            "benchmark_name": item["benchmark_name"] or "",
            "paper_url": item["paper_url"] or "",
            "github_url": item["github_url"] or "",
        }
        if dataset_id in previous:
            for field in editable:
                row[field] = previous[dataset_id].get(field, row[field])
        rows.append(row)

    REVIEW_FILE.parent.mkdir(parents=True, exist_ok=True)
    with REVIEW_FILE.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Exported {len(rows)} candidates")
    print(f"Review file: {REVIEW_FILE}")


def apply_reviews(engine=None):
    engine = engine if engine is not None else get_engine()
    if not REVIEW_FILE.exists():
        raise FileNotFoundError("Run the export command first")
    with REVIEW_FILE.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))

    seen = set()
    verified = 0
    rejected = 0
    # one transaction for all reviewed records
    with engine.begin() as conn:
        for row in rows:
            dataset_id = row["hf_dataset_id"].strip()
            status = row["review_status"].strip().lower()

            if dataset_id in seen:
                raise ValueError(f"Duplicate review: {dataset_id}")

            seen.add(dataset_id)

            if status not in ("verified", "rejected"):
                continue
            existing_link = conn.execute(
                select(benchmark_sources.c.benchmark_key).where(
                    benchmark_sources.c.hf_dataset_id == dataset_id
                )
            ).scalar_one_or_none()

            if status == "rejected":
                if existing_link is not None:
                    raise ValueError(
                        f"{dataset_id} is already linked to {existing_link}; review manually"
                    )

                conn.execute(
                    update(sources)
                    .where(sources.c.hf_dataset_id == dataset_id)
                    .values(verification_status="rejected")
                )
                rejected += 1
                continue
            key = row["benchmark_key"].strip().lower()
            name = row["benchmark_name"].strip()

            if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", key):
                raise ValueError(f"Invalid benchmark_key: {key!r}")
            if not name:
                raise ValueError(f"Missing benchmark name for {dataset_id}")
            if existing_link not in (None, key):
                raise ValueError(f"{dataset_id} already belongs to {existing_link}, not {key}")
            existing_name = conn.execute(
                select(benchmarks.c.name).where(benchmarks.c.benchmark_key == key)
            ).scalar_one_or_none()

            if existing_name is not None and existing_name.casefold() != name.casefold():
                raise ValueError(f"Conflicting names for {key}: {existing_name!r} vs {name!r}")
            stmt = pg_insert(benchmarks).values(
                benchmark_key=key,
                name=name,
                paper_url=row["paper_url"].strip() or None,
                github_url=row["github_url"].strip() or None,
            )

            # retain existing metadata; fill missing links
            stmt = stmt.on_conflict_do_update(
                index_elements=["benchmark_key"],
                set_={
                    "paper_url": func.coalesce(benchmarks.c.paper_url, stmt.excluded.paper_url),
                    "github_url": func.coalesce(benchmarks.c.github_url, stmt.excluded.github_url),
                },
            )
            conn.execute(stmt)

            link = (
                pg_insert(benchmark_sources)
                .values(hf_dataset_id=dataset_id, benchmark_key=key)
                .on_conflict_do_nothing(index_elements=["hf_dataset_id"])
            )
            conn.execute(link)

            conn.execute(
                update(sources)
                .where(sources.c.hf_dataset_id == dataset_id)
                .values(verification_status="verified")
            )
            verified += 1
    print(f"Verified source records processed: {verified}")
    print(f"Rejected source records processed: {rejected}")


def cli():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["export", "apply"])
    args = parser.parse_args()
    engine = get_engine()
    metadata.create_all(engine)
    if args.command == "export":
        export_review_queue(engine)
    else:
        apply_reviews(engine)


if __name__ == "__main__":
    cli()
