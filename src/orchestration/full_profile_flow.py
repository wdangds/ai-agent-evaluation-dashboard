"""Weekly full-file catalog profiling with automatic manifests and reusable revision checkpoints."""

import argparse
import json
from pathlib import Path

from prefect import flow, task
from prefect.settings import PREFECT_HOME, PREFECT_SERVER_ANALYTICS_ENABLED, temporary_settings

from src.config import PROJECT_ROOT
from src.datasets import full_profiles, preview_store
from src.datasets.preview_rate import paced_requests
from src.datasets.preview_reporting import write_reports
from src.evaluation.checkpoints import atomic_json
from src.orchestration.dataset_flow import TASK_OPTIONS
from src.orchestration.preview_flow import freeze_catalog, publish_previews


@task(name="scan-all-supported-dataset-files", timeout_seconds=9300, **TASK_OPTIONS)
def scan_catalog(snapshot, policy_path, output, cached):
    with paced_requests():
        return str(
            full_profiles.run(
                snapshot, policy_path=Path(policy_path), output=Path(output), cached=cached
            )
        )


@flow(
    name="agent-dataset-full-profiles", persist_result=False, log_prints=False, timeout_seconds=9600
)
def full_profile_flow(
    target="hosted",
    snapshot_path=None,
    policy_path=str(full_profiles.CONFIG),
    output=str(full_profiles.OUTPUT),
    report_path=None,
):
    if target not in {"none", "local-compose", "hosted"} or (
        target == "none" and not snapshot_path and not report_path
    ):
        raise ValueError("Choose a database source or frozen catalog snapshot")
    if report_path is None:
        snapshot, cached = freeze_catalog(target, snapshot_path)
        report_path = scan_catalog(snapshot, policy_path, output, cached)
    report = json.loads(Path(report_path).read_text())
    preview_store.validate(report)
    write_reports(report, Path(report_path).parent)
    publication = (
        publish_previews(report_path, target)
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
    parser.add_argument("--target", choices=("hosted", "local-compose", "none"), default="hosted")
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--policy", type=Path, default=full_profiles.CONFIG)
    parser.add_argument("--output", type=Path, default=full_profiles.OUTPUT)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    try:
        with temporary_settings(
            {
                PREFECT_HOME: PROJECT_ROOT / "data/processed/prefect",
                PREFECT_SERVER_ANALYTICS_ENABLED: False,
            }
        ):
            result = full_profile_flow(
                target=args.target,
                snapshot_path=str(args.snapshot) if args.snapshot else None,
                policy_path=str(args.policy),
                output=str(args.output),
                report_path=str(args.report) if args.report else None,
            )
        print(json.dumps(result, indent=2))
    except Exception:
        parser.exit(
            1, "Full profiling failed; inspect sealed outcomes/task states. Credentials omitted.\n"
        )


if __name__ == "__main__":
    main()
