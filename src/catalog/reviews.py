"""Revision-bound documentation reviews, separate from measurements and scored coverage.

The evidence command reads public cards sequentially. It never approves a dataset:
decisions are recorded separately after inspecting the saved source documents.
"""

import argparse
import gzip
import hashlib
import json
import re
import time
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

from src.catalog.dataset_metadata import CAPABILITY_DEFINITIONS
from src.config import PROJECT_ROOT
from src.evaluation.execution_bundle import digest

REVIEW_PATH = PROJECT_ROOT / "config/dataset_reviews.json"
DECISIONS = {
    "candidate": "Research candidate",
    "training_reference": "Training reference",
    "artifact_only": "Results or research artifacts",
    "out_of_scope": "Outside project scope",
    "needs_documentation": "More documentation needed",
    "access_deferred": "Access confirmation needed",
    "existing_review": "Existing scoped review",
}
PURPOSES = {
    "candidate": "Evaluation candidate",
    "training_reference": "Training reference",
    "artifact_only": "Research artifacts",
    "out_of_scope": "Outside project scope",
    "needs_documentation": "Not established",
    "access_deferred": "Not established",
}
METADATA_FIELDS = {
    "title_reported",
    "languages_reported",
    "tasks_reported",
    "size_categories_reported",
    "splits_reported",
    "fields_reported",
    "license_reported",
    "access",
    "source_modified_at",
}


class DatasetReviews:
    """An exact-version join; a review cannot advance pins or approve an adapter."""

    def __init__(self, document):
        if document.get("schema") != "dataset-documentation-reviews-v1":
            raise ValueError("Unsupported dataset review schema")
        self.records = {}
        for row in document["records"]:
            key = (row["repository"], row["revision"])
            identity = {"kind": "dataset", "repository": key[0], "revision": key[1]}
            if (
                key in self.records
                or not re.fullmatch(r"[0-9a-f]{40}", key[1])
                or row["entry_id"] != digest(identity)
                or row["decision"] not in DECISIONS
            ):
                raise ValueError("Invalid or duplicate dataset review identity")
            for field in ("summary", "reference_notes", "limitations", "next_step", "reviewed_on"):
                if not isinstance(row.get(field), str) or not row[field].strip():
                    raise ValueError(f"Missing dataset review field: {field}")
            for evidence in row["evidence"]:
                if not evidence["url"].startswith("https://"):
                    raise ValueError("Review evidence requires an HTTPS source")
                if evidence.get("sha256") and not re.fullmatch(r"[0-9a-f]{64}", evidence["sha256"]):
                    raise ValueError("Invalid source document checksum")
            if (
                row["decision"] not in {"needs_documentation", "access_deferred"}
                and not row["evidence"]
            ):
                raise ValueError("A completed documentation decision needs source evidence")
            if set(row.get("metadata_fill", {})) - METADATA_FIELDS:
                raise ValueError("Review metadata cannot override identity, measurements or scores")
            if row.get("metadata_fill", {}).get("access") not in {None, "public", "gated"}:
                raise ValueError("Invalid publisher access declaration")
            if row.get("purpose") not in {
                None,
                "evaluation",
                "training",
                "research_artifact",
                "domain_data",
            }:
                raise ValueError("Unsupported documentation purpose")
            mapping = row.get("capability_mapping")
            access = row.get("access_review")
            if access is not None and (
                not isinstance(access, dict)
                or access.get("status")
                not in {
                    "gated",
                    "public_metadata",
                    "anonymous_unavailable",
                    "source_unavailable",
                    "not_established",
                }
                or not access.get("reason")
                or not access.get("checked_on")
                or f"/revision/{key[1]}" not in access.get("url", "")
                or not access["url"].startswith("https://")
            ):
                raise ValueError("Invalid dataset access review")
            findings = row.get("documentation_findings")
            if findings is not None and (
                not isinstance(findings, dict)
                or findings.get("status") != "reviewed_with_gaps"
                or not findings.get("reason")
                or not findings.get("checked_on")
                or not isinstance(findings.get("missing_fields"), list)
                or set(findings["missing_fields"])
                - {
                    "provenance",
                    "reference_validation",
                    "split_independence",
                    "license_declaration",
                    "task_definition",
                    "access",
                }
            ):
                raise ValueError("Invalid documentation findings")
            if mapping is not None:
                status, ids = mapping.get("status"), mapping.get("capabilities")
                if (
                    status not in {"mapped", "pending", "not_applicable"}
                    or not isinstance(ids, list)
                    or any(
                        not isinstance(key, str) or key not in CAPABILITY_DEFINITIONS for key in ids
                    )
                    or len(ids) != len(set(ids))
                    or bool(ids) != (status == "mapped")
                    or not isinstance(mapping.get("rationale"), str)
                    or not mapping["rationale"].strip()
                    or mapping.get("scope")
                    not in {
                        "documented_tasks",
                        "recorded_tasks",
                        "synthetic_fixtures",
                        "publisher_metadata",
                        "unknown",
                        "not_applicable",
                    }
                ):
                    raise ValueError("Invalid dataset capability mapping")
                if status == "mapped" and not row["evidence"]:
                    raise ValueError("Capability mappings require source evidence")
            self.records[key] = row

    def get(self, repository, revision):
        return self.records.get((repository, revision))


@lru_cache(maxsize=1)
def dataset_reviews():
    return DatasetReviews(json.loads(REVIEW_PATH.read_text()))


class ReviewEvidence:
    """Resumable, anonymous, sequential card downloads; no data rows or database I/O."""

    def __init__(self, output, *, get=None):
        import requests

        self.output = Path(output)
        self.output.mkdir(parents=True, exist_ok=True)
        self.get = get or requests.Session().get

    def collect(self, rows):
        records = []
        for index, row in enumerate(rows, 1):
            repository, revision = row["repository"], row["revision"]
            if not re.fullmatch(r"[0-9a-f]{40}", revision):
                raise ValueError("Evidence requires an immutable revision")
            if repository == "github:ShishirPatil/gorilla/bfcl-v4":
                url = f"https://raw.githubusercontent.com/ShishirPatil/gorilla/{revision}/berkeley-function-call-leaderboard/README.md"
            elif re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
                url = f"https://huggingface.co/datasets/{repository}/raw/{revision}/README.md"
            else:
                raise ValueError("Unsupported dataset identity")
            destination = self.output / (row["entry_id"] + ".md")
            saved = self.output / (row["entry_id"] + ".json")
            if saved.exists():
                record = json.loads(saved.read_text())
                if record.get("status") == "available" and (
                    not destination.exists()
                    or hashlib.sha256(destination.read_bytes()).hexdigest() != record["sha256"]
                ):
                    raise ValueError("Saved source document no longer matches its checksum")
            else:
                record = {
                    "entry_id": row["entry_id"],
                    "repository": repository,
                    "revision": revision,
                    "url": url,
                    "retrieved_at": datetime.now(UTC).isoformat(),
                }
                for attempt in range(3):
                    try:
                        with self.get(url, timeout=(10, 30), stream=True) as response:
                            if response.status_code in {429, 500, 502, 503, 504} and attempt < 2:
                                time.sleep(2 ** (attempt + 1))
                                continue
                            record["http_status"] = response.status_code
                            response.raise_for_status()
                            content = bytearray()
                            for chunk in response.iter_content(16384):
                                content.extend(chunk)
                                if len(content) > 262144:
                                    raise ValueError("Source card exceeds documentation byte limit")
                        destination.write_bytes(content)
                        record.update(
                            status="available", sha256=hashlib.sha256(content).hexdigest()
                        )
                        break
                    except Exception as error:
                        record.update(status="unavailable", error_type=type(error).__name__)
                        break
                saved.write_text(json.dumps(record, indent=2) + "\n")
            records.append(record)
            print(f"{index}/{len(rows)} {repository}: {record['status']}", flush=True)
        (self.output / "index.json").write_text(json.dumps(records, indent=2) + "\n")
        return records


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["evidence", "validate"])
    parser.add_argument(
        "--catalog", type=Path, default=PROJECT_ROOT / "data/sample/dashboard_snapshot.json.gz"
    )
    parser.add_argument(
        "--output", type=Path, default=PROJECT_ROOT / "data/processed/dataset_reviews/evidence"
    )
    args = parser.parse_args()
    if args.command == "validate":
        reviews = dataset_reviews()
        print(json.dumps({"review_records": len(reviews.records)}))
        return
    opener = gzip.open if args.catalog.suffix == ".gz" else open
    with opener(args.catalog, "rt") as stream:
        document = json.load(stream)
    rows = (
        document["sections"]["catalog"]["value"]["records"]
        if "sections" in document
        else document["records"]
    )
    rows = [row for row in rows if row["kind"] == "dataset"]
    # Existing selections first, then lexical source order: stable, reproducible and sequential.
    rows.sort(
        key=lambda r: (
            r.get("review_status") == "needs_review",
            r["repository"].casefold(),
            r["revision"],
        )
    )
    ReviewEvidence(args.output).collect(rows)


if __name__ == "__main__":
    cli()
