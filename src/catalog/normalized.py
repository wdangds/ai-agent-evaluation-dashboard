"""Bounded, read-only business metadata from core; audit/scoring evidence stays separate."""

from collections import defaultdict
from copy import deepcopy

from sqlalchemy import text


def revision(connection):
    if connection.dialect.name != "postgresql" or not connection.scalar(
        text("SELECT to_regclass('core.catalog_state') IS NOT NULL")
    ):
        return None
    return connection.scalar(text("SELECT revision FROM core.catalog_state WHERE singleton"))


def read_records(connection, publication):
    """Two set-based queries; never fetch complete discovery or profiling reports."""
    from src.catalog.model_metadata import model_metadata
    from src.catalog.reviews import dataset_reviews
    from src.evaluation.execution_bundle import digest

    rows = (
        connection.execute(
            text("""
        WITH observed AS (
            SELECT e.entry_id, min(r.observed_at) AS first_seen_at, max(r.observed_at) AS last_seen_at
            FROM public.discovery_catalog_entries e JOIN public.discovery_catalog_runs r USING(run_id)
            WHERE r.status='complete' GROUP BY e.entry_id
        )
        SELECT v.version_id AS entry_id,r.kind,r.repository,v.revision,v.title AS title_reported,
            v.description AS description_reported,v.source_url,v.access,v.source_modified_at,
            m.family_id AS family_group,m.family_mapping_status,m.parameter_count AS parameter_count_reported,
            m.parameter_count_source,m.review_sha256 AS model_review_sha256,
            d.decision,d.mapping_status,d.mapping_scope,d.rationale,d.summary,d.limitations,d.next_step,
            d.reviewed_on,d.review_sha256,d.use_case,d.reference_notes,
            coalesce(e.record->>'purpose',d.purpose) AS purpose,
            e.record->'origins' AS origins,e.record->>'review_status' AS review_status,
            e.record->>'scope' AS scope,e.record->'reason_codes' AS reason_codes,
            e.record->'source' AS source,
            e.record->'downloads' AS downloads,e.record->'likes' AS likes,
            o.first_seen_at,o.last_seen_at,o.first_seen_at=:observed_at AS new_this_refresh
        FROM core.versions v JOIN core.repositories r USING(repository_id)
        LEFT JOIN core.model_versions m USING(version_id)
        LEFT JOIN core.dataset_reviews d USING(version_id)
        LEFT JOIN public.discovery_catalog_entries e ON e.entry_id=v.version_id AND e.run_id=v.metadata_run_id
        LEFT JOIN observed o ON o.entry_id=v.version_id
        ORDER BY r.kind,r.repository,v.revision
    """),
            {"observed_at": publication},
        )
        .mappings()
        .all()
    )
    # Independent sets avoid a Cartesian product between capabilities, languages,
    # licenses and splits. Only atomic values and small evidence citations cross.
    values = connection.execute(
        text("""
        SELECT version_id,'license' AS field,to_jsonb(license_id) AS value FROM core.version_licenses
        UNION ALL SELECT version_id,'language',to_jsonb(language_code) FROM core.dataset_languages
        UNION ALL SELECT version_id,'task',to_jsonb(task_id) FROM core.dataset_tasks
        UNION ALL SELECT version_id,'column',to_jsonb(field_name) FROM core.dataset_fields
        UNION ALL SELECT version_id,'size',to_jsonb(size_category) FROM core.dataset_sizes
        UNION ALL SELECT version_id,'parent',to_jsonb(parent_repository) FROM core.model_parents
        UNION ALL SELECT version_id,'capability',to_jsonb(capability_id) FROM core.dataset_capabilities
        UNION ALL SELECT version_id,'split',jsonb_build_object('configuration',configuration,'split',split,'rows',reported_rows) FROM core.dataset_splits
        UNION ALL SELECT version_id,'source',jsonb_build_object('url',source_url,'sha256',source_sha256) FROM core.review_sources
        ORDER BY version_id,field,value
    """)
    ).all()
    attached = defaultdict(lambda: defaultdict(list))
    for identifier, field, value in values:
        attached[identifier][field].append(value)
    records = []
    for saved in rows:
        row = dict(saved)
        items = attached[row["entry_id"]]
        row["_metadata_source"] = "core"
        for target, field in (
            ("languages_reported", "language"),
            ("tasks_reported", "task"),
            ("fields_reported", "column"),
            ("size_categories_reported", "size"),
            ("declared_parents", "parent"),
            ("splits_reported", "split"),
        ):
            row[target] = items[field]
        licenses = items["license"]
        row["license_reported"] = licenses[0] if len(licenses) == 1 else licenses or None
        if row["kind"] == "dataset" and row["decision"]:
            configured = dataset_reviews().get(row["repository"], row["revision"])
            # Supplementary source-inspection evidence is shown only when its
            # checksum matches the published review. Business values come from SQL.
            review = (
                deepcopy(configured)
                if configured and digest(configured) == row["review_sha256"]
                else {}
            )
            review.update(
                {
                    key: row[key]
                    for key in (
                        "repository",
                        "revision",
                        "decision",
                        "summary",
                        "limitations",
                        "next_step",
                        "use_case",
                        "reference_notes",
                    )
                }
            )
            review["entry_id"] = row["entry_id"]
            review["reviewed_on"] = row["reviewed_on"].isoformat()
            review["capability_mapping"] = dict(
                status=row["mapping_status"],
                scope=row["mapping_scope"],
                rationale=row["rationale"],
                capabilities=items["capability"],
            )
            sources = {e["url"]: e for e in review.get("evidence", [])}
            review["evidence"] = [{**sources.get(e["url"], {}), **e} for e in items["source"]]
            row["documentation_review"] = review
        elif row["kind"] == "model":
            configured = model_metadata().records.get((row["repository"], row["revision"]))
            if configured and digest(configured) == row["model_review_sha256"]:
                review = deepcopy(configured)
                review.update(
                    {
                        key: row[key]
                        for key in (
                            "family_group",
                            "family_mapping_status",
                            "parameter_count_reported",
                            "parameter_count_source",
                            "license_reported",
                            "declared_parents",
                        )
                    }
                )
                row["metadata_review"] = review
        for key in (
            "decision",
            "mapping_status",
            "mapping_scope",
            "rationale",
            "summary",
            "limitations",
            "next_step",
            "reviewed_on",
            "review_sha256",
            "model_review_sha256",
            "use_case",
            "reference_notes",
        ):
            row.pop(key, None)
        records.append(row)
    return records
