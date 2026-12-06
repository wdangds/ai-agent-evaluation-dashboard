"""Catalog-wide bounded dataset previews: frozen inventory -> CPU diagnostics -> verified DB."""

import argparse
import json
from dataclasses import dataclass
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
        if report_path is None:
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
        atomic_json(
            Path(output) / "latest_complete.json",
            {"run_id": report["run_id"], "report_path": str(Path(report_path).resolve())},
        )
        return {"run_id": report["run_id"], "counts": report["counts"], **publication}


@task(name="scan-all-supported-dataset-files", timeout_seconds=9300, **TASK_OPTIONS)
def scan_catalog(snapshot, policy_path, output, cached):
    from src.datasets import full_profiles

    with paced_requests():
        return str(
            full_profiles.run(
                snapshot, policy_path=Path(policy_path), output=Path(output), cached=cached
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
):
    from src.datasets import full_profiles

    return ProfilePipeline(scan_catalog).run(
        target=target,
        snapshot_path=snapshot_path,
        policy_path=policy_path or str(full_profiles.CONFIG),
        output=output or str(full_profiles.OUTPUT),
        report_path=report_path,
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("preview", "full", "report"))
    parser.add_argument("--target", choices=("none", "local-compose", "hosted"), default="hosted")
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--policy", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--init-db", action="store_true")
    args = parser.parse_args()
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
