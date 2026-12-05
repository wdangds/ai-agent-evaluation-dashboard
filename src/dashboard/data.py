"""Read a coherent stored bundle; dashboard requests never run ingestion or DDL."""

import subprocess
from copy import deepcopy
from functools import lru_cache

from sqlalchemy import create_engine, select

from src.config import PROJECT_ROOT
from src.datasets.profile_database import local_compose_url
from src.datasets.profile_store import links, profiles, runs
from src.db import get_engine

COMPLETE = ("completed", "completed_with_findings")
NAMES = {
    "bfcl": "BFCL",
    "toolace": "ToolACE",
    "glaive": "Glaive v2",
    "xlam": "xLAM / APIGen",
}
PURPOSES = {"evaluation": "Evaluation candidate", "training": "Training"}


@lru_cache(maxsize=3)
def dashboard_engine(local_compose=False, hosted=False):
    """Connect lazily, retaining private credentials only in server memory."""
    if hosted:
        if local_compose:
            raise ValueError("Choose either the local Compose database or the hosted database")
        from src.datasets.hosted_database import hosted_engine

        return hosted_engine(read_only=True)
    configured = get_engine()
    url = configured.url
    configured.dispose()
    if local_compose:
        published = subprocess.run(
            ["docker", "compose", "port", "db", "5432"],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
        url = local_compose_url(url, published.stdout)
    options = {}
    if url.get_backend_name() == "postgresql":
        options = {
            "connect_timeout": 8,
            "options": "-c statement_timeout=8000 -c default_transaction_read_only=on",
        }
    return create_engine(url, connect_args=options, pool_pre_ping=True, hide_parameters=True)


def read_snapshot(engine):
    """Select one complete run and only its linked profile versions.

    Run IDs are pipeline-generated UTC timestamps, so descending IDs are chronological.
    Browser payloads omit local artifact paths and entire upstream API response bodies.
    """
    with engine.connect() as connection:
        latest = connection.execute(
            select(runs.c.run_id, runs.c.report)
            .where(runs.c.status.in_(COMPLETE))
            .order_by(runs.c.run_id.desc())
            .limit(1)
        ).first()
        if latest is None:
            return {"state": "empty"}
        run_id, report = latest
        stored = dict(
            connection.execute(
                select(links.c.unit_key, profiles.c.profile)
                .join(profiles, profiles.c.profile_id == links.c.profile_id)
                .where(links.c.run_id == run_id)
            ).all()
        )
        expected = {
            unit["unit_key"]: unit["profile_id"] for unit in report["units"] if "profile_id" in unit
        }
        if {key: value["profile_id"] for key, value in stored.items()} != expected:
            raise ValueError("Stored bundle links are incomplete")
        history = [
            dict(row)
            for row in connection.execute(
                select(runs.c.run_id, runs.c.status).order_by(runs.c.run_id.desc()).limit(20)
            ).mappings()
        ]
    units = []
    for unit in report["units"]:
        if unit["unit_key"] not in stored:
            continue
        stable = deepcopy(stored[unit["unit_key"]])
        stable.update({key: unit.get(key) for key in ("purpose", "status", "coverage")})
        units.append(stable)
    source_keys = (
        "source_key",
        "canonical_id",
        "metadata_url",
        "revision",
        "status",
        "reason",
        "head_revision",
        "revision_update_available",
        "license_review",
    )
    snapshot = {
        key: deepcopy(report.get(key))
        for key in (
            "run_id",
            "status",
            "bundle_id",
            "started_at",
            "completed_at",
            "coverage",
            "bundle_sha256",
            "profiler_sha256",
            "offline_replay",
            "definitions",
            "limitations",
            "overlaps",
            "versions",
        )
    }
    snapshot.update(
        state="ready",
        units=units,
        sources=[
            {
                **{key: source.get(key) for key in source_keys},
                "metadata_fetched_at": (source.get("metadata_artifact") or {}).get("fetched_at"),
            }
            for source in report["sources"]
        ],
        tokenizer=deepcopy((report.get("tokenizer") or {}).get("spec", {})),
        history=history,
    )
    return snapshot


def load_snapshot(engine=None, *, local_compose=False, hosted=False):
    """Use a safe user-facing error rather than leaking driver/connection details."""
    try:
        return read_snapshot(
            engine if engine is not None else dashboard_engine(local_compose, hosted)
        )
    except Exception:
        return {
            "state": "unavailable",
            "message": "The dataset database is unavailable or its profiling tables are incomplete. "
            "Check the database connection and load a completed bundle, then refresh.",
        }


def filtered_units(snapshot, dataset="all", purpose="all", status="all", sort="dataset"):
    units = [
        unit
        for unit in snapshot.get("units", [])
        if (
            dataset == "all"
            or unit["canonical_id"] == dataset
            or unit.get("catalog_entry_id") == dataset
        )
        and (purpose == "all" or unit.get("purpose") == purpose)
        and (status == "all" or unit.get("status") == status)
    ]
    metric = {"rows": "rows_seen", "duplicates": "duplicate_initial_input_rows"}.get(sort)
    if metric:
        return sorted(
            units,
            key=lambda unit: (-(unit["metrics"].get(metric) or 0), unit["unit_key"]),
        )
    return sorted(units, key=lambda unit: (unit["canonical_id"], unit["unit_key"]))


def summary(snapshot):
    units = snapshot.get("units", [])
    return {
        "datasets": len({unit["canonical_id"] for unit in units}),
        "files": len(units),
        "rows": sum(unit["metrics"].get("rows_seen", 0) for unit in units),
        "review": sum(unit.get("status") == "needs_review" for unit in units),
    }


def load_model_snapshot(engine=None, *, local_compose=False, hosted=False, evidence=None):
    import json

    from src.catalog.coverage import annotate, scored_coverage
    from src.catalog.discovery import CONFIG, entry
    from src.evaluation.model_store import read_snapshot as read_models

    try:
        selected_engine = engine if engine is not None else dashboard_engine(local_compose, hosted)
        snapshot = read_models(selected_engine)
        if snapshot.get("state") == "ready":
            if evidence is None:
                with selected_engine.connect() as connection:
                    evidence = scored_coverage(connection, json.loads(CONFIG.read_text()))
            statuses = {
                (r["repository"], r["revision"]): r["evaluation_status"]
                for r in annotate(
                    [
                        entry(
                            "model",
                            row["model"]["model_id"],
                            row["model"]["revision"],
                            origin="smoke_evidence",
                        )
                        for row in snapshot["models"]
                    ],
                    evidence,
                    None,
                )
                if r["kind"] == "model"
            }
            for row in snapshot["models"]:
                row["evaluation_status"] = statuses[
                    (row["model"]["model_id"], row["model"]["revision"])
                ]
        return snapshot
    except Exception:
        return {
            "state": "unavailable",
            "message": "Model evidence is unavailable. Run the model bundle import, then refresh.",
        }


def load_catalog_snapshot(engine=None, *, local_compose=False, hosted=False):
    from src.dashboard.repository import read_catalog

    try:
        return read_catalog(
            engine if engine is not None else dashboard_engine(local_compose, hosted)
        )
    except Exception:
        return {
            "state": "unavailable",
            "message": "The discovery catalog is unavailable. Check its weekly refresh and database schema.",
        }
