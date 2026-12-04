"""CPU-only Prefect model evidence flow. GPU submission/queueing stays on UVA."""

import argparse
import json

from prefect import flow, task
from prefect.settings import PREFECT_HOME, PREFECT_SERVER_ANALYTICS_ENABLED, temporary_settings

from src.config import PROJECT_ROOT
from src.evaluation.model_pipeline import run_pipeline
from src.orchestration.dataset_flow import TASK_OPTIONS


@task(
    name="validate-publish-model-evidence", retries=2, retry_delay_seconds=[5, 15], **TASK_OPTIONS
)
def import_evidence(target, init_db):
    return run_pipeline(target=target, init_db=init_db)


@flow(
    name="agent-model-evidence-bundle", persist_result=False, log_prints=False, timeout_seconds=180
)
def model_evidence_flow(target="none", init_db=False):
    return import_evidence(target, init_db)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=("none", "hosted", "local-compose"), default="none")
    parser.add_argument("--init-db", action="store_true")
    args = parser.parse_args()
    try:
        with temporary_settings(
            {
                PREFECT_HOME: PROJECT_ROOT / "data/processed/prefect",
                PREFECT_SERVER_ANALYTICS_ENABLED: False,
            }
        ):
            result = model_evidence_flow(target=args.target, init_db=args.init_db)
        print(json.dumps(result, indent=2))
    except Exception:
        parser.exit(1, "Model evidence flow failed; inspect task state and the local import CLI.\n")


if __name__ == "__main__":
    main()
