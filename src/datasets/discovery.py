"""
Discover Hugging Face benchmark datasets and candidates.

1. Collects official benchmark-tagged datasets.
2. Searches for additional benchmark candidates.
3. Removes duplicate HF repository IDs.
4. Saves a timestamped raw JSON snapshot.
5. Produces a CSV for downstream processing.
"""

import json
from datetime import datetime, timezone

import pandas as pd
from huggingface_hub import HfApi

from src.config import PROJECT_ROOT

RAW_DIR = PROJECT_ROOT / "data" / "raw" / "benchmarks" / "huggingface"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed" / "benchmarks"


SEARCH_TERMS = ["benchmark", "agent", "tool", "swe-bench", "BFCL"]


def as_datetime(value):
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def discover_benchmarks():
    api = HfApi()
    records = {}

    def add_dataset(ds, method, official=False):
        dataset_id = ds.id

        if dataset_id not in records:
            records[dataset_id] = {
                "hf_dataset_id": dataset_id,
                "source_url": (f"https://huggingface.co/datasets/{dataset_id}"),
                "created_at": as_datetime(getattr(ds, "created_at", None)),
                "last_modified": as_datetime(getattr(ds, "last_modified", None)),
                "sha": getattr(ds, "sha", None),
                "downloads": getattr(ds, "downloads", None),
                "likes": getattr(ds, "likes", None),
                "tags": getattr(ds, "tags", None) or [],
                "official_hf_benchmark": False,
                "discovered_via": [],
                "verification_status": "unreviewed",
            }
        record = records[dataset_id]

        record["official_hf_benchmark"] |= official

        if method not in record["discovered_via"]:
            record["discovered_via"].append(method)

    for ds in api.list_datasets(
        benchmark=True,
        sort="last_modified",
    ):
        add_dataset(ds, "official_filter", official=True)

    # additional candidates
    for term in SEARCH_TERMS:
        for ds in api.list_datasets(
            search=term,
            sort="last_modified",
            limit=50,
        ):
            add_dataset(ds, f"search:{term}")

    return list(records.values())


def save_results(records):
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    timestamp = now.strftime("%Y%m%dT%H%M%S%fZ")

    # raw snapshot: never overwrite
    raw_path = RAW_DIR / f"benchmarks_{timestamp}.json"

    payload = {
        "collected_at": now.isoformat(),
        "source": "huggingface",
        "records": records,
    }
    raw_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    # flatten list-valued fields for the processing stage
    rows = []
    for record in records:
        row = {k: v for k, v in record.items() if k not in ("tags", "discovered_via")}
        row["tags_json"] = json.dumps(record["tags"])
        row["discovered_via_json"] = json.dumps(record["discovered_via"])
        rows.append(row)

    df = pd.DataFrame(
        rows,
        columns=[
            "hf_dataset_id",
            "source_url",
            "created_at",
            "last_modified",
            "sha",
            "downloads",
            "likes",
            "official_hf_benchmark",
            "verification_status",
            "tags_json",
            "discovered_via_json",
        ],
    )
    processed_path = PROCESSED_DIR / "hf_catalog_latest.csv"
    df.to_csv(processed_path, index=False)

    print(f"Total source records: {len(df)}")
    print("Official benchmark-tagged records:", int(df["official_hf_benchmark"].sum()))
    print(f"Raw snapshot: {raw_path}")
    print(f"Processed CSV: {processed_path}")

    return df


if __name__ == "__main__":
    records = discover_benchmarks()
    save_results(records)
