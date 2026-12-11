"""Verify local sealed bundles, then compact hosted cases without downloading case JSON.

Each collection moves atomically. Newest heap ranges move first so ordinary VACUUM
can return empty tail pages between batches, without a second full-size table copy.
Resume the same command after interruption; collection reports are never deleted.
"""

import argparse
import hashlib
import json
import tarfile
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text

from src.config import PROJECT_ROOT
from src.db import Database
from src.evaluation import case_storage as storage
from src.evaluation.execution_bundle import read_json, sha256
from src.evaluation.result_store import validate

LOCK = storage.LOCK


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, indent=2) + "\n")
    temp.replace(path)


def vacuum(engine):
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.exec_driver_sql("SET statement_timeout=120000")
        try:
            c.exec_driver_sql("VACUUM (TRUNCATE ON, INDEX_CLEANUP ON) evaluation_case_results")
        finally:
            c.exec_driver_sql("SET statement_timeout=30000")


def inventory(engine, bundles):
    with engine.connect() as c:
        size = c.scalar(text("SELECT pg_database_size(current_database())"))
        if storage.active(c):
            return [], {"status": "already_compacted", "database_bytes": size}
        reports = dict(
            c.execute(text("SELECT collection_id,report FROM evaluation_collections")).all()
        )
        positions = dict(
            (r[0], (r[1], r[2]))
            for r in c.execute(
                text("""
            SELECT collection_id,count(*),max(split_part(trim(both '()' from ctid::text),',',1)::bigint)
            FROM evaluation_case_results GROUP BY collection_id
        """)
            )
        )
    plan = []
    for cid, report in reports.items():
        path = bundles / cid / "bundle.json"
        if not path.is_file():
            raise ValueError("A stored collection has no local sealed backup: " + cid)
        bundle = read_json(path)
        validated, rows = validate(bundle)
        if validated != report:
            raise ValueError("Local collection differs from its stored immutable report")
        observed = sum(row["state"] != "unseen" for row in rows)
        legacy_rows, last_page = positions.get(cid, (0, -1))
        if legacy_rows not in (0, observed):
            raise ValueError("Unexpected legacy case count; no data will be removed")
        plan.append(
            {
                "collection_id": cid,
                "bundle": str(path),
                "bundle_sha256": sha256(path),
                "observed_rows": observed,
                "legacy_rows": legacy_rows,
                "last_page": last_page,
            }
        )
    plan.sort(key=lambda row: row["last_page"], reverse=True)
    return plan, {
        "status": "planned",
        "database_bytes": size,
        "collections": len(plan),
        "case_memberships": sum(r["observed_rows"] for r in plan),
    }


def compact(engine, bundles, output, *, apply=False, max_bytes=490_000_000):
    if engine.dialect.name != "postgresql":
        raise ValueError("Storage compaction requires PostgreSQL")
    output = Path(output)
    # Session lock survives the per-collection commits and vacuum operations.
    with engine.connect() as guard:
        if not guard.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": LOCK}):
            raise ValueError("Another case-storage compaction is already running")
        guard.commit()
        try:
            plan, receipt = inventory(engine, Path(bundles))
            if receipt["status"] == "already_compacted":
                return receipt
            save(output / "plan.json", {**receipt, "collections": plan})
            if not apply:
                return receipt
            backup = output / "sealed-collections.tar.gz"
            if not backup.exists():
                temporary = backup.with_suffix(".tmp")
                with tarfile.open(temporary, "w:gz") as archive:
                    for row in plan:
                        archive.add(row["bundle"], arcname=row["collection_id"] + "/bundle.json")
                temporary.replace(backup)
            with tarfile.open(backup, "r:gz") as archive:
                for row in plan:
                    with archive.extractfile(row["collection_id"] + "/bundle.json") as stream:
                        if (
                            hashlib.file_digest(stream, "sha256").hexdigest()
                            != row["bundle_sha256"]
                        ):
                            raise ValueError("Sealed backup does not match the migration plan")
            # Keep the independently hashed originals until reconciliation is complete.
            save(
                output / "backup.json",
                {"archive": str(backup), "sha256": sha256(backup), "collections": len(plan)},
            )
            with engine.begin() as c:
                storage.stage(c)
            finished = []
            for index, entry in enumerate(plan, 1):
                bundle = read_json(entry["bundle"])
                if sha256(Path(entry["bundle"])) != entry["bundle_sha256"]:
                    raise ValueError("Local sealed bundle changed during compaction")
                rows = [r for r in bundle["cases"] if r["state"] != "unseen"]
                cid = entry["collection_id"]
                with engine.begin() as c:
                    c.exec_driver_sql(
                        "LOCK TABLE evaluation_case_results IN SHARE ROW EXCLUSIVE MODE"
                    )
                    ids = storage.model_ids(c, cid)
                    legacy = c.scalar(
                        text(
                            "SELECT count(*) FROM evaluation_case_results WHERE collection_id=:id"
                        ),
                        {"id": cid},
                    )
                    if legacy:
                        if legacy != len(rows):
                            raise ValueError("Legacy cases changed after preflight")
                        for offset in range(0, len(rows), storage.PAGE_SIZE):
                            page = rows[offset : offset + storage.PAGE_SIZE]
                            matched = c.scalar(
                                text("""
                                SELECT count(*) FROM jsonb_array_elements(CAST(:page AS jsonb)) incoming
                                JOIN evaluation_case_results old ON old.collection_id=:id
                                    AND old.model_key=incoming->>'model_key' AND old.item_id=incoming->>'item_id'
                                WHERE old.assessment::jsonb=incoming
                                    AND old.category=incoming->>'category' AND old.state=incoming->>'state'
                            """),
                                {"page": json.dumps(page), "id": cid},
                            )
                            if matched != len(page):
                                raise ValueError(
                                    "Legacy assessments differ from the verified local backup"
                                )
                            storage.write_page(c, storage.page_payload(page, ids))
                    else:
                        # Reconcile an already committed collection before allowing a resume.
                        for offset in range(0, len(rows), storage.PAGE_SIZE):
                            storage.write_page(
                                c,
                                storage.page_payload(
                                    rows[offset : offset + storage.PAGE_SIZE], ids
                                ),
                            )
                    if storage.count_cases(c, cid) != len(rows):
                        raise ValueError("Compacted membership count differs from sealed evidence")
                    c.execute(
                        text("DELETE FROM evaluation_case_results WHERE collection_id=:id"),
                        {"id": cid},
                    )
                vacuum(engine)
                with engine.connect() as c:
                    size = c.scalar(text("SELECT pg_database_size(current_database())"))
                finished.append(
                    {"collection_id": cid, "verified_cases": len(rows), "database_bytes": size}
                )
                save(output / "progress.json", {"verified_collections": finished})
                print(json.dumps({"compacted": index, "of": len(plan), **finished[-1]}), flush=True)
                if size > max_bytes:
                    raise ValueError(
                        "Storage headroom reached; replacements are safe, resume after capacity review"
                    )
            with engine.begin() as c:
                c.exec_driver_sql("LOCK TABLE evaluation_case_results IN ACCESS EXCLUSIVE MODE")
                if storage.count_cases(c) != receipt["case_memberships"]:
                    raise ValueError("Final case membership count changed")
                storage.finish(c)
            with engine.connect() as c:
                receipt.update(
                    status="compacted",
                    database_bytes_after=c.scalar(
                        text("SELECT pg_database_size(current_database())")
                    ),
                    unique_assessments=c.scalar(
                        text("SELECT count(*) FROM evaluation_case_observations")
                    ),
                )
            save(output / "result.json", receipt)
            return receipt
        finally:
            guard.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": LOCK})
            guard.commit()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=("hosted", "local-compose"), default="hosted")
    parser.add_argument(
        "--bundles", type=Path, default=PROJECT_ROOT / "data/processed/scored_results"
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT
        / "data/processed/storage_compaction"
        / datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ"),
    )
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--max-database-bytes", type=int, default=490_000_000)
    args = parser.parse_args()
    engine = None
    try:
        engine = Database(args.target, read_only=not args.apply).engine()
        result = compact(
            engine, args.bundles, args.output, apply=args.apply, max_bytes=args.max_database_bytes
        )
        print(json.dumps(result, indent=2))
    except Exception as exc:
        parser.exit(
            1,
            f"Storage compaction stopped ({type(exc).__name__}); completed replacements remain resumable. Private connection details omitted.\n",
        )
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    main()
