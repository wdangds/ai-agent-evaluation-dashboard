"""Publish a validated scored collection or initialize its empty database schema."""

import argparse
import json
from pathlib import Path

from src.datasets.hosted_database import hosted_engine, provider_for
from src.evaluation.execution_bundle import read_json
from src.evaluation.result_store import initialize, persist, totals, validate


def database(target):
    if target == "hosted":
        return hosted_engine()
    if target == "local-compose":
        from src.orchestration.dataset_flow import local_engine

        return local_engine()
    raise ValueError("Choose hosted or local-compose")


def publish(path=None, *, target, schema_only=False, init_db=False):
    # Validate before resolving private credentials or beginning any database writes.
    bundle = None if schema_only else read_json(path)
    if bundle is not None:
        validate(bundle)
    engine = None
    try:
        engine = database(target)
        supabase = target == "hosted" and provider_for(engine.url) == "supabase"
        if init_db or schema_only:
            initialize(engine, supabase=supabase)
        if schema_only:
            return {"schema": "initialized", "stored_totals": totals(engine), "scores_inserted": 0}
        return persist(engine, bundle, supabase=supabase)
    except Exception:
        raise RuntimeError(
            "Scored-result database operation failed; check the private connection, "
            "schema and validated collection locally."
        ) from None
    finally:
        if engine is not None:
            engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True, choices=("hosted", "local-compose"))
    parser.add_argument("--schema-only", action="store_true")
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--init-db", action="store_true")
    args = parser.parse_args()
    if args.schema_only == (args.bundle is not None):
        parser.error("Choose --schema-only or --bundle")
    try:
        print(
            json.dumps(
                publish(
                    args.bundle,
                    target=args.target,
                    schema_only=args.schema_only,
                    init_db=args.init_db,
                ),
                indent=2,
            )
        )
    except Exception:
        parser.exit(1, "Scored-result database operation failed; credentials have been omitted.\n")


if __name__ == "__main__":
    main()
