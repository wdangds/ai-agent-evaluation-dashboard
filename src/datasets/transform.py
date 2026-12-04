"""
Transform raw HF benchmark metadata into normalized relational records
"""

import json

from src.config import PROJECT_ROOT

RAW_DIR = PROJECT_ROOT / "data" / "raw" / "benchmarks" / "huggingface"
OUTPUT_DIR = PROJECT_ROOT / "data" / "processed" / "benchmarks" / "tables"


def load_latest_snapshot():
    files = sorted(RAW_DIR.glob("benchmarks_*.json"))
    if not files:
        raise FileNotFoundError("No benchmark snapshots found.")

    latest = files[-1]
    print(f"Processing: {latest.name}")

    return json.loads(latest.read_text(encoding="utf-8"))


def save_table(name, records):
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUTPUT_DIR / f"{name}.json"

    path.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{name}: {len(records)} rows")


def normalize_snapshot(payload):
    """Normalize one immutable observation; preserve its collection timestamp."""
    collected_at = payload["collected_at"]
    records = payload["records"]

    sources = []
    snapshots = []
    all_tags = set()
    source_tag_pairs = set()

    for record in records:
        dataset_id = record["hf_dataset_id"]

        # tab1: stable HF source metadata
        sources.append(
            {
                "hf_dataset_id": dataset_id,
                "source_url": record["source_url"],
                "created_at": record.get("created_at"),
                "official_hf_benchmark": record.get("official_hf_benchmark", False),
                "verification_status": record.get(
                    "verification_status", record.get("verfication_status", "unreviewed")
                ),
            }
        )

        # tab2: historical source observations
        snapshots.append(
            {
                "hf_dataset_id": dataset_id,
                "collected_at": collected_at,
                "last_modified": record.get("last_modified"),
                "sha": record.get("sha"),
                "downloads": record.get("downloads"),
                "likes": record.get("likes"),
            }
        )

        # tab3, 4: tags + relationships
        for tag in record.get("tags", []):
            all_tags.add(tag)
            source_tag_pairs.add((dataset_id, tag))
    tags = [{"tag": tag} for tag in sorted(all_tags)]
    source_tags = [
        {"hf_dataset_id": dataset_id, "tag": tag} for dataset_id, tag in sorted(source_tag_pairs)
    ]

    # data-integrity checks
    source_ids = [row["hf_dataset_id"] for row in sources]

    if len(source_ids) != len(set(source_ids)):
        raise ValueError("Duplicate hf_dataset_id in snapshot")
    return {
        "hf_dataset_sources": sources,
        "source_snapshots": snapshots,
        "tags": tags,
        "source_tags": source_tags,
    }


def process_benchmarks():
    tables = normalize_snapshot(load_latest_snapshot())
    for name, records in tables.items():
        save_table(name, records)


if __name__ == "__main__":
    process_benchmarks()
