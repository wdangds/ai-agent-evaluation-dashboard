"""Weekly metadata discovery -> immutable snapshot -> PostgreSQL -> complete pointer."""

import argparse
import json

from prefect import flow, task
from prefect.settings import PREFECT_HOME, PREFECT_SERVER_ANALYTICS_ENABLED, temporary_settings

from src.catalog.pipeline import OUTPUT, extract, promote, publish
from src.config import PROJECT_ROOT
from src.orchestration.dataset_flow import TASK_OPTIONS


@task(
    name="discover-models-and-datasets",
    retries=1,
    retry_delay_seconds=15,
    timeout_seconds=900,
    **TASK_OPTIONS,
)
def discover():
    return extract()


@task(name="publish-discovery-catalog", retries=2, retry_delay_seconds=[5, 15], **TASK_OPTIONS)
def publish_catalog(path, target, init_db):
    return publish(path, target, init_db)


@task(name="promote-complete-catalog", **TASK_OPTIONS)
def promote_catalog(path):
    return promote(path, OUTPUT)


@flow(name="agent-discovery-catalog", persist_result=False, log_prints=False, timeout_seconds=1150)
def catalog_flow(target="none", init_db=False, report_path=None):
    if target not in {"none", "hosted", "local-compose"} or (init_db and target == "none"):
        raise ValueError("Choose a database target when initializing")
    path = report_path or discover()
    publication = (
        publish_catalog(path, target, init_db)
        if target != "none"
        else {"publication": "not_requested"}
    )
    return {**promote_catalog(path), **publication}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=("none", "hosted", "local-compose"), default="none")
    parser.add_argument("--init-db", action="store_true")
    parser.add_argument("--report")
    args = parser.parse_args()
    try:
        with temporary_settings(
            {
                PREFECT_HOME: PROJECT_ROOT / "data/processed/prefect",
                PREFECT_SERVER_ANALYTICS_ENABLED: False,
            }
        ):
            result = catalog_flow(args.target, args.init_db, args.report)
        print(json.dumps(result, indent=2))
    except Exception:
        parser.exit(
            1, "Catalog flow failed; inspect saved report and task states. Credentials omitted.\n"
        )


if __name__ == "__main__":
    main()
