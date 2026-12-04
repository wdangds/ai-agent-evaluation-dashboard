"""Resolve missing declared parent metadata; keep unresolvable references explicit."""

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

from huggingface_hub import HfApi

from src.config import PROJECT_ROOT
from src.models.discovery import model_to_dict
from src.models.evidence import evidence_path
from src.models.review import make_node

PARENT_PATH = PROJECT_ROOT / "data/raw/huggingface/model_review_parents.json"


def fetch_parent(model_id):
    try:
        info = HfApi(token=False).model_info(
            model_id, expand=["sha", "cardData", "config", "tags", "author", "safetensors"]
        )
        record = model_to_dict(info)
        card = info.card_data.to_dict() if info.card_data is not None else {}
        record["review_card_metadata"] = card
        record["parent_metadata_collected_at"] = datetime.now(timezone.utc).isoformat()
        record["source_url"] = f"https://huggingface.co/api/models/{model_id}/revision/{info.sha}"
        return record, None
    except Exception as exc:
        return None, {
            "model_id": model_id,
            "error_type": type(exc).__name__,
            "http_status": getattr(getattr(exc, "response", None), "status_code", None),
        }


def main():
    catalog_path = PROJECT_ROOT / "data/processed/hf_model_catalog_latest.json"
    catalog = json.loads(catalog_path.read_text())
    overrides = json.loads((PROJECT_ROOT / "config/model_lineage_overrides.json").read_text())[
        "overrides"
    ]
    index = {(r["model_id"], r["sha"]): r for r in overrides}
    nodes = {}
    for record in catalog:
        path = evidence_path(record["model_id"], record["sha"])
        evidence = json.loads(path.read_text()) if path.exists() else None
        nodes[record["model_id"]] = make_node(record, evidence, index)
    existing = (
        json.loads(PARENT_PATH.read_text())
        if PARENT_PATH.exists()
        else {"records": [], "errors": []}
    )
    parents = {r["model_id"]: r for r in existing["records"]}
    for record in parents.values():
        nodes.setdefault(record["model_id"], make_node(record))
    errors = {r["model_id"]: r for r in existing["errors"]}
    frontier = [
        r["model_id"]
        for r in catalog
        if r["preliminary_screen"]["status"] == "reported_size_access_match"
    ]
    visited, attempts = set(), 0
    for depth in range(12):
        next_ids = set()
        missing = set()
        while frontier:
            model_id = frontier.pop()
            if model_id in visited:
                continue
            visited.add(model_id)
            node = nodes.get(model_id)
            if node is None:
                if model_id not in errors:
                    missing.add(model_id)
                continue
            for parent in node["parents"]:
                if parent not in visited:
                    if parent in nodes:
                        frontier.append(parent)
                    elif parent not in errors:
                        missing.add(parent)
        if not missing:
            break
        pending = sorted(missing)[: max(0, 400 - attempts)]
        if not pending:
            break
        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = {executor.submit(fetch_parent, model_id): model_id for model_id in pending}
            for future in as_completed(futures):
                record, error = future.result()
                attempts += 1
                if record:
                    parents[record["model_id"]] = record
                    nodes[record["model_id"]] = make_node(record)
                    next_ids.add(record["model_id"])
                else:
                    errors[error["model_id"]] = error
        frontier = list(next_ids)
        PARENT_PATH.parent.mkdir(parents=True, exist_ok=True)
        PARENT_PATH.write_text(
            json.dumps(
                {
                    "records": list(parents.values()),
                    "errors": list(errors.values()),
                    "source_catalog_sha256": hashlib.sha256(catalog_path.read_bytes()).hexdigest(),
                    "note": "Parent metadata resolved at collection time. Historical training-parent commits remain unknown.",
                },
                indent=2,
                default=str,
            )
            + "\n"
        )
        print(
            f"Parent pass {depth + 1}: {len(parents)} resolved, {len(errors)} inaccessible/missing",
            flush=True,
        )


if __name__ == "__main__":
    main()
