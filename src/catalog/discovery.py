"""Bounded public metadata refresh. Model weights and dataset contents stay on approved paths."""

import json
import re
from datetime import UTC, datetime

import requests

from src.catalog.dataset_metadata import dataset_metadata
from src.config import PROJECT_ROOT
from src.datasets.sources import DatasetBundle, DatasetSource
from src.evaluation.execution_bundle import digest

CONFIG = PROJECT_ROOT / "config/catalog_refresh.json"
DATASET_FIELDS = ["sha", "downloads", "likes", "cardData", "gated", "description", "lastModified"]


def revision(value):
    return value if isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}", value) else None


def entry(kind, repository, sha, *, origin, **metadata):
    if kind not in {"model", "dataset"} or not repository or not revision(sha):
        raise ValueError("Catalog entries require a repository and immutable revision")
    identity = {"kind": kind, "repository": repository, "revision": sha}
    return {**identity, "entry_id": digest(identity), "origins": [origin], **metadata}


def card_dict(info):
    value = getattr(info, "card_data", None)
    return value.to_dict() if hasattr(value, "to_dict") else value or {}


def dataset_record(info, origin):
    card = card_dict(info)
    return entry(
        "dataset",
        info.id,
        info.sha,
        origin=origin,
        source_url=f"https://huggingface.co/datasets/{info.id}/tree/{info.sha}",
        downloads=getattr(info, "downloads", None),
        likes=getattr(info, "likes", None),
        license_reported=card.get("license"),
        access="gated" if getattr(info, "gated", False) else "public",
        scope="Discovery candidate; purpose, terms, schema and reference quality need review.",
        review_status="needs_review",
        **dataset_metadata(info),
    )


def model_record(row, origin, config):
    from src.models.discovery import screen_record
    from src.models.review import declared_parents

    screen = screen_record(
        row,
        {
            "min_total_parameters_inclusive": config["model_min_parameters"],
            "max_total_parameters_inclusive": config["model_max_parameters"],
        },
    )
    if screen["status"] == "outside_initial_cohort":
        return None
    return entry(
        "model",
        row["model_id"],
        row["sha"],
        origin=origin,
        source_url=f"https://huggingface.co/{row['model_id']}/tree/{row['sha']}",
        parameter_count_reported=row.get("parameter_count_reported"),
        parameter_count_source=row.get("parameter_count_source"),
        downloads=row.get("downloads"),
        likes=row.get("likes"),
        license_reported=row.get("license_reported"),
        review_status=screen["status"],
        reason_codes=screen["reason_codes"],
        family_group="Unreviewed",
        declared_parents=declared_parents(row, {})[0],
        access="public" if row.get("private") is False and row.get("gated") is False else "unknown",
        scope="Tool-use candidate; full eligibility review pending.",
    )


def curated_entries():
    """Pinned engineering selections remain visible even when outside bounded search results."""
    models = json.loads((PROJECT_ROOT / "config/model_exploration.json").read_text())["models"]
    preflight = json.loads((PROJECT_ROOT / "config/pilot_preflight.json").read_text())["models"]
    sources = DatasetBundle.load().sources
    # Registered experiments supply reviewed pins, independently of search ranking.
    registry_path = PROJECT_ROOT / "config/experiments.json"
    experiment_models = []
    if registry_path.is_file():
        for run in json.loads(registry_path.read_text())["experiments"]:
            path = PROJECT_ROOT / run["configuration"]
            if not path.is_file():
                continue
            configuration = json.loads(path.read_text())
            for field in ("models", "new_models"):
                for spec in configuration.get(field, []):
                    if (
                        isinstance(spec, dict)
                        and spec.get("model_id")
                        and revision(spec.get("revision"))
                    ):
                        experiment_models.append(spec)
    rows = []
    for model in models + preflight + experiment_models:
        rows.append(
            entry(
                "model",
                model["model_id"],
                model["revision"],
                origin="reviewed_pin",
                source_url=f"https://huggingface.co/{model['model_id']}/tree/{model['revision']}",
                parameter_count_reported=model.get("reported_parameters", model.get("parameters")),
                family_group=model.get("family_group", "Unreviewed"),
                license_reported=model.get("license_declared", model.get("license")),
                review_status="adapter_review_deferred"
                if model.get("deferred_reason")
                else "pinned_engineering_candidate",
                scope=model.get(
                    "deferred_reason",
                    "Pinned engineering candidate; evaluation approval remains separate.",
                ),
            )
        )
    for source in sources:
        location = DatasetSource.from_config(source)
        repository = location.repository
        url = location.web_url(source["revision"])
        rows.append(
            entry(
                "dataset",
                repository,
                source["revision"],
                origin="profile_pin",
                source_url=url,
                canonical_id=source["canonical_id"],
                profile_source_key=source["source_key"],
                source=location.definition(),
                review_status="profiling_selected" if source["units"] else "metadata_only",
                scope=source.get(
                    "metadata_only_reason", f"Selected for {source['purpose']} profiling."
                ),
                purpose=source["purpose"],
                **(
                    {"languages_reported": source["languages_reported"]}
                    if source.get("languages_reported")
                    else {}
                ),
                license_evidence=source.get("license_evidence"),
            )
        )
    registry_path = json.loads(CONFIG.read_text()).get("evaluation_dataset_registry")
    if registry_path:
        registry = json.loads((PROJECT_ROOT / registry_path).read_text())
        existing = {(r["kind"], r["repository"], r["revision"]) for r in rows}
        for source in registry["datasets"]:
            key = ("dataset", source["repository"], source["revision"])
            if key in existing:
                continue
            location = DatasetSource.for_record(source)
            rows.append(
                entry(
                    *key,
                    origin="evaluation_registry",
                    source_url=location.web_url(source["revision"]),
                    source=location.definition(),
                    purpose="evaluation" if source["purpose"] == "evaluation" else "training",
                    license_reported=source.get("license"),
                    review_status="evaluation_configured",
                    scope="Configured evaluation source; imported results and content validation remain separate.",
                )
            )
            existing.add(key)
    return rows


def collect(config_path=CONFIG, *, api=None, get=None):
    from huggingface_hub import HfApi

    from src.models.discovery import collect_catalog, model_to_dict

    config = json.loads(config_path.read_text())
    if (
        not 1 <= config["model_limit_per_query"] <= 200
        or not 1 <= config["dataset_limit_per_query"] <= 100
    ):
        raise ValueError("Catalog query limits exceed bounded refresh policy")
    api, get = api or HfApi(token=False), get or requests.get
    observed = datetime.now(UTC)
    rows, failures, queries = {}, [], []

    def add(row):
        if row is None:
            return
        old = rows.get(row["entry_id"])
        rows[row["entry_id"]] = {
            **(old or {}),
            **row,
            "origins": sorted(set((old or {}).get("origins", [])) | set(row["origins"])),
        }

    def failure(name, error):
        failures.append({"query": name, "error_type": type(error).__name__})

    found, observations, errors = collect_catalog(api, config["model_limit_per_query"])
    for error in errors:
        failures.append({"query": error["query"], "error_type": error["error_type"]})
    queries.extend(
        {k: v for k, v in row.items() if k not in {"records", "error"}} for row in observations
    )
    for row in found:
        try:
            add(model_record(row, "weekly_search", config))
        except ValueError as error:
            failure("model_revision_missing", error)
    for term in config["dataset_search_terms"]:
        count = 0
        try:
            for info in api.list_datasets(
                search=term,
                sort="last_modified",
                limit=config["dataset_limit_per_query"],
                expand=DATASET_FIELDS,
            ):
                count += 1
                add(dataset_record(info, f"search:{term}"))
        except Exception as error:
            failure(f"datasets:{term}", error)
        queries.append(
            {
                "dataset_search": term,
                "returned": count,
                "limit": config["dataset_limit_per_query"],
                "reached_cap": count == config["dataset_limit_per_query"],
            }
        )
    pins = curated_entries()
    # Check current heads explicitly for curated repositories, independent of query rank.
    for kind, repository in sorted({(r["kind"], r["repository"]) for r in pins}):
        try:
            if repository.startswith("github:"):
                location = DatasetSource.for_record(
                    next(r for r in pins if r["repository"] == repository)
                )
                head = location.head(get=get)
                add(
                    entry(
                        "dataset",
                        repository,
                        head,
                        origin="weekly_head",
                        source_url=location.web_url(head),
                        source=location.definition(),
                        review_status="needs_review",
                        scope="Current upstream revision; selected profiling/evaluation pins remain unchanged.",
                    )
                )
            elif kind == "model":
                row = model_record(model_to_dict(api.model_info(repository)), "weekly_head", config)
                add(row)
            else:
                add(
                    dataset_record(
                        api.dataset_info(repository, timeout=30, expand=DATASET_FIELDS),
                        "weekly_head",
                    )
                )
        except Exception as error:
            failure(f"head:{kind}:{repository}", error)
    for row in pins:
        if row["kind"] == "dataset" and not row["repository"].startswith("github:"):
            try:
                info = api.dataset_info(
                    row["repository"], revision=row["revision"], timeout=30, expand=DATASET_FIELDS
                )
                if info.sha != row["revision"]:
                    raise ValueError("Pinned metadata revision mismatch")
                add(dataset_record(info, "pinned_metadata"))
            except Exception as error:
                failure(f"pin:dataset:{row['repository']}", error)
        add(row)
    from src.catalog.model_metadata import enrich_models

    # Reviews live in revision-bound source configurations and are joined by the
    # dashboard. Persist their values and config identities, not duplicate full
    # source-document lists and review prose in every weekly database entry.
    rows = {
        r["entry_id"]: {key: value for key, value in r.items() if key != "metadata_review"}
        for r in enrich_models(list(rows.values()))
    }
    payload = {
        "schema": "agent-discovery-catalog-v1",
        "run_id": observed.strftime("%Y%m%dT%H%M%S%fZ"),
        "observed_at": observed.isoformat(),
        "status": "partial" if failures else "complete",
        "configuration_sha256": digest(config),
        "model_reviews_sha256": digest(
            json.loads((PROJECT_ROOT / "config/model_metadata_reviews.json").read_text())
        ),
        "family_rules_sha256": digest(
            json.loads((PROJECT_ROOT / "config/model_family_rules.json").read_text())
        ),
        "queries": queries,
        "failures": failures,
        "records": sorted(rows.values(), key=lambda r: (r["kind"], r["repository"], r["revision"])),
        "scope": "Bounded nonrandom discovery, not a census. Metadata only; no weights or dataset rows downloaded. Source pins never advance automatically.",
    }
    return {**payload, "report_sha256": digest(payload)}
