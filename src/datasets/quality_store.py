"""Compact quality publication/read model; no scanner, GPU or raw-data dependencies."""

import re
from collections import Counter, defaultdict

from sqlalchemy import JSON, Column, MetaData, Table, Text, inspect, select, text

from src.config import PROJECT_ROOT
from src.datasets.profile_store import insert_for
from src.evaluation.execution_bundle import digest

metadata = MetaData()
runs = Table(
    "dataset_quality_runs",
    metadata,
    Column("run_id", Text, primary_key=True),
    Column("observed_at", Text, nullable=False),
    Column("report_sha256", Text, nullable=False),
    Column("display", JSON, nullable=False),
)


def validate(report):
    if report.get("schema") != "agent-dataset-quality-v1" or report.get("report_sha256") != digest(
        {k: v for k, v in report.items() if k != "report_sha256"}
    ):
        raise ValueError("Quality report checksum/schema mismatch")
    datasets = report["datasets"]
    ids = set()
    for row in datasets:
        if (
            row["entry_id"] in ids
            or row["entry_id"]
            != digest(
                {"kind": "dataset", "repository": row["repository"], "revision": row["revision"]}
            )
            or not re.fullmatch("[0-9a-f]{40}", row["revision"])
        ):
            raise ValueError("Quality dataset identity mismatch")
        if (
            row["audit_status"] not in {"complete", "partial", "not_measured"}
            or not 0 <= row["audited_files"] <= row["manifest_files"]
        ):
            raise ValueError("Quality coverage mismatch")
        ids.add(row["entry_id"])
    if len(ids) != report["summary"]["dataset_versions"]:
        raise ValueError("Quality inventory mismatch")
    for kind in ("exact_overlaps", "near_overlaps"):
        seen = set()
        for pair in report[kind]:
            key = pair["left_entry_id"], pair["right_entry_id"]
            if not set(key) <= ids or key[0] >= key[1] or key in seen:
                raise ValueError("Quality relationship inventory mismatch")
            seen.add(key)
    for kind in ("split_overlaps", "near_split_overlaps"):
        if any(pair["entry_id"] not in ids for pair in report[kind]):
            raise ValueError("Unknown split-overlap dataset")


def compact(report):
    """One bounded row/version; keep the complete immutable report in pipeline artifacts."""
    validate(report)
    file_sets = defaultdict(list)
    for file in report["files"]:
        file_sets[file["entry_id"]].append(file)
    inventories = defaultdict(list)
    for key, files in file_sets.items():
        if files and all(
            f.get("sha256")
            and f.get("inventory_complete") is True
            and f["scope"] == "supported_file_manifest"
            for f in files
        ):
            inventories[digest(sorted(Counter(f["sha256"] for f in files).items()))].append(key)
    repositories = {r["entry_id"]: r["repository"] for r in report["datasets"]}
    inventories = [
        members for members in inventories.values() if len({repositories[k] for k in members}) > 1
    ]
    identical_manifests = defaultdict(set)
    for members in inventories:
        for member in members:
            identical_manifests[member].update(set(members) - {member})
    mirrors = defaultdict(set)
    for group in report["byte_mirrors"]:
        members = {m["entry_id"] for m in group["members"]}
        for member in members:
            mirrors[member].update(members - {member})
    exact, near, split, near_split = (
        defaultdict(list),
        defaultdict(list),
        defaultdict(list),
        defaultdict(list),
    )
    for kind, target in (("exact_overlaps", exact), ("near_overlaps", near)):
        for pair in report[kind]:
            if pair["same_repository_history"]:
                continue
            a, b = pair["left_entry_id"], pair["right_entry_id"]
            metrics = {
                k: v for k, v in pair.items() if k not in {"left_entry_id", "right_entry_id"}
            }
            target[a].append({"entry_id": b, **metrics})
            target[b].append({"entry_id": a, **metrics})
    for kind, target in (("split_overlaps", split), ("near_split_overlaps", near_split)):
        for pair in report[kind]:
            target[pair["entry_id"]].append({k: v for k, v in pair.items() if k != "entry_id"})
    datasets = []
    for row in report["datasets"]:
        key = row["entry_id"]
        datasets.append(
            {
                **row,
                "byte_mirror_counterpart_versions": len(mirrors[key]),
                "byte_identical_manifest_counterpart_versions": len(identical_manifests[key]),
                "exact_counterpart_versions": len(exact[key]),
                "near_counterpart_versions": len(near[key]),
                "exact_matches": sorted(exact[key], key=lambda p: -p["shared_unique_requests"])[:8],
                "near_matches": sorted(near[key], key=lambda p: -p["verified_near_request_pairs"])[
                    :8
                ],
                "split_overlaps": split[key],
                "near_split_overlaps": near_split[key],
            }
        )
    return {
        "state": "ready",
        "run_id": report["run_id"],
        "observed_at": report["observed_at"],
        "report_sha256": report["report_sha256"],
        "input_sha256": report["input_sha256"],
        "method_signature": report.get("signature"),
        "summary": {**report["summary"], "matching_supported_manifest_groups": len(inventories)},
        "limitations": report["limitations"],
        "records": datasets,
    }


def initialize(engine, *, supabase=False):
    with engine.begin() as connection:
        for path in [PROJECT_ROOT / "migrations/011_dataset_quality.sql"] + (
            [PROJECT_ROOT / "migrations/012_supabase_quality_rls.sql"] if supabase else []
        ):
            for statement in path.read_text().split(";"):
                if statement.strip():
                    connection.exec_driver_sql(statement)
        if supabase:
            protected = connection.scalar(
                text(
                    "SELECT relrowsecurity FROM pg_class JOIN pg_namespace ON pg_namespace.oid=pg_class.relnamespace WHERE nspname='public' AND relname='dataset_quality_runs'"
                )
            )
            policies = connection.scalar(
                text(
                    "SELECT count(*) FROM pg_policies WHERE schemaname='public' AND tablename='dataset_quality_runs'"
                )
            )
            if not protected or policies:
                raise ValueError("Quality table requires RLS without browser policies")


def retain_prior_coverage(display, previous):
    """Keep one dated historical scope per exact version, never merge checks or scores."""
    candidates = defaultdict(list)
    for saved in previous:
        for row in saved.get("records", []):
            if row.get("prior_audit"):
                candidates[row["entry_id"]].append(row["prior_audit"])
            if row.get("audited_files", 0):
                candidates[row["entry_id"]].append(
                    {
                        **{
                            key: row.get(key)
                            for key in (
                                "audit_status",
                                "audited_files",
                                "manifest_files",
                                "complete_supported_manifest_audit",
                            )
                        },
                        "run_id": saved["run_id"],
                        "observed_at": saved["observed_at"],
                        "method_signature": saved.get("method_signature"),
                    }
                )
    for row in display["records"]:
        choices = candidates.get(row["entry_id"], [])
        if choices:
            row["prior_audit"] = max(
                choices,
                key=lambda value: (
                    value.get("audit_status") == "complete",
                    value.get("audited_files", 0) / max(value.get("manifest_files") or 0, 1),
                    value.get("observed_at") or "",
                ),
            )
    if candidates:
        display["summary"]["prior_scope_statuses"] = dict(
            Counter(
                row.get("prior_audit", {}).get("audit_status", "not_measured")
                for row in display["records"]
            )
        )
    return display


def persist(engine, report):
    display = compact(report)
    with engine.begin() as connection:
        old = connection.execute(
            select(runs.c.report_sha256, runs.c.display).where(runs.c.run_id == report["run_id"])
        ).first()
        if old:
            if old[0] != report["report_sha256"]:
                raise ValueError("Refusing to replace a quality publication")
            # The immutable report hash already proves idempotence. Historical
            # context belongs to its original publication, not to a later replay.
            return {
                "publication": "verified",
                "run_id": report["run_id"],
                "stored_dataset_versions": len(old[1]["records"]),
            }
        # Bounded history is read only during publication, never per page view.
        # Project records rather than transferring full reports/overlap inventories.
        previous = connection.execute(
            select(
                runs.c.run_id,
                runs.c.observed_at,
                runs.c.display["method_signature"].label("method_signature"),
                runs.c.display["records"].label("records"),
            )
            .where(runs.c.run_id < report["run_id"])
            .order_by(runs.c.run_id.desc())
            .limit(2)
        ).mappings()
        retain_prior_coverage(display, previous)
        connection.execute(
            insert_for(engine, runs)
            .values(
                run_id=report["run_id"],
                observed_at=report["observed_at"],
                report_sha256=report["report_sha256"],
                display=display,
            )
            .on_conflict_do_nothing()
        )
    return {
        "publication": "verified",
        "run_id": report["run_id"],
        "stored_dataset_versions": len(display["records"]),
    }


def read_snapshot(connection):
    if runs.name not in set(inspect(connection).get_table_names()):
        return {"state": "empty", "records": []}
    value = connection.scalar(select(runs.c.display).order_by(runs.c.run_id.desc()).limit(1))
    return value or {"state": "empty", "records": []}
