"""Bundled CPU-only model evidence import; does not submit or wait for GPU jobs."""

import argparse
import json
from pathlib import Path

from src.config import PROJECT_ROOT
from src.datasets.hosted_database import hosted_engine, provider_for
from src.evaluation.model_bundle import DEFAULT_PLAN, DEFAULT_REPORTS, build_bundle
from src.evaluation.model_store import initialize, persist


def publish_bundle(report, target, init_db=False):
    engine = None
    try:
        if target == "hosted":
            engine = hosted_engine()
        elif target == "local-compose":
            from src.orchestration.dataset_flow import local_engine

            engine = local_engine()
        else:
            raise ValueError("Choose hosted or local-compose for publication")
        supabase = target == "hosted" and provider_for(engine.url) == "supabase"
        if init_db:
            initialize(engine, supabase=supabase)
        return persist(engine, report, supabase=supabase)
    except Exception:
        raise RuntimeError(
            "Model evidence publication failed; check the private database connection, "
            "schema initialization and bundle integrity."
        ) from None
    finally:
        if engine is not None:
            engine.dispose()


def run_pipeline(plan=DEFAULT_PLAN, reports_dir=DEFAULT_REPORTS, target="none", init_db=False):
    if target not in ("none", "hosted", "local-compose") or (init_db and target == "none"):
        raise ValueError("Choose a database target when initializing its schema")
    report = build_bundle(plan, reports_dir)
    output = PROJECT_ROOT / "data/processed/model_pilot"
    output.mkdir(parents=True, exist_ok=True)
    path = output / f"{report['bundle_id']}.json"
    path.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    result = {"bundle_id": report["bundle_id"], "publication": "not_requested"}
    if target != "none":
        result = publish_bundle(report, target, init_db)
    result.update(
        selected_models=sum(r["deployment_status"] == "selected" for r in report["models"]),
        deferred_models=sum(r["deployment_status"] == "deferred" for r in report["models"]),
        scored_benchmark=False,
    )
    (output / "last_import.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=DEFAULT_PLAN)
    parser.add_argument("--reports-dir", type=Path, default=DEFAULT_REPORTS)
    parser.add_argument("--target", choices=("none", "hosted", "local-compose"), default="none")
    parser.add_argument("--init-db", action="store_true")
    args = parser.parse_args()
    try:
        print(
            json.dumps(
                run_pipeline(args.plan, args.reports_dir, args.target, args.init_db), indent=2
            )
        )
    except Exception:
        parser.exit(
            1,
            "Model evidence import failed. Check report hashes, cohort pins and database configuration.\n",
        )


if __name__ == "__main__":
    main()
