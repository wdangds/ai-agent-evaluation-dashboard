"""Additive, immutable scored-result storage. No raw prompts, gold or output text."""

import json
import math
from collections import Counter
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    MetaData,
    Table,
    Text,
    func,
    select,
    text,
)

from src.config import PROJECT_ROOT
from src.datasets.profile_store import insert_for
from src.evaluation import case_storage
from src.evaluation.checkpoints import OUTCOMES, STATES
from src.evaluation.execution_bundle import digest, sha256
from src.evaluation.score_results import wilson

metadata = MetaData()
migrations = Table(
    "evaluation_result_migrations",
    metadata,
    Column("version", Text, primary_key=True),
    Column("sha256", Text, nullable=False),
)
samples = Table(
    "evaluation_samples",
    metadata,
    Column("freeze_id", Text, primary_key=True),
    Column("definition", JSON, nullable=False),
)
collections = Table(
    "evaluation_collections",
    metadata,
    Column("collection_id", Text, primary_key=True),
    Column("freeze_id", Text, ForeignKey("evaluation_samples.freeze_id"), nullable=False),
    Column("cohort_id", Text, nullable=False),
    Column("imported_at", Text, nullable=False),
    Column("complete", Boolean, nullable=False),
    Column("captured_cases", Integer, nullable=False),
    Column("report", JSON, nullable=False),
)
models = Table(
    "evaluation_model_results",
    metadata,
    Column(
        "collection_id", Text, ForeignKey("evaluation_collections.collection_id"), primary_key=True
    ),
    Column("model_key", Text, primary_key=True),
    Column("model_id", Text, nullable=False),
    Column("revision", Text, nullable=False),
    Column("execution_id", Text, nullable=False),
    Column("summary", JSON, nullable=False),
)
cases = Table(
    "evaluation_case_results",
    metadata,
    Column("collection_id", Text, primary_key=True),
    Column("model_key", Text, primary_key=True),
    Column("item_id", Text, primary_key=True),
    Column("category", Text, nullable=False),
    Column("state", Text, nullable=False),
    Column("assessment", JSON, nullable=False),
    ForeignKeyConstraint(
        ["collection_id", "model_key"],
        ["evaluation_model_results.collection_id", "evaluation_model_results.model_key"],
    ),
)
SCHEMA = PROJECT_ROOT / "migrations/005_scored_results.sql"
RLS = PROJECT_ROOT / "migrations/006_supabase_scored_results_rls.sql"
TABLES = (migrations, samples, collections, models, cases)


def registered_scorers():
    import json

    extension = json.loads((PROJECT_ROOT / "config/evaluation_diversity.json").read_text())
    return {
        "bfcl-python-ast-strict-json-abstention-v1",
        "training-reference-call-multiset-v1",
        "when2call-mcq-generated-json-v1",
        *extension["metrics"],
    }


def initialize(engine, *, supabase=False):
    with engine.begin() as connection:
        for statement in SCHEMA.read_text().split(";"):
            if statement.strip():
                if (
                    "CREATE TABLE IF NOT EXISTS evaluation_case_results" in statement
                    and case_storage.active(connection)
                ):
                    continue
                connection.exec_driver_sql(statement)
        for version, path in [("005", SCHEMA)] + ([("006", RLS)] if supabase else []):
            previous = connection.scalar(
                select(migrations.c.sha256).where(migrations.c.version == version)
            )
            if previous is not None and previous != sha256(path):
                raise ValueError("Applied scored-result migration checksum changed")
            if version == "006" and previous is None:
                for statement in path.read_text().split(";"):
                    if statement.strip():
                        connection.exec_driver_sql(statement)
            connection.execute(
                insert_for(engine, migrations)
                .values(version=version, sha256=sha256(path))
                .on_conflict_do_nothing()
            )
        if engine.dialect.name == "postgresql":
            case_storage.ensure_ready(connection)
            case_storage.initialize_empty(connection)
        verify_schema(connection, supabase=supabase)
    case_storage.initialize_lookup(engine)


def verify_schema(connection, *, supabase=False):
    for version, path in [("005", SCHEMA)] + ([("006", RLS)] if supabase else []):
        if connection.scalar(
            select(migrations.c.sha256).where(migrations.c.version == version)
        ) != sha256(path):
            raise ValueError("Initialize the expected scored-result schema first")
    if connection.dialect.name == "postgresql":
        case_storage.ensure_ready(connection)
    if supabase:
        names = [table.name for table in TABLES]
        if case_storage.active(connection):
            names.remove(cases.name)
            names.extend(case_storage.TABLES)
        protected = (
            connection.execute(
                text(
                    "SELECT relname FROM pg_class JOIN pg_namespace ON pg_namespace.oid = relnamespace "
                    "WHERE nspname = 'public' AND relrowsecurity AND relname = ANY(:names)"
                ),
                {"names": names},
            )
            .scalars()
            .all()
        )
        policies = connection.scalar(
            text(
                "SELECT count(*) FROM pg_policies WHERE schemaname = 'public' AND tablename = ANY(:names)"
            ),
            {"names": names},
        )
        if set(protected) != set(names) or policies:
            raise ValueError("Scored-result tables need RLS without browser policies")


def validate(bundle):
    report, rows = bundle["report"], bundle["cases"]
    if (
        report["schema"] != "agent-scored-collection-v1"
        or digest({k: v for k, v in report.items() if k != "collection_id"})
        != report["collection_id"]
        or digest(rows) != report["cases_sha256"]
    ):
        raise ValueError("Scored collection identity mismatch")
    categories = report["sample"]["categories"]
    sample = report["sample"]
    if sample.get("design") in {
        "five-dataset-ten-checkpoint-v1",
        "full-eligible-ten-checkpoint-v2",
        "configured-evaluation-suite-v3",
        "configured-full-evaluation-v3",
    }:
        expected_counts = sample.get("category_counts", {})
        if (
            not categories
            or len(categories) != len(set(categories))
            or set(categories) != set(expected_counts)
            or any(type(n) is not int or n <= 0 for n in expected_counts.values())
            or (
                sample["design"] == "five-dataset-ten-checkpoint-v1"
                and sum(expected_counts.values()) != 500
            )
            or report["scorer_id"] not in registered_scorers()
        ):
            raise ValueError("Unexpected suite sample design")
    else:
        quota = sample["examples_per_category"]
        if categories != ["simple_python", "multiple", "parallel", "irrelevance"] or quota != 50:
            raise ValueError("Unexpected scored collection sample design")
        expected_counts = {c: quota for c in categories}
    keys = [model["model_key"] for model in report["models"]]
    declared = [
        (source["execution_id"], key)
        for source in report["sources"]
        for key in source["model_keys"]
    ]
    actual = [(model["execution_id"], model["model_key"]) for model in report["models"]]
    if not keys or len(keys) != len(set(keys)) or actual != declared:
        raise ValueError("Model inventory must match the declared execution cohort")
    if set(r["model_key"] for r in rows) != set(keys):
        raise ValueError("Case/model inventory mismatch")
    captured = 0
    first_ids = None
    allowed = {
        "model_key",
        "item_id",
        "category",
        "state",
        "passed",
        "parseable",
        "error_type",
        "attempt_count",
        "record_sha256",
        "output_sha256",
        "input_tokens",
        "output_tokens",
        "generation_seconds",
        "first_generation_in_process",
        "peak_cuda_allocated_bytes",
        "peak_cuda_reserved_bytes",
    }
    for row in rows:
        if set(row) != allowed or row["state"] not in STATES | {"unseen"}:
            raise ValueError("Invalid scored case fields/state; raw content is forbidden")
        if (
            not isinstance(row["attempt_count"], int)
            or isinstance(row["attempt_count"], bool)
            or not 0 <= row["attempt_count"] <= 3
        ):
            raise ValueError("Invalid inference attempt count")
        if row["state"] in OUTCOMES:
            captured += 1
            if (
                type(row["passed"]) is not bool
                or type(row["parseable"]) is not bool
                or row["attempt_count"] < 1
                or not row["record_sha256"]
                or not row["output_sha256"]
                or (row["state"] != "completed" and row["passed"])
            ):
                raise ValueError("Invalid captured assessment")
            for key in ("input_tokens", "output_tokens", "generation_seconds"):
                value = row[key]
                if (
                    isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not math.isfinite(value)
                    or value < 0
                ):
                    raise ValueError("Invalid scored case measurement")
            if (
                type(row["input_tokens"]) is not int
                or not 0 < row["input_tokens"] <= 7680
                or type(row["output_tokens"]) is not int
                or not 0 <= row["output_tokens"] <= 512
                or (row["passed"] and not row["parseable"])
            ):
                raise ValueError("Invalid token budget or pass/parseability relation")
        elif row["passed"] is not None or row["parseable"] is not None:
            raise ValueError("Infrastructure/unseen cases cannot carry quality scores")
    for model in report["models"]:
        selected = [row for row in rows if row["model_key"] == model["model_key"]]
        ids = [r["item_id"] for r in selected]
        if (
            len(ids) != len(set(ids))
            or digest(ids) != report["sample"]["selected_ids_sha256"]
            or digest([{"id": row["item_id"], "category": row["category"]} for row in selected])
            != report["sample"]["selected_categories_sha256"]
            or (first_ids is not None and ids != first_ids)
            or dict(Counter(r["category"] for r in selected)) != expected_counts
        ):
            raise ValueError("Model cases differ from the frozen ordered IDs/categories")
        first_ids = ids
        summary = model["summary"]
        known = [row for row in selected if row["state"] in OUTCOMES]
        ready = len(known) == len(selected)
        expected_accuracy = sum(row["passed"] for row in known) / len(selected) if ready else None
        if summary["accuracy"] != expected_accuracy:
            raise ValueError("Overall accuracy/coverage is inconsistent")
        if summary["status"] == "missing":
            if any(row["state"] != "unseen" for row in selected):
                raise ValueError("Missing model has captured results")
            continue
        if (
            summary["status"] != ("complete" if ready else "incomplete")
            or summary["coverage"] != len(known) / len(selected)
            or summary["states"] != dict(Counter(r["state"] for r in selected))
        ):
            raise ValueError("Model summary disagrees with case states")
        expected_groups = {}
        for category in categories:
            quota = expected_counts[category]
            group = [row for row in known if row["category"] == category]
            passed = sum(row["passed"] for row in group)
            expected_groups[category] = {
                "expected": quota,
                "captured": len(group),
                "passed": passed,
                "parseable": sum(row["parseable"] for row in group),
                "accuracy": passed / quota if len(group) == quota else None,
                "wilson_95_interval": wilson(passed, quota) if len(group) == quota else None,
            }
        if summary["categories"] != expected_groups:
            raise ValueError("Category summary disagrees with fixed denominators")
    if (
        report["expected_cases"] != len(rows)
        or report["captured_cases"] != captured
        or report["complete"] is not (captured == len(rows))
        or captured == 0
    ):
        raise ValueError("Collection coverage is inconsistent or empty")
    return report, rows


def totals(engine):
    with engine.connect() as connection:
        compact = case_storage.active(connection)
        result = {
            table.name: connection.scalar(select(func.count()).select_from(table))
            for table in (samples, collections, models) + (() if compact else (cases,))
        }
        if compact:
            result["evaluation_case_memberships"] = case_storage.count_cases(connection)
            result["evaluation_case_observations"] = connection.scalar(
                text("SELECT count(*) FROM evaluation_case_observations")
            )
        return result


def persist(engine, bundle, *, supabase=False):
    report, rows = validate(bundle)
    # Missing cases remain explicit in the sealed bundle and report denominators;
    # the database stores observations, rather than materializing unseen placeholders.
    observed_rows = [row for row in rows if row["state"] != "unseen"]
    identifier = report["collection_id"]
    with engine.begin() as connection:
        if engine.dialect.name == "postgresql":
            connection.execute(
                text("SELECT pg_advisory_xact_lock_shared(:key)"), {"key": case_storage.LOCK}
            )
        verify_schema(connection, supabase=supabase)
        if engine.dialect.name == "postgresql":
            connection.execute(
                text("SELECT pg_advisory_xact_lock(:key)"),
                {"key": int(digest(report["cohort_id"])[:15], 16)},
            )
        sample = connection.scalar(
            select(samples.c.definition).where(samples.c.freeze_id == report["freeze_id"])
        )
        if sample is not None and sample != report["sample"]:
            raise ValueError("Refusing to change the stored frozen sample")
        previous = connection.scalar(
            select(collections.c.report).where(collections.c.collection_id == identifier)
        )
        if previous is not None and previous != report:
            raise ValueError("Refusing to overwrite a scored collection")
        incoming = {(row["model_key"], row["item_id"]): row for row in rows}
        for model in () if engine.dialect.name == "postgresql" else report["models"]:
            prior_cases = connection.execute(
                select(cases.c.item_id, cases.c.assessment)
                .join(
                    models,
                    (models.c.collection_id == cases.c.collection_id)
                    & (models.c.model_key == cases.c.model_key),
                )
                .where(
                    models.c.execution_id == model["execution_id"],
                    models.c.model_key == model["model_key"],
                    cases.c.state.in_(OUTCOMES),
                )
            ).all()
            for item_id, old in prior_cases:
                new = incoming[(model["model_key"], item_id)]
                if new["state"] in OUTCOMES and old != new:
                    raise ValueError("A finalized output changed within the same model execution")
        connection.execute(
            insert_for(engine, samples)
            .values(freeze_id=report["freeze_id"], definition=report["sample"])
            .on_conflict_do_nothing()
        )
        connection.execute(
            insert_for(engine, collections)
            .values(
                collection_id=identifier,
                freeze_id=report["freeze_id"],
                cohort_id=report["cohort_id"],
                imported_at=datetime.now(UTC).isoformat(),
                complete=report["complete"],
                captured_cases=report["captured_cases"],
                report=report,
            )
            .on_conflict_do_nothing()
        )
        connection.execute(
            insert_for(engine, models)
            .values([{"collection_id": identifier, **model} for model in report["models"]])
            .on_conflict_do_nothing()
        )
        # Full eligible collections can exceed PostgreSQL's bind-parameter limit.
        # Keep bounded inserts inside the same atomic collection transaction.
        compact = case_storage.active(connection)
        if compact:
            case_storage.persist(connection, identifier, observed_rows)
        execution_ids = {model["model_key"]: model["execution_id"] for model in report["models"]}
        for offset in () if compact else range(0, len(observed_rows), 1000):
            page = observed_rows[offset : offset + 1000]
            payload = json.dumps(
                [
                    {
                        "model_key": row["model_key"],
                        "item_id": row["item_id"],
                        "state": row["state"],
                        "execution_id": execution_ids[row["model_key"]],
                        "assessment": row,
                    }
                    for row in page
                ],
                allow_nan=False,
            )
            if engine.dialect.name == "postgresql":
                conflict = connection.scalar(
                    text("""
                    SELECT 1 FROM jsonb_to_recordset(CAST(:page AS jsonb))
                        AS incoming(model_key text,item_id text,state text,execution_id text,assessment jsonb)
                    JOIN evaluation_model_results m ON m.model_key=incoming.model_key
                        AND m.execution_id=incoming.execution_id
                    JOIN evaluation_case_results c ON c.collection_id=m.collection_id
                        AND c.model_key=m.model_key AND c.item_id=incoming.item_id
                    WHERE c.state=ANY(:final_states) AND incoming.state=ANY(:final_states)
                        AND c.assessment::jsonb <> incoming.assessment LIMIT 1
                """),
                    {"page": payload, "final_states": sorted(OUTCOMES)},
                )
                if conflict:
                    raise ValueError("A finalized output changed within the same model execution")
            connection.execute(
                insert_for(engine, cases)
                .values(
                    [
                        {
                            "collection_id": identifier,
                            "model_key": row["model_key"],
                            "item_id": row["item_id"],
                            "category": row["category"],
                            "state": row["state"],
                            "assessment": row,
                        }
                        for row in page
                    ]
                )
                .on_conflict_do_nothing()
            )
            if engine.dialect.name == "postgresql":
                matched = connection.scalar(
                    text("""
                    SELECT count(*) FROM jsonb_to_recordset(CAST(:page AS jsonb))
                        AS incoming(model_key text,item_id text,state text,assessment jsonb)
                    JOIN evaluation_case_results c ON c.collection_id=:collection
                        AND c.model_key=incoming.model_key AND c.item_id=incoming.item_id
                    WHERE c.state=incoming.state
                        AND c.category=incoming.assessment->>'category'
                        AND c.assessment::jsonb=incoming.assessment
                """),
                    {"page": payload, "collection": identifier},
                )
                if matched != len(page):
                    raise ValueError("Stored cases disagree with the scored collection")
        stored_models = (
            connection.execute(select(models).where(models.c.collection_id == identifier))
            .mappings()
            .all()
        )
        if {
            row["model_key"]: {k: row[k] for k in report["models"][0]} for row in stored_models
        } != {row["model_key"]: row for row in report["models"]}:
            raise ValueError("Stored model links disagree with the scored collection")
        if compact:
            pass  # Compact memberships were reconciled against every observed case above.
        elif engine.dialect.name == "postgresql":
            stored_count = connection.scalar(
                select(func.count())
                .select_from(cases)
                .where(cases.c.collection_id == identifier, cases.c.state != "unseen")
            )
            if stored_count != len(observed_rows):
                raise ValueError("Stored cases disagree with the scored collection")
        else:
            stored = connection.execute(
                select(cases.c.model_key, cases.c.item_id, cases.c.assessment).where(
                    cases.c.collection_id == identifier, cases.c.state != "unseen"
                )
            ).all()
            if {(key, item): value for key, item, value in stored} != {
                (r["model_key"], r["item_id"]): r for r in observed_rows
            }:
                raise ValueError("Stored cases disagree with the scored collection")
    return {
        "collection_id": identifier,
        "publication": "verified",
        "complete": report["complete"],
        "captured_cases": report["captured_cases"],
        "stored_totals": totals(engine),
    }


def read_latest(engine, cohort_id):
    """A later partial import cannot displace a completed comparison."""
    with engine.connect() as connection:
        row = connection.execute(
            select(collections.c.report)
            .where(collections.c.cohort_id == cohort_id)
            .order_by(
                collections.c.complete.desc(),
                collections.c.captured_cases.desc(),
                collections.c.imported_at.desc(),
                collections.c.collection_id.desc(),
            )
            .limit(1)
        ).scalar_one_or_none()
        return {"state": "ready", "report": row} if row is not None else {"state": "empty"}
