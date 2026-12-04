"""Manual CPU collection flow: verify returned journals -> score -> database -> pointer."""

import argparse
import json
from pathlib import Path

from prefect import flow, task
from prefect.settings import PREFECT_HOME, PREFECT_SERVER_ANALYTICS_ENABLED, temporary_settings

from src.config import PROJECT_ROOT
from src.evaluation.checkpoints import atomic_json
from src.evaluation.collection import CONFIG, collect
from src.evaluation.execution_bundle import read_json
from src.evaluation.result_pipeline import publish
from src.evaluation.result_store import validate
from src.orchestration.dataset_flow import TASK_OPTIONS


@task(name="verify-score-returned-cohort", **TASK_OPTIONS)
def score_cohort(config, results, archives, output, saved_bundle):
    bundle = read_json(saved_bundle) if saved_bundle else collect(config, results, archives)
    report, _ = validate(bundle)
    path = Path(output) / report["collection_id"] / "bundle.json"
    if path.exists() and read_json(path) != bundle:
        raise ValueError("Refusing to replace a validated scored collection")
    atomic_json(path, bundle)
    return str(path)


@task(name="publish-verified-scored-cohort", retries=2, retry_delay_seconds=[5, 15], **TASK_OPTIONS)
def publish_cohort(path, target, init_db):
    return publish(path, target=target, init_db=init_db)


@task(name="promote-complete-scored-cohort", **TASK_OPTIONS)
def promote(path, output):
    report, _ = validate(read_json(path))
    pointer = {
        "collection_id": report["collection_id"],
        "bundle_path": str(Path(path).resolve()),
        "complete": report["complete"],
    }
    atomic_json(Path(output) / "latest_attempt.json", pointer)
    if report["complete"]:
        atomic_json(Path(output) / "latest_complete.json", pointer)
    return {
        "collection_id": report["collection_id"],
        "complete": report["complete"],
        "captured_cases": report["captured_cases"],
        "expected_cases": report["expected_cases"],
    }


@flow(
    name="agent-scored-results-collection",
    persist_result=False,
    log_prints=False,
    timeout_seconds=900,
)
def evaluation_collection_flow(
    config=str(CONFIG),
    results=None,
    archives=(),
    output=str(PROJECT_ROOT / "data/processed/scored_results"),
    target="none",
    init_db=False,
    saved_bundle=None,
):
    if target not in {"none", "hosted", "local-compose"} or (init_db and target == "none"):
        raise ValueError("Choose a database target when initializing its schema")
    path = score_cohort(config, results, archives, output, saved_bundle)
    receipt = {"publication": "not_requested", "flow_status": "started"}
    try:
        if target != "none":
            receipt["database"] = publish_cohort(path, target, init_db)
            receipt["publication"] = "verified"
        result = promote(path, output)
        receipt["flow_status"] = "completed"
        return {**result, "publication": receipt["publication"]}
    except Exception:
        receipt["flow_status"] = "failed"
        raise
    finally:
        atomic_json(Path(path).parent / "orchestration.json", receipt)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=CONFIG)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--results", type=Path)
    source.add_argument("--archive", action="append", type=Path, default=[])
    source.add_argument("--saved-bundle", type=Path)
    parser.add_argument(
        "--output", type=Path, default=PROJECT_ROOT / "data/processed/scored_results"
    )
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
            result = evaluation_collection_flow(
                config=str(args.config),
                results=str(args.results) if args.results else None,
                archives=[str(p) for p in args.archive],
                output=str(args.output),
                target=args.target,
                init_db=args.init_db,
                saved_bundle=str(args.saved_bundle) if args.saved_bundle else None,
            )
        print(json.dumps(result, indent=2))
    except Exception:
        parser.exit(
            1, "Scored-results flow failed; inspect the local validation report/task states.\n"
        )


if __name__ == "__main__":
    main()
