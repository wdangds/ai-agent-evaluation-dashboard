"""Catalog refresh/replay CLI; database credentials never enter report or task parameters."""

import argparse
import json
from pathlib import Path

from src.catalog.discovery import CONFIG, collect
from src.catalog.store import initialize, persist, validate
from src.config import PROJECT_ROOT
from src.datasets.hosted_database import provider_for
from src.evaluation.checkpoints import atomic_json
from src.evaluation.result_pipeline import database

OUTPUT = PROJECT_ROOT / "data/processed/discovery_catalog"


def extract(config_path=CONFIG, output=OUTPUT):
    report = collect(Path(config_path))
    path = Path(output) / report["run_id"] / "report.json"
    atomic_json(path, report)
    return str(path)


def publish(path, target, init_db=False):
    report = json.loads(Path(path).read_text())
    validate(report)
    engine = None
    try:
        engine = database(target)
        supabase = target == "hosted" and provider_for(engine.url) == "supabase"
        if init_db:
            initialize(engine, supabase=supabase)
            if engine.dialect.name == "postgresql":
                from src.warehouse import CatalogWarehouse

                CatalogWarehouse(engine).migrate()
        return persist(engine, report, supabase=supabase)
    except Exception:
        raise RuntimeError(
            "Catalog publication failed; inspect schema/report/network locally. Credentials omitted."
        ) from None
    finally:
        if engine is not None:
            engine.dispose()


def promote(path, output=OUTPUT):
    report = json.loads(Path(path).read_text())
    validate(report)
    if report["status"] != "complete":
        raise RuntimeError("Catalog refresh was partial; previous complete catalog is preserved")
    atomic_json(
        Path(output) / "latest_complete.json",
        {"run_id": report["run_id"], "report_path": str(Path(path).resolve())},
    )
    return {
        "run_id": report["run_id"],
        "status": report["status"],
        "entries": len(report["records"]),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=("none", "hosted", "local-compose"), default="none")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--init-db", action="store_true")
    args = parser.parse_args()
    if args.init_db and args.target == "none":
        parser.error("--init-db requires a database target")
    try:
        path = args.report or extract()
        publication = (
            publish(path, args.target, args.init_db)
            if args.target != "none"
            else {"publication": "not_requested"}
        )
        print(json.dumps({**promote(path), **publication}, indent=2))
    except Exception:
        parser.exit(
            1,
            "Catalog refresh/publication failed; inspect the saved report. Credentials omitted.\n",
        )


if __name__ == "__main__":
    main()
