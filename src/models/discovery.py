"""Collect a broad, bounded HF metadata catalog; discovery is not evaluation approval."""

import argparse
import json
from collections import Counter
from datetime import datetime, timezone

from huggingface_hub import HfApi

from src.config import PROJECT_ROOT

RAW_DIR = PROJECT_ROOT / "data" / "raw" / "huggingface"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
KNOWN_MODELS_PATH = PROCESSED_DIR / "known_hf_models.json"
NEW_MODELS_PATH = PROCESSED_DIR / "new_hf_models.json"
CATALOG_PATH = PROCESSED_DIR / "hf_model_catalog_latest.json"
SUMMARY_PATH = PROCESSED_DIR / "hf_model_discovery_summary.json"
POLICY_PATH = PROJECT_ROOT / "config" / "evaluation_policy.json"
EXPAND = [
    "author",
    "sha",
    "lastModified",
    "pipeline_tag",
    "downloads",
    "likes",
    "tags",
    "private",
    "gated",
    "safetensors",
    "gguf",
    "cardData",
    "config",
    "library_name",
]


def build_queries():
    """Overlap is intentional: preserve discovery provenance and deduplicate by repo."""
    queries = [{"name": "recent_unfiltered_size", "sort": "last_modified"}]
    for label, size_range in [
        ("small", "min:0.5B,max:2B"),
        ("medium", "min:2B,max:4B"),
        ("large", "min:4B,max:8B"),
    ]:
        for sort in ("downloads", "likes"):
            queries.append({"name": f"{label}_{sort}", "sort": sort, "num_parameters": size_range})
    # Omit parameter filters here so models lacking indexed size remain discoverable.
    for term in ("instruct", "tool", "function", "agent"):
        queries.append({"name": f"search_{term}", "search": term, "sort": "downloads"})
    return queries


def model_to_dict(model):
    """Keep reported metadata as evidence; do not infer eligibility from model names."""
    card = getattr(model, "card_data", None)
    card = card.to_dict() if hasattr(card, "to_dict") else (card or {})
    safetensors = getattr(model, "safetensors", None)
    parameter_count = (
        safetensors.get("total")
        if isinstance(safetensors, dict)
        else getattr(safetensors, "total", None)
    )
    parameter_source = "hub_safetensors_total"
    if type(parameter_count) is not int or parameter_count <= 0:
        gguf = getattr(model, "gguf", None) or {}
        parameter_count = (
            gguf.get("total") if isinstance(gguf, dict) else getattr(gguf, "total", None)
        )
        parameter_source = "hub_gguf_total"
    if type(parameter_count) is not int or parameter_count <= 0:
        parameter_count = None
    config = getattr(model, "config", None) or {}
    modified = getattr(model, "last_modified", None)
    return {
        "model_id": model.id,
        "author": getattr(model, "author", None),
        "sha": getattr(model, "sha", None),
        "last_modified": modified.isoformat() if hasattr(modified, "isoformat") else modified,
        "discovered_at": datetime.now(timezone.utc).isoformat(),
        "pipeline_tag": getattr(model, "pipeline_tag", None),
        "downloads": getattr(model, "downloads", None),
        "likes": getattr(model, "likes", None),
        "tags": getattr(model, "tags", None) or [],
        "private": getattr(model, "private", None),
        "gated": getattr(model, "gated", None),
        "parameter_count_reported": parameter_count,
        "parameter_count_source": parameter_source if parameter_count is not None else None,
        "license_reported": card.get("license"),
        "base_model_reported": card.get("base_model"),
        "base_model_relation_reported": card.get("base_model_relation"),
        "library_name": getattr(model, "library_name", None),
        "config_metadata": config,
        "source_url": f"https://huggingface.co/{model.id}",
        "evaluation_status": "needs_review",
    }


def screen_record(record, cohort):
    """Screen access/size evidence only. Passing is not full policy approval."""
    reasons = []
    count = record.get("parameter_count_reported")
    if record.get("private") is True or record.get("gated") not in (False, None):
        return {"status": "outside_initial_cohort", "reason_codes": ["M_ACCESS_PENDING"]}
    if isinstance(count, bool) or not isinstance(count, int) or count <= 0:
        reasons.append("M_PARAMETER_COUNT_UNKNOWN")
    elif (
        not cohort["min_total_parameters_inclusive"]
        <= count
        <= cohort["max_total_parameters_inclusive"]
    ):
        return {"status": "outside_initial_cohort", "reason_codes": ["M_SIZE_OUTSIDE_COHORT"]}
    if record.get("private") is None or record.get("gated") is None:
        reasons.append("M_ACCESS_PENDING")
    if not record.get("license_reported"):
        reasons.append("M_LICENSE_REVIEW_PENDING")
    return {
        "status": "needs_metadata_review" if reasons else "reported_size_access_match",
        "reason_codes": reasons,
    }


def collect_catalog(api, limit_per_query=200, queries=None, progress=None):
    """Use paginated SDK listings with a per-query cap, without downloading weights.

    One query failure preserves successful queries, but the caller must mark the run partial.
    Raw per-query records preserve observations even when a repo changes between queries.
    """
    if limit_per_query < 1:
        raise ValueError("limit_per_query must be positive")
    records = {}
    observations = []
    failures = []
    for query in queries if queries is not None else build_queries():
        name = query["name"]
        params = {key: value for key, value in query.items() if key != "name"}
        observed = []
        failure = None
        try:
            for model in api.list_models(
                pipeline_tag="text-generation",
                gated=False,
                limit=limit_per_query,
                expand=EXPAND,
                **params,
            ):
                record = model_to_dict(model)
                observed.append(record)
                existing = records.get(record["model_id"])
                if existing is None:
                    record = {**record, "discovered_via": [name]}
                    records[record["model_id"]] = record
                elif name not in existing["discovered_via"]:
                    existing["discovered_via"].append(name)
        except Exception as exc:
            # Exception details stay in local run artifacts; no credentials are supplied.
            failure = {"query": name, "error_type": type(exc).__name__, "message": str(exc)}
            failures.append(failure)
        observations.append(
            {
                "query": query,
                "limit": limit_per_query,
                "returned": len(observed),
                "reached_cap": len(observed) == limit_per_query,
                "records": observed,
                "error": failure,
            }
        )
        if progress:
            progress(f"{name}: {len(observed)} records" + (" (failed/partial)" if failure else ""))
    return sorted(records.values(), key=lambda row: row["model_id"]), observations, failures


def save_json(data, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8"
    )


def revision_key(record):
    return record["model_id"], record.get("sha")


def update_registry(records, existing):
    """Keep old revisions; merge observations for a repeated model ID/SHA."""
    merged = {revision_key(row): dict(row) for row in existing}
    new_records = []
    for record in records:
        key = revision_key(record)
        previous = merged.get(key)
        if previous is None:
            new_records.append(record)
            merged[key] = record
        else:
            merged[key] = {
                **previous,
                **record,
                "first_discovered_at": previous.get(
                    "first_discovered_at", previous.get("discovered_at")
                ),
                "discovered_via": sorted(
                    set(previous.get("discovered_via", [])) | set(record.get("discovered_via", []))
                ),
            }
    return list(merged.values()), new_records


def make_summary(records, observations, failures):
    return {
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "status": "partial" if failures else "complete_bounded_search",
        "unique_repositories": len(records),
        "queries": [
            {key: value for key, value in row.items() if key != "records"} for row in observations
        ],
        "screen_counts": dict(Counter(row["preliminary_screen"]["status"] for row in records)),
        "parameter_count_available": sum(
            row["parameter_count_reported"] is not None for row in records
        ),
        "license_reported": sum(bool(row["license_reported"]) for row in records),
        "evaluation_approved": 0,
        "query_failures": failures,
        "limitation": "Bounded nonrandom discovery, not a census or representative sample; screen matches require full review.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit-per-query", type=int, default=200)
    args = parser.parse_args()
    if args.limit_per_query < 1:
        parser.error("--limit-per-query must be positive")
    # Initial cohort is public: no account token is needed or sent.
    records, observations, failures = collect_catalog(
        HfApi(token=False),
        args.limit_per_query,
        progress=lambda message: print(message, flush=True),
    )
    policy = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
    for record in records:
        record["policy_id"] = policy["policy_id"]
        record["preliminary_screen"] = screen_record(record, policy["model_cohort"])
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    raw_path = RAW_DIR / f"models_{timestamp}.json"
    save_json({"observations": observations, "query_failures": failures}, raw_path)
    existing = json.loads(KNOWN_MODELS_PATH.read_text()) if KNOWN_MODELS_PATH.exists() else []
    updated, new_records = update_registry(records, existing)
    save_json(updated, KNOWN_MODELS_PATH)
    summary = make_summary(records, observations, failures)
    summary["raw_snapshot"] = str(raw_path.relative_to(PROJECT_ROOT))
    save_json(summary, PROCESSED_DIR / "hf_model_discovery_attempt_latest.json")
    if not failures:
        save_json(records, CATALOG_PATH)
        save_json(new_records, NEW_MODELS_PATH)
        save_json(summary, SUMMARY_PATH)
    print(json.dumps({key: value for key, value in summary.items() if key != "queries"}, indent=2))
    if failures:
        raise SystemExit(
            "Model discovery was partial; inspect query_failures before using coverage counts."
        )


if __name__ == "__main__":
    main()
