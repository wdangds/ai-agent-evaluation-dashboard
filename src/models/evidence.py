"""Cache public model cards, configs and file inventories at discovered commit SHAs.

No weights are downloaded and no model repository code is executed.
"""

import argparse
import csv
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from src.config import PROJECT_ROOT

CATALOG_PATH = PROJECT_ROOT / "data/processed/hf_model_catalog_latest.json"
EVIDENCE_DIR = PROJECT_ROOT / "data/raw/huggingface/model_review"
MAX_BYTES = 2 * 1024 * 1024


def evidence_path(model_id, revision, directory=EVIDENCE_DIR):
    key = hashlib.sha256(f"{model_id}@{revision}".encode()).hexdigest()
    return Path(directory) / f"{key}.json"


def get_document(session, url, params=None):
    """Bound request size/time and retain absent/unavailable evidence explicitly."""
    try:
        with session.get(url, params=params, timeout=(10, 25), stream=True) as response:
            result = {"url": response.url, "http_status": response.status_code}
            if response.status_code != 200:
                return {**result, "status": "absent" if response.status_code == 404 else "error"}
            chunks, length = [], 0
            for chunk in response.iter_content(65536):
                length += len(chunk)
                if length > MAX_BYTES:
                    return {**result, "status": "too_large"}
                chunks.append(chunk)
            content = b"".join(chunks)
            result.update(
                status="available",
                sha256=hashlib.sha256(content).hexdigest(),
                text=content.decode("utf-8", errors="replace"),
            )
            if url.endswith(".json") or "/api/models/" in url:
                try:
                    result["json"] = json.loads(result["text"])
                    del result["text"]
                except ValueError:
                    result["status"] = "invalid_json"
            return result
    except requests.RequestException as exc:
        return {"url": url, "status": "error", "error_type": type(exc).__name__}


def fetch_evidence(record, directory=EVIDENCE_DIR, refresh_errors=False):
    path = evidence_path(record["model_id"], record["sha"], directory)
    if path.exists():
        cached = json.loads(path.read_text())
        if not refresh_errors or all(
            d["status"] not in ("error", "invalid_json") for d in cached["documents"].values()
        ):
            return cached
    repo, sha = quote(record["model_id"], safe="/"), quote(record["sha"], safe="")
    retry = Retry(
        total=2,
        backoff_factor=0.5,
        status_forcelist=[429, 500, 502, 503, 504],
        respect_retry_after_header=True,
    )
    with requests.Session() as session:
        session.headers.update({"User-Agent": "agent-evaluation-metadata-review/0.1"})
        session.mount("https://", HTTPAdapter(max_retries=retry))
        documents = {
            "repository": get_document(
                session,
                f"https://huggingface.co/api/models/{repo}/revision/{sha}",
                params={"expand": "siblings"},
            ),
            "config": get_document(
                session, f"https://huggingface.co/{repo}/resolve/{sha}/config.json"
            ),
            "card": get_document(session, f"https://huggingface.co/{repo}/resolve/{sha}/README.md"),
        }
    result = {
        "schema_version": "model-review-evidence-v1",
        "model_id": record["model_id"],
        "requested_revision": record["sha"],
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "documents": documents,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(path)
    return result


def fetch_shortlist_license(record):
    path = evidence_path(record["model_id"], record["sha"])
    cached = json.loads(path.read_text())
    if "license" in cached["documents"]:
        return cached["documents"]["license"]
    inventory = cached["documents"]["repository"].get("json", {}).get("siblings", [])
    names = [
        f["rfilename"]
        for f in inventory
        if f["rfilename"].lower()
        in ("license", "license.md", "license.txt", "licence", "license-model")
    ]
    if not names:
        result = {
            "status": "absent",
            "note": "No recognized top-level license filename; card/linked/upstream terms need review.",
        }
    else:
        name = sorted(names, key=lambda n: (n.lower() != "license", n))[0]
        url = f"https://huggingface.co/{record['model_id']}/resolve/{record['sha']}/{name}"
        with requests.Session() as session:
            result = get_document(session, url)
        result["additional_license_filenames"] = [n for n in names if n != name]
    cached["documents"]["license"] = result
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(cached, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(path)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--refresh-errors", action="store_true")
    parser.add_argument(
        "--licenses-only",
        action="store_true",
        help="Fetch available top-level license texts for the current review shortlist",
    )
    args = parser.parse_args()
    if not 1 <= args.workers <= 8:
        parser.error("--workers must be between 1 and 8")
    if args.licenses_only:
        path = PROJECT_ROOT / "data/processed/model_reviews/model_review_shortlist.csv"
        with path.open(newline="", encoding="utf-8") as stream:
            shortlist = list(csv.DictReader(stream))
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            results = list(executor.map(fetch_shortlist_license, shortlist))
        counts = {
            status: sum(r["status"] == status for r in results)
            for status in {r["status"] for r in results}
        }
        print(f"Shortlist license text results: {counts}", flush=True)
        return
    records = json.loads(CATALOG_PATH.read_text())
    candidates = [
        r for r in records if r["preliminary_screen"]["status"] == "reported_size_access_match"
    ]
    errors = 0
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = [
            executor.submit(fetch_evidence, row, EVIDENCE_DIR, args.refresh_errors)
            for row in candidates
        ]
        for completed, future in enumerate(as_completed(futures), 1):
            evidence = future.result()
            errors += any(
                d["status"] in ("error", "invalid_json", "too_large")
                for d in evidence["documents"].values()
            )
            if completed % 50 == 0 or completed == len(candidates):
                print(
                    f"Evidence cached: {completed}/{len(candidates)}; records with unavailable/error documents: {errors}",
                    flush=True,
                )
    if errors:
        raise SystemExit(
            "Some evidence requests failed or exceeded limits; review cache statuses and retry --refresh-errors."
        )


if __name__ == "__main__":
    main()
