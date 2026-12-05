"""Catalog-wide bounded dataset previews: frozen inventory -> CPU diagnostics -> verified DB."""

import argparse
import json
from pathlib import Path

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
from src.orchestration.dataset_flow import TASK_OPTIONS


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
    if target not in {"none", "local-compose", "hosted"} or (
        target == "none" and not snapshot_path and not report_path
    ):
        raise ValueError("Choose a database source or a saved input snapshot")
    if report_path is None:
        snapshot, cached = freeze_catalog(target, snapshot_path)
        report_path = profile_discoveries(snapshot, policy_path, output, cached)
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=("none", "local-compose", "hosted"), default="hosted")
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--policy", type=Path, default=CONFIG)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--init-db", action="store_true")
    args = parser.parse_args()
    try:
        with temporary_settings(
            {
                PREFECT_HOME: PROJECT_ROOT / "data/processed/prefect",
                PREFECT_SERVER_ANALYTICS_ENABLED: False,
            }
        ):
            result = preview_flow(
                target=args.target,
                snapshot_path=str(args.snapshot) if args.snapshot else None,
                policy_path=str(args.policy),
                output=str(args.output),
                init_db=args.init_db,
                report_path=str(args.report) if args.report else None,
            )
        print(json.dumps(result, indent=2))
    except Exception:
        parser.exit(
            1,
            "Dataset preview flow failed; inspect task states and sealed report. Credentials omitted.\n",
        )


if __name__ == "__main__":
    main()
