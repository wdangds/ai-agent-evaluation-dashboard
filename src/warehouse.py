"""Normalized PostgreSQL catalog, kept transactionally in sync with pipeline evidence.

Immutable reports are audit documents, not the relational business model. This
module owns migration/backfill and revision-bound review publication; PostgreSQL
triggers maintain ordinary discovery/profile writes, including older workers.
"""

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import inspect, text

from src.config import PROJECT_ROOT
from src.db import Database

MIGRATION = PROJECT_ROOT / "migrations/013_normalized_catalog.sql"
MIGRATIONS = (MIGRATION, PROJECT_ROOT / "migrations/014_core_metadata_serving.sql")
OUTPUT = PROJECT_ROOT / "data/processed/database_normalization"


def available(connection):
    return connection.dialect.name == "postgresql" and connection.scalar(
        text("SELECT to_regclass('core.schema_migrations') IS NOT NULL")
    )


def reviewed_records(records):
    """Use the same version-specific fills as the website, without importing Dash."""
    from src.catalog.model_metadata import enrich_models
    from src.catalog.reviews import dataset_reviews

    result = enrich_models(records)
    for row in result:
        if row["kind"] == "model" and not row.get("family_mapping_status"):
            row["family_mapping_status"] = (row.get("metadata_review") or {}).get(
                "family_mapping_status"
            )
        elif row["kind"] == "dataset":
            review = dataset_reviews().get(row["repository"], row["revision"])
            for key, value in (review or {}).get("metadata_fill", {}).items():
                if not row.get(key):
                    row[key] = value
    return result


def publish_reviews(connection):
    """Join configured reviews to existing exact versions; never create ancestor models."""
    from src.catalog.dataset_metadata import CAPABILITY_DEFINITIONS, dataset_taxonomy
    from src.catalog.discovery import curated_entries
    from src.catalog.reviews import dataset_reviews
    from src.evaluation.execution_bundle import digest

    register_sources(connection)
    taxonomy = dataset_taxonomy()
    connection.execute(
        text(
            "INSERT INTO core.capability_categories VALUES (:id, :label, :description) "
            "ON CONFLICT (category_id) DO UPDATE SET label=EXCLUDED.label, description=EXCLUDED.description"
        ),
        [
            {k: row[k] for k in ("id", "label", "description")}
            for row in taxonomy.categories.values()
        ],
    )
    connection.execute(
        text(
            "INSERT INTO core.capabilities VALUES (:id, :category, :label, :description) "
            "ON CONFLICT (capability_id) DO UPDATE SET category_id=EXCLUDED.category_id, "
            "label=EXCLUDED.label, description=EXCLUDED.description"
        ),
        [
            dict(id=key, category=taxonomy.by_capability[key], **value)
            for key, value in CAPABILITY_DEFINITIONS.items()
        ],
    )
    versions = set(connection.execute(text("SELECT version_id FROM core.versions")).scalars())
    reviews = [r for r in dataset_reviews().records.values() if r["entry_id"] in versions]
    if not reviews:
        return
    connection.execute(
        text(
            "INSERT INTO core.dataset_reviews (version_id,decision,mapping_status,mapping_scope,"
            "rationale,summary,limitations,next_step,reviewed_on,review_sha256,purpose,use_case,reference_notes) VALUES "
            "(:id,:decision,:status,:scope,:rationale,:summary,:limitations,:next_step,:date,:sha,:purpose,:use_case,:reference_notes) "
            "ON CONFLICT (version_id) DO UPDATE SET decision=EXCLUDED.decision, "
            "mapping_status=EXCLUDED.mapping_status, mapping_scope=EXCLUDED.mapping_scope, "
            "rationale=EXCLUDED.rationale, summary=EXCLUDED.summary, limitations=EXCLUDED.limitations, "
            "next_step=EXCLUDED.next_step, reviewed_on=EXCLUDED.reviewed_on, review_sha256=EXCLUDED.review_sha256, "
            "purpose=EXCLUDED.purpose,use_case=EXCLUDED.use_case,reference_notes=EXCLUDED.reference_notes"
        ),
        [
            dict(
                id=r["entry_id"],
                decision=r["decision"],
                status=r["capability_mapping"]["status"],
                scope=r["capability_mapping"]["scope"],
                rationale=r["capability_mapping"]["rationale"],
                summary=r["summary"],
                limitations=r["limitations"],
                next_step=r["next_step"],
                date=r["reviewed_on"],
                sha=digest(r),
                purpose=r.get("purpose"),
                use_case=r.get("use_case"),
                reference_notes=r.get("reference_notes"),
            )
            for r in reviews
        ],
    )
    ids = [r["entry_id"] for r in reviews]
    for table in ("dataset_capabilities", "review_sources"):
        connection.execute(
            text(f"DELETE FROM core.{table} WHERE version_id = ANY(:ids)"), {"ids": ids}
        )
    assignments = [
        dict(id=r["entry_id"], capability=capability)
        for r in reviews
        for capability in r["capability_mapping"]["capabilities"]
    ]
    if assignments:
        connection.execute(
            text("INSERT INTO core.dataset_capabilities VALUES (:id,:capability)"), assignments
        )
    sources = {(r["entry_id"], e["url"]): e.get("sha256") for r in reviews for e in r["evidence"]}
    if sources:
        connection.execute(
            text("INSERT INTO core.review_sources VALUES (:id,:url,:sha)"),
            [dict(id=key[0], url=key[1], sha=value) for key, value in sources.items()],
        )
    # A review-only publication must invalidate the shared website cache even
    # when immutable discovery/profile run IDs have not changed.
    revision = digest(
        {
            "contract": "normalized-catalog-v1",
            "publisher_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "registered_sources": curated_entries(),
            "reviews": [
                digest(json.loads(path.read_text()))
                for path in (
                    PROJECT_ROOT / "config/dataset_reviews.json",
                    PROJECT_ROOT / "config/model_metadata_reviews.json",
                    PROJECT_ROOT / "config/model_family_rules.json",
                    PROJECT_ROOT / "config/dataset_taxonomy.json",
                )
            ],
        }
    )
    connection.execute(
        text(
            "INSERT INTO core.catalog_state(singleton,revision) VALUES(true,:revision) "
            "ON CONFLICT(singleton) DO UPDATE SET revision=EXCLUDED.revision,published_at=now() "
            "WHERE catalog_state.revision IS DISTINCT FROM EXCLUDED.revision"
        ),
        {"revision": revision},
    )


def register_sources(connection):
    """Keep configured source bindings ready before bundle inserts fire triggers."""
    from src.catalog.discovery import curated_entries

    for row in reviewed_records(curated_entries()):
        connection.execute(
            text("SELECT core.upsert_version(:id,:kind,:repo,:sha,CAST(:payload AS jsonb),NULL)"),
            dict(
                id=row["entry_id"],
                kind=row["kind"],
                repo=row["repository"],
                sha=row["revision"],
                payload=json.dumps(row, ensure_ascii=False, allow_nan=False),
            ),
        )
        publish_registered(connection, row)
        sync_details(connection, [(row, None)])
        if not row.get("profile_source_key"):
            continue
        bind_profile_source(connection, row["profile_source_key"], row["repository"])


def bind_profile_source(connection, key, repository):
    """A source key is stable across revisions; it cannot be reassigned to another dataset."""
    bound = connection.scalar(
        text(
            "INSERT INTO core.profile_sources "
            "SELECT :key,repository_id FROM core.repositories WHERE kind='dataset' AND repository=:repo "
            "ON CONFLICT(source_key) DO UPDATE SET repository_id=EXCLUDED.repository_id "
            "WHERE profile_sources.repository_id=EXCLUDED.repository_id RETURNING repository_id"
        ),
        dict(key=key, repo=repository),
    )
    if bound is None:
        raise ValueError("Profile source key is missing or already bound to another repository")


def register_profile_spec(connection, spec):
    """Register an explicit custom-bundle identity before the existing normalization trigger."""
    if not spec.get("repository"):
        return  # Historical reports use the configured source-key registration.
    from src.datasets.sources import DatasetSource
    from src.evaluation.execution_bundle import digest

    identity = dict(kind="dataset", repository=spec["repository"], revision=spec["revision"])
    source = DatasetSource.for_record(spec)
    payload = {
        **identity,
        "source_url": source.web_url(spec["revision"]),
        "license_reported": spec.get("license"),
    }
    connection.execute(
        text("SELECT core.upsert_version(:id,'dataset',:repo,:sha,CAST(:payload AS jsonb),NULL)"),
        dict(
            id=digest(identity),
            repo=spec["repository"],
            sha=spec["revision"],
            payload=json.dumps(payload),
        ),
    )
    bind_profile_source(connection, spec["source_key"], spec["repository"])


def publish_registered(connection, row):
    """Publish reviewed declarations for pins without an API observation.

    Keep metadata_run_id NULL: configuration evidence is not an invented Hub run.
    Observed versions remain owned by the newer, complete discovery publication.
    """
    identifier = row["entry_id"]
    if not connection.scalar(
        text("SELECT metadata_run_id IS NULL FROM core.versions WHERE version_id=:id"),
        {"id": identifier},
    ):
        return
    payload = json.dumps(row, ensure_ascii=False, allow_nan=False)
    connection.execute(
        text(
            "UPDATE core.versions SET title=CAST(:payload AS jsonb)->>'title_reported',"
            "description=CAST(:payload AS jsonb)->>'description_reported',"
            "source_url=CAST(:payload AS jsonb)->>'source_url',access=CAST(:payload AS jsonb)->>'access' "
            "WHERE version_id=:id"
        ),
        {"id": identifier, "payload": payload},
    )
    license_value = row.get("license_reported") or (row.get("license_evidence") or {}).get(
        "license"
    )
    licenses = (
        license_value
        if isinstance(license_value, list)
        else [license_value]
        if license_value
        else []
    )
    for value in sorted(set(licenses)):
        connection.execute(
            text("INSERT INTO core.licenses VALUES (:value) ON CONFLICT DO NOTHING"),
            {"value": value},
        )
    for table, column, values in (
        ("version_licenses", "license_id", licenses),
        ("dataset_languages", "language_code", row.get("languages_reported") or []),
        ("dataset_tasks", "task_id", row.get("tasks_reported") or []),
        ("dataset_fields", "field_name", row.get("fields_reported") or []),
    ):
        connection.execute(
            text(f"DELETE FROM core.{table} WHERE version_id=:id"), {"id": identifier}
        )
        if values:
            connection.execute(
                text(f"INSERT INTO core.{table}(version_id,{column}) VALUES (:id,:value)"),
                [{"id": identifier, "value": value} for value in sorted(set(values))],
            )
    connection.execute(
        text("DELETE FROM core.dataset_splits WHERE version_id=:id"), {"id": identifier}
    )
    splits = row.get("splits_reported") or []
    if splits:
        connection.execute(
            text(
                "INSERT INTO core.dataset_splits VALUES (:id,:configuration,:split,:rows) ON CONFLICT DO NOTHING"
            ),
            [{"id": identifier, **split} for split in splits],
        )
    if row["kind"] == "model":
        family = row.get("family_group")
        family = family if family not in (None, "", "Unreviewed") else None
        if family:
            connection.execute(
                text("INSERT INTO core.model_families VALUES (:family) ON CONFLICT DO NOTHING"),
                {"family": family},
            )
        connection.execute(
            text(
                "INSERT INTO core.model_versions(version_id,family_id,family_mapping_status,parameter_count,parameter_count_source) "
                "VALUES (:id,:family,:status,:parameters,:source) ON CONFLICT(version_id) DO UPDATE SET "
                "family_id=EXCLUDED.family_id,family_mapping_status=EXCLUDED.family_mapping_status,"
                "parameter_count=EXCLUDED.parameter_count,parameter_count_source=EXCLUDED.parameter_count_source"
            ),
            {
                "id": identifier,
                "family": family,
                "status": row.get("family_mapping_status"),
                "parameters": row.get("parameter_count_reported"),
                "source": row.get("parameter_count_source"),
            },
        )


def sync_catalog(connection, records, run_id):
    """Called inside catalog publication; omitted on SQLite and pre-migration databases."""
    if not available(connection):
        return
    rows = reviewed_records(records)
    if rows:
        connection.execute(
            text(
                "SELECT core.upsert_version(:id,:kind,:repository,:revision,CAST(:payload AS jsonb),:run)"
            ),
            [
                dict(
                    id=r["entry_id"],
                    kind=r["kind"],
                    repository=r["repository"],
                    revision=r["revision"],
                    payload=json.dumps(r, ensure_ascii=False, allow_nan=False),
                    run=run_id,
                )
                for r in rows
            ],
        )
        sync_details(connection, [(row, run_id) for row in rows])
    publish_reviews(connection)


def sync_details(connection, observations):
    from src.evaluation.execution_bundle import digest

    if not observations:
        return
    parameters = [
        dict(
            id=row["entry_id"],
            run=run,
            payload=json.dumps(row, ensure_ascii=False, allow_nan=False),
            review=digest(row["metadata_review"]) if row.get("metadata_review") else None,
        )
        for row, run in observations
    ]
    connection.execute(
        text(
            "SELECT core.sync_metadata_details(:id,CAST(:payload AS jsonb)) WHERE EXISTS "
            "(SELECT 1 FROM core.versions WHERE version_id=:id AND metadata_run_id IS NOT DISTINCT FROM :run)"
        ),
        parameters,
    )
    connection.execute(
        text(
            "UPDATE core.model_versions SET review_sha256=:review WHERE version_id=:id AND EXISTS "
            "(SELECT 1 FROM core.versions WHERE version_id=:id AND metadata_run_id IS NOT DISTINCT FROM :run)"
        ),
        parameters,
    )


class CatalogWarehouse:
    """One transactional migration/backfill with compact evidence-preservation checks."""

    def __init__(self, engine):
        if engine.dialect.name != "postgresql":
            raise ValueError("The normalized warehouse requires PostgreSQL")
        self.engine = engine

    @staticmethod
    def evidence(connection):
        names = sorted(inspect(connection).get_table_names(schema="public"))
        queries = [
            f"SELECT '{name}' AS name, count(*) AS rows, "
            f"md5(string_agg(md5(to_jsonb(t)::text), '' ORDER BY md5(to_jsonb(t)::text))) AS fingerprint "
            f'FROM public."{name}" t'
            for name in names
        ]
        # Names come from PostgreSQL, but reject unexpected identifiers before interpolation.
        if any(not name.replace("_", "").isalnum() for name in names):
            raise ValueError("Unexpected project table identifier")
        return [dict(r) for r in connection.execute(text(" UNION ALL ".join(queries))).mappings()]

    def migrate(self):
        from src.catalog import store
        from src.datasets import preview_store
        from src.datasets.hosted_database import initialize_supabase, provider_for
        from src.datasets.profile_store import initialize as initialize_profiles

        try:
            supabase = provider_for(self.engine.url) == "supabase"
        except ValueError:
            supabase = False
        for table, initialize in (
            ("dataset_profile_versions", initialize_profiles),
            ("discovery_catalog_entries", store.initialize),
            ("dataset_preview_entries", preview_store.initialize),
        ):
            if not inspect(self.engine).has_table(table):
                if initialize is initialize_profiles:
                    initialize(self.engine)
                    if supabase:
                        initialize_supabase(self.engine)
                else:
                    initialize(self.engine, supabase=supabase)
        with self.engine.begin() as c:
            c.execute(text("SELECT pg_advisory_xact_lock(hashtext('agent-normalized-catalog'))"))
            before = self.evidence(c)
            checksums = {}
            for path in MIGRATIONS:
                version = path.name[:3]
                checksum = hashlib.sha256(path.read_bytes()).hexdigest()
                checksums[version] = checksum
                previous = (
                    c.scalar(
                        text("SELECT sha256 FROM core.schema_migrations WHERE version=:version"),
                        {"version": version},
                    )
                    if available(c)
                    else None
                )
                if previous is not None and previous != checksum:
                    raise ValueError("Applied normalized migration checksum changed")
                if previous is None:
                    c.exec_driver_sql(path.read_text(), execution_options={"no_parameters": True})
                    c.execute(
                        text(
                            "INSERT INTO core.schema_migrations(version,sha256) VALUES (:version,:sha)"
                        ),
                        {"version": version, "sha": checksum},
                    )
            self.backfill(c)
            after = self.evidence(c)
            if before != after:
                raise ValueError("Pipeline evidence changed during normalization; rolling back")
            counts = self.counts(c)
            return dict(
                status="normalized",
                evidence_unchanged=True,
                counts=counts,
                migration_sha256=checksums["013"],
                migrations=checksums,
                evidence=after,
            )

    @staticmethod
    def backfill(c):
        # Source registrations are explicit configuration, never URL/name guesses.
        register_sources(c)
        # Pull latest metadata once per version, not complete repeated run reports.
        saved = c.execute(
            text(
                "SELECT DISTINCT ON (e.entry_id) e.record, e.run_id "
                "FROM public.discovery_catalog_entries e JOIN public.discovery_catalog_runs r USING(run_id) "
                "WHERE r.status='complete' ORDER BY e.entry_id,e.run_id DESC"
            )
        ).all()
        rows = reviewed_records([r.record for r in saved])
        run_ids = {r.record["entry_id"]: r.run_id for r in saved}
        if rows:
            c.execute(
                text(
                    "SELECT core.upsert_version(:id,:kind,:repo,:sha,CAST(:payload AS jsonb),:run)"
                ),
                [
                    dict(
                        id=r["entry_id"],
                        kind=r["kind"],
                        repo=r["repository"],
                        sha=r["revision"],
                        payload=json.dumps(r, ensure_ascii=False, allow_nan=False),
                        run=run_ids[r["entry_id"]],
                    )
                    for r in rows
                ],
            )
            sync_details(c, [(row, run_ids[row["entry_id"]]) for row in rows])
        # Keep full JSON documents server-side while extracting atomic measurements.
        c.execute(
            text(
                "SELECT core.sync_preview(run_id,entry_id,repository,revision,record::jsonb) "
                "FROM public.dataset_preview_entries ORDER BY run_id,entry_id"
            )
        )
        c.execute(
            text(
                "SELECT core.sync_bundle(profile_id,unit_key,profile::jsonb) "
                "FROM public.dataset_profile_versions ORDER BY profile_id"
            )
        )
        publish_reviews(c)

    @staticmethod
    def counts(c):
        names = inspect(c).get_table_names(schema="core")
        return {
            r.name: r.rows
            for r in c.execute(
                text(
                    " UNION ALL ".join(
                        f"SELECT '{name}' AS name,count(*) AS rows FROM core.{name}"
                        for name in sorted(names)
                    )
                )
            )
        }

    def write_diagram(self, path):
        """Generate DBML from real PK/FK/unique constraints, not a separate template."""
        inspector = inspect(self.engine)
        # Reflection can attribute a visible public target to the requested core
        # schema. Resolve target namespaces by OID, independently of search_path.
        with self.engine.connect() as c:
            target_schemas = {
                (r.source_schema, r.source_table, r.constraint_name): r.target_schema
                for r in c.execute(
                    text(
                        "SELECT sn.nspname AS source_schema, s.relname AS source_table, "
                        "p.conname AS constraint_name, tn.nspname AS target_schema "
                        "FROM pg_constraint p JOIN pg_class s ON s.oid=p.conrelid "
                        "JOIN pg_namespace sn ON sn.oid=s.relnamespace "
                        "JOIN pg_class t ON t.oid=p.confrelid "
                        "JOIN pg_namespace tn ON tn.oid=t.relnamespace "
                        "WHERE p.contype='f' AND sn.nspname IN ('core','public')"
                    )
                )
            }
        lines = [
            "Project agent_evaluation {",
            "  database_type: 'PostgreSQL'",
            "  Note: 'core: normalized business data; public: immutable pipeline evidence and control.'",
            "}",
        ]
        groups = {"normalized_catalog": [], "pipeline_evidence": [], "pipeline_control": []}
        references = []
        for schema in ("core", "public"):
            columns = inspector.get_multi_columns(schema=schema)
            keys = inspector.get_multi_pk_constraint(schema=schema)
            unique = inspector.get_multi_unique_constraints(schema=schema)
            foreign = inspector.get_multi_foreign_keys(
                schema=schema, postgresql_ignore_search_path=True
            )
            for key in sorted(columns):
                _, name = key
                qualified = f"{schema}.{name}"
                group = (
                    "pipeline_control"
                    if "migration" in name or name == "catalog_state"
                    else "normalized_catalog"
                    if schema == "core"
                    else "pipeline_evidence"
                )
                groups[group].append(qualified)
                pk = keys[key]["constrained_columns"]
                lines.extend(["", f"Table {qualified} {{"])
                for column in columns[key]:
                    data_type = column["type"].compile(dialect=self.engine.dialect).lower()
                    if " " in data_type:
                        data_type = '"' + data_type + '"'
                    flags = []
                    if len(pk) == 1 and column["name"] in pk:
                        flags.append("pk")
                    if not column["nullable"]:
                        flags.append("not null")
                    if column.get("identity"):
                        flags.append("increment")
                    suffix = " [" + ", ".join(flags) + "]" if flags else ""
                    lines.append(f"  {column['name']} {data_type}{suffix}")
                indexes = (["(" + ", ".join(pk) + ") [pk]"] if len(pk) > 1 else []) + [
                    (
                        u["column_names"][0]
                        if len(u["column_names"]) == 1
                        else "(" + ", ".join(u["column_names"]) + ")"
                    )
                    + " [unique]"
                    for u in unique[key]
                ]
                if indexes:
                    lines.extend(["  indexes {", *["    " + i for i in indexes], "  }"])
                if schema == "public" and "migration" not in name:
                    lines.append(
                        "  Note: 'Retained pipeline evidence; JSON is the original document, not a capability list in the business model.'"
                    )
                lines.append("}")
                for fk in foreign[key]:
                    source_columns = fk["constrained_columns"]
                    target_columns = fk["referred_columns"]
                    source = (
                        qualified
                        + "."
                        + (
                            source_columns[0]
                            if len(source_columns) == 1
                            else "(" + ", ".join(source_columns) + ")"
                        )
                    )
                    target_schema = target_schemas[(schema, name, fk["name"])]
                    target = f"{target_schema}.{fk['referred_table']}." + (
                        target_columns[0]
                        if len(target_columns) == 1
                        else "(" + ", ".join(target_columns) + ")"
                    )
                    references.append(f"Ref: {source} > {target}")
        for group, tables in groups.items():
            lines.extend(["", f"TableGroup {group} {{", *["  " + name for name in tables], "}"])
        lines.extend(["", *references, ""])
        Path(path).write_text("\n".join(lines))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=("local-compose", "hosted"), required=True)
    parser.add_argument(
        "--apply", action="store_true", help="Apply/backfill; otherwise inventory only"
    )
    parser.add_argument(
        "--write-erd",
        action="store_true",
        help="Regenerate docs/database_schema.dbml from this database",
    )
    args = parser.parse_args(argv)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    engine = Database(args.target, read_only=not args.apply).engine()
    try:
        service = CatalogWarehouse(engine)
        if args.apply:
            report = service.migrate()
        else:
            with engine.connect() as c:
                report = dict(
                    status="inventory",
                    evidence=service.evidence(c),
                    counts=service.counts(c) if available(c) else {},
                )
        report.update(target=args.target, observed_at=datetime.now(UTC).isoformat())
        if args.write_erd:
            service.write_diagram(PROJECT_ROOT / "docs/database_schema.dbml")
        path = OUTPUT / f"{args.target}-{'applied' if args.apply else 'inventory'}.json"
        path.write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps({k: v for k, v in report.items() if k != "evidence"}, indent=2))
    except Exception as exc:
        raise RuntimeError(
            f"Database normalization failed ({type(exc).__name__}); private connection details omitted"
        ) from None
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
