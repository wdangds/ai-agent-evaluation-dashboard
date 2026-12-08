"""Prefect reviewed-file bundle flow: validate -> extract/profile -> persist/verify -> publish pointer.

GitHub Actions supplies the weekly clock. Prefect supplies task state and retries;
there is no second schedule or continuously running worker to maintain.
"""

import argparse
import json
from pathlib import Path

from prefect import flow, task
from prefect.runtime import flow_run
from prefect.settings import PREFECT_HOME, PREFECT_SERVER_ANALYTICS_ENABLED, temporary_settings

from src.config import PROJECT_ROOT
from src.datasets.hosted_database import (
    ensure_supabase_protection,
    hosted_engine,
    initialize_supabase,
    provider_for,
)
from src.datasets.pipeline import DEFAULT_BUNDLE, run_bundle, validate_bundle
from src.datasets.profile_database import verify_stored_bundle
from src.datasets.profile_store import initialize, persist
from src.db import Database
from src.orchestration import TASK_OPTIONS


@task(name="validate-bundle", **TASK_OPTIONS)
def validate_inputs(bundle_path, target, workers, init_db):
    if target not in ("none", "local-compose", "hosted"):
        raise ValueError("target must be none, local-compose, or hosted")
    if not 1 <= workers <= 8:
        raise ValueError("workers must be 1..8")
    if init_db and target == "none":
        raise ValueError("init_db requires a database target")
    bundle = json.loads(Path(bundle_path).read_text())
    validate_bundle(bundle)
    return {"bundle_id": bundle["bundle_id"], "target": target}


@task(name="extract-validate-profile-bundle", timeout_seconds=1500, **TASK_OPTIONS)
def profile_bundle(bundle_path, cache_dir, output_dir, offline, workers, skip_tokens):
    _, directory = run_bundle(
        bundle_path,
        cache_dir,
        output_dir,
        offline=offline,
        workers=workers,
        skip_tokens=skip_tokens,
    )
    return str(directory / "report.json")


@task(name="verify-saved-report", **TASK_OPTIONS)
def inspect_report(report_path):
    report = json.loads(Path(report_path).read_text())
    if report.get("status") not in ("completed", "completed_with_findings", "failed"):
        raise ValueError("Saved report has an unknown pipeline status")
    return {"run_id": report["run_id"], "status": report["status"]}


def local_engine():
    return Database("local-compose").engine()


@task(name="persist-and-verify-bundle", retries=2, retry_delay_seconds=[5, 15], **TASK_OPTIONS)
def publish_bundle(report_path, target, init_db):
    """Secrets are resolved inside the task, never passed as Prefect parameters."""
    engine = None
    try:
        report = json.loads(Path(report_path).read_text())
        engine = hosted_engine() if target == "hosted" else local_engine()
        supabase = target == "hosted" and provider_for(engine.url) == "supabase"
        if init_db:
            initialize(engine)
            if supabase:
                initialize_supabase(engine)
        if supabase:
            ensure_supabase_protection(engine)
        # Retain failed attempts for audit; the dashboard still selects complete runs.
        persist(engine, report)
        return verify_stored_bundle(engine, report)
    except Exception:
        # Driver exceptions can contain private connection details. Do not send them
        # into Prefect's task failure logs or stored exception state.
        raise RuntimeError(
            "Database persistence failed. Check the private connection, migration, "
            "network, and report identity using the database verification CLI."
        ) from None
    finally:
        if engine is not None:
            engine.dispose()


@task(name="publish-latest-complete-pointer", **TASK_OPTIONS)
def publish_pointer(report_path, output_dir, promote):
    report_path = Path(report_path)
    report = json.loads(report_path.read_text())
    if report["status"] == "failed":
        raise RuntimeError(
            "Bundle extraction/profiling failed; the previous complete pointer is preserved"
        )
    if promote:
        pointer = Path(output_dir) / "latest_complete.json"
        pointer.parent.mkdir(parents=True, exist_ok=True)
        temporary = pointer.with_name(f".latest_{report['run_id']}.tmp")
        temporary.write_text(
            json.dumps(
                {
                    "run_id": report["run_id"],
                    "report_path": str(report_path.resolve()),
                    "status": report["status"],
                },
                indent=2,
            )
            + "\n"
        )
        temporary.replace(pointer)
    return {"run_id": report["run_id"], "status": report["status"], "report_path": str(report_path)}


@flow(name="agent-dataset-bundle", persist_result=False, log_prints=False, timeout_seconds=1750)
def dataset_bundle_flow(
    bundle_path: str = str(DEFAULT_BUNDLE),
    cache_dir: str = str(PROJECT_ROOT / "data/raw/dataset_profiles/cache"),
    output_dir: str = str(PROJECT_ROOT / "data/processed/dataset_profiles"),
    target: str = "none",
    offline: bool = False,
    workers: int = 2,
    skip_tokens: bool = False,
    init_db: bool = False,
    report_path: str | None = None,
):
    validate_inputs(bundle_path, target, workers, init_db)
    saved_replay = report_path is not None
    if not saved_replay:
        report_path = profile_bundle(
            bundle_path, cache_dir, output_dir, offline, workers, skip_tokens
        )
    observed = inspect_report(report_path)
    receipt = {
        "prefect_flow_run_id": str(flow_run.id),
        "target": target,
        "saved_report_replay": saved_replay,
        "run_id": observed["run_id"],
        "pipeline_status": observed["status"],
        "publication": "not_requested",
    }
    try:
        if target != "none":
            receipt["database"] = publish_bundle(report_path, target, init_db)
            receipt["publication"] = "verified"
        result = publish_pointer(report_path, output_dir, not saved_replay)
        receipt["flow_status"] = "completed"
        return {**result, "target": target, "publication": receipt["publication"]}
    except Exception:
        receipt["flow_status"] = "failed"
        raise
    finally:
        (Path(report_path).parent / "orchestration.json").write_text(
            json.dumps(receipt, indent=2) + "\n"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE)
    parser.add_argument(
        "--cache-dir", type=Path, default=PROJECT_ROOT / "data/raw/dataset_profiles/cache"
    )
    parser.add_argument(
        "--output-dir", type=Path, default=PROJECT_ROOT / "data/processed/dataset_profiles"
    )
    parser.add_argument("--target", choices=("none", "local-compose", "hosted"), default="none")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--skip-tokens", action="store_true")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--init-db", action="store_true")
    parser.add_argument(
        "--report", type=Path, help="Replay one saved report without extracting again"
    )
    args = parser.parse_args()
    print(
        "Scope: reviewed · configured source files; catalog profiling uses src.datasets.pipeline --scope catalog",
        flush=True,
    )
    try:
        with temporary_settings(
            {
                PREFECT_HOME: PROJECT_ROOT / "data/processed/prefect",
                PREFECT_SERVER_ANALYTICS_ENABLED: False,
            }
        ):
            result = dataset_bundle_flow(
                bundle_path=str(args.bundle),
                cache_dir=str(args.cache_dir),
                output_dir=str(args.output_dir),
                target=args.target,
                offline=args.offline,
                workers=args.workers,
                skip_tokens=args.skip_tokens,
                init_db=args.init_db,
                report_path=str(args.report) if args.report else None,
            )
        print(json.dumps(result, indent=2))
    except Exception:
        parser.exit(1, "Prefect bundle flow failed; inspect its task states and saved reports.\n")


if __name__ == "__main__":
    main()
