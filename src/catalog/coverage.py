"""Read-only coverage from validated imported results, keyed by exact artifact revision."""

import json
from collections import defaultdict

from sqlalchemy import inspect, select

from src.catalog.discovery import CONFIG, curated_entries, entry, revision
from src.catalog.store import entries, runs
from src.evaluation.execution_bundle import digest
from src.evaluation.result_store import collections, models


def source_identity(source, config):
    """Never equate BFCL's HF mirror with the reviewed GitHub dataset release."""
    if not source or not revision(source.get("revision")) or not source.get("units"):
        return None
    for rule in config["evaluation_sources"]:
        prefix = rule["url_prefix"].format(revision=source["revision"])
        if all(unit.get("url", "").startswith(prefix) for unit in source["units"]):
            return rule["dataset_id"], source["revision"]
    # Configurable suites carry their own pinned HF repository identity. A new
    # reviewed source can therefore appear without adding a Python URL/name rule.
    repository = source.get("repository")
    if repository and len(repository.split("/")) == 2:
        prefix = f"https://huggingface.co/datasets/{repository}/resolve/{source['revision']}/"
        if all(unit.get("url", "").startswith(prefix) for unit in source["units"]):
            return repository, source["revision"]
    return None


def scored_coverage(connection, config):
    names = set(inspect(connection).get_table_names())
    required = {
        "evaluation_collections",
        "evaluation_model_results",
        "evaluation_samples",
    }
    case_tables = {"evaluation_case_memberships", "evaluation_case_observations"}
    if not required <= names or not ("evaluation_case_results" in names or case_tables <= names):
        return None
    # Project analytical fields in SQL. Full reports include chunk provenance and
    # all model summaries; fetching them once per joined model wastes database egress.
    report_column = collections.c.report
    fields = {
        key: report_column[key].label(key)
        for key in (
            "freeze_id",
            "collection_id",
            "scorer_id",
            "scoring_code_sha256",
            "common_runtime",
        )
    }
    sample_fields = {
        key: report_column["sample"][key].label("sample_" + key)
        for key in ("source", "categories", "generation", "scorer_bindings")
    }
    rows = (
        connection.execute(
            select(
                models.c.model_id,
                models.c.revision,
                models.c.summary,
                *fields.values(),
                *sample_fields.values(),
            ).join(collections, collections.c.collection_id == models.c.collection_id)
        )
        .mappings()
        .all()
    )
    edges = {}
    for saved in rows:
        model_id, sha, summary = saved["model_id"], saved["revision"], saved["summary"]
        report = {key: saved[key] for key in fields}
        report["sample"] = {key: saved["sample_" + key] for key in sample_fields}
        source = (report.get("sample") or {}).get("source")
        dataset = source_identity(source, config)
        dataset = dataset or (
            f"unmapped-source:{report['freeze_id']}",
            source.get("revision", report["freeze_id"]) if source else report["freeze_id"],
        )
        captured = sum(
            summary.get("states", {}).get(k, 0) for k in ("completed", "truncated", "timeout")
        )
        complete = (
            summary.get("status") == "complete"
            and summary.get("coverage") == 1
            and summary.get("accuracy") is not None
        )
        if not complete and not captured:
            continue
        edge = {
            "model_id": model_id,
            "model_revision": sha,
            "dataset_id": dataset[0],
            "dataset_revision": dataset[1],
            "complete": complete,
            "captured_cases": captured,
            "accuracy": summary.get("accuracy") if complete else None,
            "freeze_id": report["freeze_id"],
            "collection_id": report["collection_id"],
            "scorer_id": report.get("scorer_id"),
            "categories": report["sample"].get("categories", []),
            "category_metrics": summary.get("categories", {}),
            "protocol_id": digest(
                {
                    "scorer_id": report.get("scorer_id"),
                    "scoring_code_sha256": report.get("scoring_code_sha256"),
                    "generation": report["sample"].get("generation"),
                    "scorer_bindings": report["sample"].get("scorer_bindings"),
                    "common_runtime": report.get("common_runtime"),
                }
            ),
            "protocol_verified": bool(
                report.get("scorer_id")
                and report.get("scoring_code_sha256")
                and report["sample"].get("generation")
                and report["sample"].get("scorer_bindings")
                and report.get("common_runtime")
            ),
        }
        key = (
            model_id,
            sha,
            *dataset,
            report["freeze_id"],
            report.get("scorer_id"),
            edge["protocol_id"],
        )
        variants = edges.get(key, [])
        priority = (edge["complete"], captured)
        old_priority = (
            (variants[0]["complete"], variants[0]["captured_cases"]) if variants else None
        )
        if old_priority is None or priority > old_priority:
            edges[key] = [edge]
        elif priority == old_priority:
            # Preserve disagreements for the analytical layer to withhold; never
            # hide a conflicting repeated run by arbitrary database row order.
            signature = digest({"accuracy": edge["accuracy"], "groups": edge["category_metrics"]})
            if all(
                digest({"accuracy": old["accuracy"], "groups": old["category_metrics"]})
                != signature
                for old in variants
            ):
                variants.append(edge)
    return [edge for variants in edges.values() for edge in variants]


def profile_versions(connection):
    from src.datasets.profile_store import profiles

    if profiles.name not in set(inspect(connection).get_table_names()):
        return None
    # Only explicit configured source identities map to profiling evidence.
    sources = {
        r["profile_source_key"]: r["repository"]
        for r in curated_entries()
        if r.get("profile_source_key")
    }
    found = set()
    for profile in connection.execute(select(profiles.c.profile)).scalars():
        spec = profile["spec"]
        repository = spec.get("repository") or sources.get(spec.get("source_key"))
        if repository:
            found.add((repository, spec.get("revision")))
    return found


def annotate(records, evidence, profiled):
    rows = {r["entry_id"]: dict(r) for r in records}
    by_model, by_dataset = defaultdict(list), defaultdict(list)
    for edge in evidence or []:
        by_model[(edge["model_id"], edge["model_revision"])].append(edge)
        by_dataset[(edge["dataset_id"], edge["dataset_revision"])].append(edge)
        for kind, repository, sha in (
            ("model", edge["model_id"], edge["model_revision"]),
            ("dataset", edge["dataset_id"], edge["dataset_revision"]),
        ):
            if not revision(sha):
                continue
            row = entry(
                kind,
                repository,
                sha,
                origin="imported_scored_result",
                review_status="scored_result_imported",
                scope="Project-specific scored subset; see coverage details.",
            )
            rows.setdefault(row["entry_id"], row)
    for row in rows.values():
        lookup = by_model if row["kind"] == "model" else by_dataset
        matches = lookup.get((row["repository"], row["revision"]), [])
        completed = [m for m in matches if m["complete"]]
        row["evaluation_status"] = (
            "unknown"
            if evidence is None
            else "evaluated"
            if completed
            else "partially_evaluated"
            if matches
            else "not_evaluated"
        )
        counterpart = (
            ("dataset_id", "dataset_revision")
            if row["kind"] == "model"
            else ("model_id", "model_revision")
        )
        row["completed_counterparts"] = (
            None
            if evidence is None
            else len({(m[counterpart[0]], m[counterpart[1]]) for m in completed})
        )
        row["evaluated_other_revision"] = any(
            key[0] == row["repository"]
            and key[1] != row["revision"]
            and any(e["complete"] for e in values)
            for key, values in lookup.items()
        )
        row["profile_status"] = (
            "not_applicable"
            if row["kind"] == "model"
            else "unknown"
            if profiled is None
            else "profiled"
            if (row["repository"], row["revision"]) in profiled
            else "not_profiled"
        )
        row["coverage"] = matches
    return sorted(rows.values(), key=lambda r: (r["kind"], r["repository"], r["revision"]))


def read_snapshot(engine):
    config = json.loads(CONFIG.read_text())
    with engine.connect() as connection:
        latest = connection.execute(
            select(runs.c.report)
            .where(runs.c.status == "complete")
            .order_by(runs.c.run_id.desc())
            .limit(1)
        ).scalar_one_or_none()
        history = [
            dict(r)
            for r in connection.execute(
                select(runs.c.run_id, runs.c.observed_at, runs.c.status)
                .order_by(runs.c.run_id.desc())
                .limit(8)
            ).mappings()
        ]
        if latest is None:
            return {"state": "empty", "history": history}
        stored = (
            connection.execute(select(entries.c.record).where(entries.c.run_id == latest["run_id"]))
            .scalars()
            .all()
        )
        if {r["entry_id"]: r for r in stored} != {r["entry_id"]: r for r in latest["records"]}:
            raise ValueError("Incomplete stored catalog snapshot")
        evidence = scored_coverage(connection, config)
        profiled = profile_versions(connection)
        from src.datasets.preview_store import read_display as read_previews

        try:
            with connection.begin_nested():
                preview_report = read_previews(connection)
            previews = {
                k: preview_report[k]
                for k in (
                    "state",
                    "run_id",
                    "observed_at",
                    "counts",
                    "latest_attempt_counts",
                    "records",
                )
                if k in preview_report
            }
        except Exception:
            previews = {"state": "unavailable", "records": []}
        historical = connection.execute(
            select(entries.c.record, runs.c.observed_at)
            .join(runs, runs.c.run_id == entries.c.run_id)
            .where(runs.c.status == "complete")
            .order_by(runs.c.run_id)
        ).all()
    retained = {}
    first_seen = {}
    for row, observed in historical:
        first_seen.setdefault(row["entry_id"], observed)
        retained[row["entry_id"]] = {
            **row,
            "first_seen_at": first_seen[row["entry_id"]],
            "last_seen_at": observed,
            "new_this_refresh": first_seen[row["entry_id"]] == latest["observed_at"],
        }
    records = annotate(list(retained.values()), evidence, profiled)
    # Report data is bounded public metadata only. Exception messages and local paths are omitted.
    return {
        "state": "ready",
        "run_id": latest["run_id"],
        "observed_at": latest["observed_at"],
        "records": records,
        "history": history,
        "scope": latest["scope"],
        "evaluation_evidence_state": "unavailable" if evidence is None else "ready",
        "profile_evidence_state": "unavailable" if profiled is None else "ready",
        "coverage": evidence or [],
        "dataset_previews": previews,
    }
