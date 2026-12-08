"""Catalog profiling, quality audits and reports over frozen inventories and verified evidence."""

import argparse
import json
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Callable

from prefect import flow, task
from prefect.settings import PREFECT_HOME, PREFECT_SERVER_ANALYTICS_ENABLED, temporary_settings

from src.catalog.coverage import read_snapshot as read_catalog
from src.config import PROJECT_ROOT
from src.datasets import preview_store
from src.datasets.hosted_database import provider_for
from src.datasets.preview_rate import paced_requests
from src.datasets.preview_reporting import write_reports
from src.datasets.previews import CONFIG, OUTPUT, run
from src.evaluation.checkpoints import atomic_json
from src.evaluation.result_pipeline import database
from src.orchestration import TASK_OPTIONS


@task(name="freeze-preview-catalog", retries=2, retry_delay_seconds=[5, 15], **TASK_OPTIONS)
def freeze_catalog(target, snapshot_path=None):
    if snapshot_path:
        return json.loads(Path(snapshot_path).read_text()), None
    engine = None
    try:
        engine = database(target)
        snapshot = read_catalog(engine)
        with engine.connect() as connection:
            previous = preview_store.read_snapshot(connection)
        return snapshot, previous if previous.get("state") == "ready" else None
    except Exception:
        raise RuntimeError(
            "Cannot freeze dataset catalog/preview inventory; inspect database connectivity and schema."
        ) from None
    finally:
        if engine is not None:
            engine.dispose()


@task(name="profile-discovered-dataset-bundle", timeout_seconds=2400, **TASK_OPTIONS)
def profile_discoveries(snapshot, policy_path, output, cached):
    with paced_requests():
        return str(run(snapshot, policy_path=Path(policy_path), output=Path(output), cached=cached))


@task(name="publish-dataset-previews", retries=2, retry_delay_seconds=[5, 15], **TASK_OPTIONS)
def publish_previews(report_path, target, init_db=False):
    report = json.loads(Path(report_path).read_text())
    preview_store.validate(report)
    engine = None
    try:
        engine = database(target)
        supabase = target == "hosted" and provider_for(engine.url) == "supabase"
        if init_db:
            preview_store.initialize(engine, supabase=supabase)
        return preview_store.persist(engine, report, supabase=supabase)
    except Exception:
        raise RuntimeError(
            "Dataset preview publication failed; credentials omitted. Verify schema/report/network locally."
        ) from None
    finally:
        if engine is not None:
            engine.dispose()


@dataclass
class ProfilePipeline:
    """One freeze/scan/validate/publish/promote lifecycle for both profiling modes."""

    scanner: Callable

    def run(self, *, target, snapshot_path, policy_path, output, report_path=None, init_db=False):
        if (
            target not in {"none", "local-compose", "hosted"}
            or (target == "none" and not snapshot_path and not report_path)
            or (init_db and target == "none")
        ):
            raise ValueError("Choose a database source or a saved input snapshot")
        replay = report_path is not None
        if not replay:
            snapshot, cached = freeze_catalog(target, snapshot_path)
            report_path = self.scanner(snapshot, policy_path, output, cached)
        report = json.loads(Path(report_path).read_text())
        preview_store.validate(report)
        write_reports(report, Path(report_path).parent)
        publication = (
            publish_previews(report_path, target, init_db)
            if target != "none"
            else {"publication": "not_requested"}
        )
        if not replay:
            atomic_json(
                Path(output) / "latest_complete.json",
                {"run_id": report["run_id"], "report_path": str(Path(report_path).resolve())},
            )
        return {
            "run_id": report["run_id"],
            "counts": report["counts"],
            "saved_report_replay": replay,
            **publication,
        }


@task(name="scan-all-supported-dataset-files", timeout_seconds=9300, **TASK_OPTIONS)
def scan_catalog(snapshot, policy_path, output, cached, bundle_path=None, use_tokens=True):
    from src.datasets import full_profiles

    with paced_requests():
        return str(
            full_profiles.run(
                snapshot,
                policy_path=Path(policy_path),
                output=Path(output),
                cached=cached,
                bundle_path=bundle_path or full_profiles.BUNDLE,
                use_tokens=use_tokens,
            )
        )


@flow(
    name="agent-dataset-discovery-previews",
    persist_result=False,
    log_prints=False,
    timeout_seconds=2650,
)
def preview_flow(
    target="hosted",
    snapshot_path=None,
    policy_path=str(CONFIG),
    output=str(OUTPUT),
    init_db=False,
    report_path=None,
):
    return ProfilePipeline(profile_discoveries).run(
        target=target,
        snapshot_path=snapshot_path,
        policy_path=policy_path,
        output=output,
        init_db=init_db,
        report_path=report_path,
    )


@flow(
    name="agent-dataset-full-profiles", persist_result=False, log_prints=False, timeout_seconds=9600
)
def full_profile_flow(
    target="hosted",
    snapshot_path=None,
    policy_path=None,
    output=None,
    report_path=None,
    bundle_path=None,
    use_tokens=True,
    init_db=False,
):
    from src.datasets import full_profiles
    from src.datasets.sources import DatasetBundle

    return ProfilePipeline(
        partial(scan_catalog, bundle_path=bundle_path, use_tokens=use_tokens)
    ).run(
        target=target,
        snapshot_path=snapshot_path,
        policy_path=policy_path
        or str(DatasetBundle.load(bundle_path or full_profiles.BUNDLE).full_policy),
        output=output or str(full_profiles.OUTPUT),
        report_path=report_path,
        init_db=init_db,
    )


@task(
    name="generate-database-wide-dataset-report",
    retries=2,
    retry_delay_seconds=[5, 15],
    **TASK_OPTIONS,
)
def generate_database_report(target, snapshot_path, output):
    try:
        from src.datasets.reporting import OUTPUT as REPORT_OUTPUT
        from src.datasets.reporting import DatasetReport

        report = (
            DatasetReport.from_file(snapshot_path)
            if snapshot_path
            else DatasetReport.from_database(target)
        )
        return report.write(output or REPORT_OUTPUT)
    except Exception:
        raise RuntimeError(
            "Database dataset report failed; retain previous reports and inspect source publication availability. Private details omitted."
        ) from None


@flow(
    name="agent-dataset-database-report",
    persist_result=False,
    log_prints=False,
    timeout_seconds=600,
)
def database_report_flow(target="hosted", snapshot_path=None, output=None):
    return generate_database_report(target, snapshot_path, output)


@task(name="audit-dataset-quality", timeout_seconds=6300, **TASK_OPTIONS)
def audit_quality(snapshot_path, profiles_path, policy_path, output, offline):
    from src.datasets.quality import CONFIG as QUALITY_CONFIG
    from src.datasets.quality import OUTPUT as QUALITY_OUTPUT
    from src.datasets.quality import document, run

    profile_path = Path(profiles_path)
    if snapshot_path:
        snapshot = document(snapshot_path)
    else:
        frozen = document(profile_path.parent / "input.json")
        snapshot = {
            "state": "ready",
            "run_id": frozen["catalog_run_id"],
            "records": frozen["datasets"],
        }
    with paced_requests():
        return str(
            run(
                snapshot,
                document(profile_path),
                policy_path=policy_path or QUALITY_CONFIG,
                output=output or QUALITY_OUTPUT,
                offline=offline,
                local=[PROJECT_ROOT / "data/raw/dataset_profiles/cache"],
            )
        )


@task(name="publish-dataset-quality", retries=2, retry_delay_seconds=[5, 15], **TASK_OPTIONS)
def publish_quality(report_path, target, init_db=False):
    from src.datasets import quality_store

    report = json.loads(Path(report_path).read_text())
    quality_store.validate(report)
    engine = database(target)
    try:
        if init_db:
            quality_store.initialize(
                engine, supabase=target == "hosted" and provider_for(engine.url) == "supabase"
            )
        return quality_store.persist(engine, report)
    finally:
        engine.dispose()


@flow(name="agent-dataset-quality", persist_result=False, log_prints=False, timeout_seconds=6600)
def quality_flow(
    target="none",
    snapshot_path=None,
    profiles_path=None,
    policy_path=None,
    output=None,
    report_path=None,
    init_db=False,
    offline=False,
):
    if target not in {"none", "local-compose", "hosted"} or (not report_path and not profiles_path):
        raise ValueError("Quality audit requires a full-profile report or a saved quality report")
    path = report_path or audit_quality(snapshot_path, profiles_path, policy_path, output, offline)
    from src.datasets import quality_store

    report = json.loads(Path(path).read_text())
    quality_store.validate(report)
    published = (
        publish_quality(path, target, init_db)
        if target != "none"
        else {"publication": "not_requested"}
    )
    return {"report": str(path), "summary": report["summary"], **published}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("preview", "full", "report", "quality"))
    parser.add_argument("--target", choices=("none", "local-compose", "hosted"), default="hosted")
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--policy", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--init-db", action="store_true")
    parser.add_argument("--profiles", type=Path, help="Frozen full-profile input for quality mode")
    parser.add_argument(
        "--offline", action="store_true", help="Quality audit from cached content only"
    )
    args = parser.parse_args()
    if args.mode != "quality" and (args.profiles or args.offline):
        parser.error("--profiles and --offline belong to quality mode")
    if args.mode == "quality" and not (args.profiles or args.report):
        parser.error("Quality mode requires --profiles PATH or --report PATH")
    if args.mode == "report" and (
        args.policy or args.report or args.init_db or (args.target == "none" and not args.snapshot)
    ):
        parser.error(
            "Report mode reads --target hosted/local-compose or --snapshot; it does not initialize or profile sources"
        )
    try:
        with temporary_settings(
            {
                PREFECT_HOME: PROJECT_ROOT / "data/processed/prefect",
                PREFECT_SERVER_ANALYTICS_ENABLED: False,
            }
        ):
            if args.mode == "quality":
                result = quality_flow(
                    target=args.target,
                    snapshot_path=str(args.snapshot) if args.snapshot else None,
                    profiles_path=str(args.profiles) if args.profiles else None,
                    policy_path=str(args.policy) if args.policy else None,
                    output=str(args.output) if args.output else None,
                    report_path=str(args.report) if args.report else None,
                    init_db=args.init_db,
                    offline=args.offline,
                )
                print(json.dumps(result, indent=2))
                return
            if args.mode == "report":
                result = database_report_flow(
                    target=args.target,
                    snapshot_path=str(args.snapshot) if args.snapshot else None,
                    output=str(args.output) if args.output else None,
                )
                print(json.dumps(result, indent=2))
                return
            if args.mode == "full" and args.init_db:
                parser.error("Initialize the shared preview schema using preview mode first")
            defaults = None
            if args.mode == "full":
                from src.datasets import full_profiles

                defaults = full_profiles
            operation = full_profile_flow if args.mode == "full" else preview_flow
            options = {} if args.mode == "full" else {"init_db": args.init_db}
            result = operation(
                target=args.target,
                snapshot_path=str(args.snapshot) if args.snapshot else None,
                policy_path=str(args.policy or (defaults.CONFIG if defaults else CONFIG)),
                output=str(args.output or (defaults.OUTPUT if defaults else OUTPUT)),
                **options,
                report_path=str(args.report) if args.report else None,
            )
        print(json.dumps(result, indent=2))
    except Exception:
        parser.exit(
            1,
            "Dataset profiling/report flow failed; inspect task states and retained reports. Credentials omitted.\n",
        )


if __name__ == "__main__":
    main()
