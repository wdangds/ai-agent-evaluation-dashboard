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
from src.datasets.pipeline import __doc__ as pipeline_description
from src.datasets.profile_database import verify_stored_bundle
from src.datasets.profile_store import initialize, persist
from src.datasets.sources import DatasetBundle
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


def invoke_flow(operation, **options):
    """Use the existing Prefect lifecycle, keeping its local state inside the project."""
    from prefect.settings import PREFECT_HOME, PREFECT_SERVER_ANALYTICS_ENABLED, temporary_settings

    with temporary_settings(
        {
            PREFECT_HOME: PROJECT_ROOT / "data/processed/prefect",
            PREFECT_SERVER_ANALYTICS_ENABLED: False,
        }
    ):
        return operation(**options)


def catalog_command(args, parser):
    """Catalog mode always uses the shared full-file scanner or a sealed-report replay."""
    from src.datasets import full_profiles, preview_store
    from src.orchestration.profiles import full_profile_flow

    if args.load_db:
        parser.error("Catalog publication uses --target local-compose/hosted, not --load-db")
    if args.workers is not None:
        parser.error(
            "--workers applies to reviewed files; catalog workers are configured in dataset_full_profiles.json"
        )
    output = args.output_dir or full_profiles.OUTPUT
    report = args.load_report
    if args.offline and report is None:
        pointer = output / "latest_complete.json"
        if not pointer.is_file():
            parser.error(
                "Offline catalog mode needs a saved full-profile report: use --report PATH, or --scope reviewed --offline for cached reviewed files. No sources were requested."
            )
        report = Path(json.loads(pointer.read_text())["report_path"])
    if args.snapshot and report:
        parser.error("Choose --snapshot to scan a catalog or --report to replay its frozen results")
    if report:
        if not report.is_file():
            parser.error("Saved full-profile report does not exist")
        saved = json.loads(report.read_text())
        preview_store.validate(saved)
        if saved.get("policy", {}).get("profiling_mode") != "full":
            parser.error(
                "Catalog replay requires a full-profile report, not a sample or reviewed-file report"
            )
    target = args.target or "none"
    if target == "none" and not args.snapshot and not report:
        parser.error(
            "Catalog mode needs --snapshot PATH or --target local-compose/hosted. Use --scope reviewed for configured selected files."
        )
    if args.init_db and target == "none":
        parser.error("--init-db requires --target local-compose/hosted")
    print(
        "Scope: catalog · "
        + (
            "replaying saved full-profile evidence; no source requests"
            if report
            else "all retained dataset versions; full supported-file scans"
        ),
        flush=True,
    )
    result = invoke_flow(
        full_profile_flow,
        target=target,
        snapshot_path=str(args.snapshot) if args.snapshot else None,
        bundle_path=str(args.bundle),
        policy_path=str(args.policy) if args.policy else None,
        output=str(output),
        report_path=str(report) if report else None,
        use_tokens=not args.skip_tokens,
        init_db=args.init_db,
    )
    print(json.dumps({"scope": "catalog", **result}, indent=2))
    if args.strict and any(
        key != "full_profiled" and count for key, count in result["counts"].items()
    ):
        raise SystemExit(2)


def pipeline_main():
    parser = argparse.ArgumentParser(description=pipeline_description)
    parser.add_argument(
        "--bundle",
        type=Path,
        default=DEFAULT_BUNDLE,
        help="Dynamic catalog registry and optional reviewed source overrides",
    )
    parser.add_argument(
        "--scope",
        choices=("catalog", "reviewed"),
        help="Defaults to the bundle's declared scope (catalog for the project registry)",
    )
    parser.add_argument(
        "--target",
        choices=("none", "local-compose", "hosted"),
        help="Publish through the existing Prefect flow; catalog mode also reads its inventory from this database",
    )
    parser.add_argument(
        "--snapshot",
        type=Path,
        help="Frozen catalog snapshot or full-profile input.json for catalog scope",
    )
    parser.add_argument("--policy", type=Path, help="Full-file scan policy for catalog scope")
    parser.add_argument(
        "--cache-dir", type=Path, default=PROJECT_ROOT / "data/raw/dataset_profiles/cache"
    )
    parser.add_argument(
        "--output-dir",
        "--output",
        type=Path,
        help="Run outputs; defaults to the selected scope’s directory",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="No source requests: replay a saved catalog report, or rescan cached reviewed files",
    )
    parser.add_argument("--skip-tokens", action="store_true")
    parser.add_argument(
        "--workers",
        type=int,
        help="Reviewed-file workers (default 2); catalog uses its scan policy",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Nonzero exit for data-quality findings as well as extraction failures",
    )
    parser.add_argument("--load-db", action="store_true")
    parser.add_argument(
        "--init-db",
        action="store_true",
        help="Apply the additive profiling migration before loading",
    )
    parser.add_argument(
        "--load-report",
        "--report",
        type=Path,
        help="Replay a saved report for the selected scope without requesting source data",
    )
    args = parser.parse_args()
    args.scope = args.scope or DatasetBundle.load(args.bundle).default_scope
    if args.scope == "catalog":
        try:
            catalog_command(args, parser)
        except Exception as error:
            parser.exit(
                1,
                f"Catalog profiling failed ({type(error).__name__}); previous evidence retained. No private connection details were printed.\n",
            )
        return
    if args.snapshot or args.policy:
        parser.error("--snapshot and --policy belong to catalog scope")
    args.output_dir = args.output_dir or PROJECT_ROOT / "data/processed/dataset_profiles"
    args.workers = args.workers if args.workers is not None else 2
    print("Scope: reviewed · configured source files and schema/reference checks", flush=True)
    if args.target is not None:
        if args.load_db:
            parser.error("Use --target or legacy --load-db, not both")
        result = invoke_flow(
            dataset_bundle_flow,
            bundle_path=str(args.bundle),
            cache_dir=str(args.cache_dir),
            output_dir=str(args.output_dir),
            target=args.target,
            offline=args.offline,
            workers=args.workers,
            skip_tokens=args.skip_tokens,
            init_db=args.init_db,
            report_path=str(args.load_report) if args.load_report else None,
        )
        print(json.dumps({"scope": "reviewed", **result}, indent=2))
        return
    if not 1 <= args.workers <= 8:
        parser.error("--workers must be 1..8")
    if (args.init_db or args.load_report) and not args.load_db:
        parser.error("--init-db and --load-report require --load-db")
    if args.load_report:
        report, directory = json.loads(args.load_report.read_text()), args.load_report.parent
    else:
        report, directory = run_bundle(
            args.bundle,
            args.cache_dir,
            args.output_dir,
            offline=args.offline,
            workers=args.workers,
            skip_tokens=args.skip_tokens,
        )
    if args.load_db:
        from src.datasets.profile_store import initialize, persist
        from src.db import get_engine

        engine = get_engine()
        if args.init_db:
            initialize(engine)
        persist(engine, report)
        print("Database transaction committed")
    # Promote only after successful optional DB persistence; a failed run cannot hide the last complete one.
    if not args.load_report and report["status"] != "failed":
        pointer = args.output_dir / "latest_complete.json"
        temporary = pointer.with_name(f".latest_{report['run_id']}.tmp")
        temporary.write_text(
            json.dumps(
                {
                    "run_id": report["run_id"],
                    "report_path": str(directory / "report.json"),
                    "status": report["status"],
                },
                indent=2,
            )
            + "\n"
        )
        temporary.replace(pointer)
    print(f"Status: {report['status']}; report: {directory / 'report.md'}")
    raise SystemExit(
        1
        if report["status"] == "failed"
        else (2 if args.strict and report["status"] != "completed" else 0)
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
