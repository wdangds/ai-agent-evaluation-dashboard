# PostgreSQL design and normalization

The normalized catalog and metadata-serving migrations are applied locally and
to Supabase. Application releases with the serving integration read their
business metadata from `core`; older releases use retained evidence projections.

`core` contains the normalized business catalog. `public` retains immutable
pipeline documents, observation history, scored evidence and existing migration
controls. The business tables have atomic values and explicit relationships;
historical JSON documents remain an evidence layer. This is not a claim that
every archived JSON report has been decomposed into third normal form.

## Business ER diagram

```mermaid
erDiagram
    repositories ||--o{ versions : has
    versions ||--o| dataset_reviews : documents
    dataset_reviews ||--o{ dataset_capabilities : assigns
    capabilities ||--o{ dataset_capabilities : describes
    capability_categories ||--o{ capabilities : groups
    dataset_reviews ||--o{ review_sources : cites
    versions ||--o| model_versions : describes
    model_families ||--o{ model_versions : groups
    versions ||--o{ version_licenses : declares
    licenses ||--o{ version_licenses : identifies
    versions ||--o{ dataset_profiles : measures
    repositories ||--o{ profile_sources : registers
    versions ||--o{ dataset_languages : declares
    versions ||--o{ dataset_tasks : declares
    versions ||--o{ dataset_fields : declares
    versions ||--o{ dataset_splits : declares
    versions ||--o{ dataset_sizes : declares
    versions ||--o{ model_parents : records
```

[database_schema.dbml](database_schema.dbml) is generated from actual PostgreSQL
columns, primary keys, unique constraints and foreign keys. Its groups separate
`normalized_catalog`, `pipeline_evidence` and `pipeline_control`. Use the first
group for the main project report; show evidence tables when explaining lineage.
Obsolete legacy collector tables were removed from the diagram because they do
not exist in the hosted database. No diagram has been uploaded publicly.

| Data | Relational design |
| --- | --- |
| Repository and revision | Repository name/kind live once in `repositories`; each immutable revision is a row in `versions`. Model and dataset names cannot collide. |
| Capabilities | `capabilities` defines one capability per row. `dataset_capabilities` has one `(version_id, capability_id)` assignment per row, enforced by its composite primary key and foreign keys. |
| Generalized categories | Each detailed capability references one shared category. The `dataset_categories` view derives version/category membership; no second category list is stored. |
| Reviews | One exact-version review records status, scope, rationale, date and configuration checksum. Source URLs are individual `review_sources` rows. Complete inspection details remain in the reviewed configuration. |
| Model attributes | Family is a foreign key; parameter count is a nullable positive integer. Unknown values remain NULL. A registered pin can have no observed model metadata yet. |
| Licenses | `version_licenses` allows multiple individual declarations per version. Publisher spelling is retained; differently spelled identifiers are not silently asserted legally equivalent. |
| Dataset metadata | Languages, task identifiers and field names have one value per row. A split is keyed by version, configuration and split name, with a nullable reported count. |
| Measurements | `dataset_profiles` has scalar row/token/repetition measurements and foreign keys to real selected-file or preview evidence. `profile_measurements` calculates repetition percentage from the recorded numerator and denominator. |

A readable display can aggregate tags into a string without making the stored
business relationship multi-valued. Capabilities describe dataset content; they
do not imply evaluation approval or a comparable model score.

## Pipeline continuity

[Migration 013](../migrations/013_normalized_catalog.sql) installs triggers on
discovery entries, content-profile entries and selected-file profile versions.
Ordinary inserts update `core` in the **same transaction**, including writes from
the currently deployed older workers. Failed transactions cannot leave a
partially published normalized observation.

[Migration 014](../migrations/014_core_metadata_serving.sql) adds the remaining
publisher declarations, review narrative columns, parent declarations and the
single-row metadata publication marker. Applied migration files stay immutable.

[CatalogWarehouse](../src/warehouse.py) owns migration, backfill, review
publication, evidence preservation checks and ER generation. Discovery
publication refreshes configured reviews and capability
assignments. Configuration files remain the reviewed, version-controlled
authoring source; manual table-editor changes are not a replacement for them.
Source registrations include reviewed declarations such as When2Call's language,
license and splits even when no API observation exists. Their metadata run stays
NULL; registration does not fabricate a discovery run.

Older replays and partial discovery runs cannot replace newer complete metadata.
Backfill reads metadata once per exact version and extracts profile measurements
inside PostgreSQL, without transferring full file inventories or run reports.
The website reads repositories, versions, capability assignments, reviews,
model attributes, licenses, parents and dataset declarations from normalized
tables through [the read projection](../src/catalog/normalized.py). Two set-based
queries avoid multiplying rows across independent lists. Only small operational
fields and observation dates come from discovery history; complete reports are
not transferred. SQL values are authoritative: browser callbacks do not refill
them from configuration.

Source-inspection details from configuration supplement a review only when its
checksum matches the published exact-version review. Original profile metrics,
quality audits and scored results keep their existing bounded evidence paths.
The single `core.catalog_state` revision participates in cache invalidation, so
a review-only publication is detected without a new discovery run. The shared
hourly cache and preferred-profile selection remain; browser interactions do not
trigger migrations, backfills or database reads. SQLite tests and installations
not yet initialized retain the legacy compatibility path.

## Reporting SQL

Count versions per generalized category. Multi-label versions may contribute to
several categories; totals are not a dataset census.

```sql
SELECT c.label, count(*) AS dataset_versions
FROM core.dataset_categories d
JOIN core.capability_categories c USING (category_id)
GROUP BY c.category_id, c.label
ORDER BY dataset_versions DESC;
```

Inspect measurements with readable names and retained version/scope information:

```sql
SELECT r.repository, v.revision, m.coverage, m.rows_scanned,
       m.input_tokens_p95, m.repeated_input_percent, m.reason
FROM core.profile_measurements m
JOIN core.versions v USING (version_id)
JOIN core.repositories r USING (repository_id)
WHERE r.repository = 'Team-ACE/ToolACE';
```

Profile rows are observations, including historical samples, failed scans and
separate BFCL files. **1,519 observations are not 1,519 datasets** or the dashboard's
289 preferred profiles. Do not sum repeated attempts, mix full/sample scopes, or
average p95 values into a claimed whole-dataset percentile. Missing measurements
remain NULL, with coverage, completion and recorded reasons retained. The
existing report pipeline keeps its detailed measurement-availability diagnosis.

## Cleanup and retained controls

All **20 original project tables** are used by current ingestion, verification
or display code. None was proven unused, so none was dropped. Specifically:

- Five migration ledgers contain **10 rows total**, occupying 320 KiB allocated.
  Publishers still check them; deleting them would break weekly ingestion. New
  business-schema migrations use one `core.schema_migrations` ledger.
- Historical scans may supply the best usable evidence. Discovery history
  supplies first/last observation dates. Scored collections and development
  smoke evidence preserve provenance even when not displayed.
- Supabase-managed `auth`, `storage`, `realtime` and other provider schemas,
  including their migration tables, are outside this cleanup.

Normalization improves integrity; it adds a small relational representation and
does not reclaim transferred data or reset egress usage. Compact SQL projections
and shared dashboard caching remain necessary. After migration 013, allocated table/index
space was approximately **4.84 MiB for `core`** and **24.73 MiB for the existing
public tables**. Ordinary `VACUUM (ANALYZE)` maintains reusable space and planner
statistics; it does not force physical shrinking.

## Maintenance and verification

```bash
# Read-only inventory.
.venv/bin/python -m src.warehouse --target hosted

# Idempotent migration/backfill; no dataset downloads or GPU work.
.venv/bin/python -m src.warehouse --target hosted --apply

# Regenerate the ER source without changing database data.
.venv/bin/python -m src.warehouse --target hosted --write-erd

# Optional real-PostgreSQL check; synthetic changes roll back.
WAREHOUSE_TEST_TARGET=local-compose .venv/bin/python -m pytest -q tests/test_warehouse.py
```

Use `--target local-compose` for Docker PostgreSQL. Local storage keeps its
original six selected-file profiles; it is not automatically a hosted clone.
Initialization creates required pipeline tables when absent. Every `core` table
has RLS enabled, schema access is revoked from PUBLIC, and no browser policies
or Data API exposure are added.

The normalized hosted catalog has **548 model versions**, **312 dataset versions**,
**15 capabilities**, **7 categories** and **415 capability assignments**.
A private schema-only backup and before/after content fingerprints are under
`data/processed/database_normalization/` (ignored by Git). Exact fingerprints
matched for all original project tables, including 2,600 case assessments,
13 model result rows, six selected-file profiles and all migration checks.

**30 focused checks passed**, including a real local PostgreSQL transaction for
automatic writes, scalar metrics, duplicate/FK rejection, replay behavior, RLS,
authoritative SQL metadata and review-only cache invalidation. A further targeted
check covers registered When2Call declarations. Synthetic writes rolled back.
Hosted comparison found zero business-metadata differences across all 860
versions and identical scores, profile measurements, report completeness and
quality-audit totals. No GPU evaluations were rerun.

The saved catalog was also replayed through the actual Prefect publication flow
without fetching new source data. [The verified run](https://app.prefect.cloud/account/6c9e725e-1be9-4c33-9b4c-11c505f96d1d/workspace/874f7ef4-d029-45b2-be56-ca8c0d0b3783/runs/flow-run/06b160f0-bc3b-72ad-8000-b39bc1764973)
completed both publication and promotion. After replay, the normalized metadata,
scores, profile measurements, report completeness and quality totals still
matched the pre-integration snapshot. The public outage seed now contains the
same real `core` read model.

The old application remains compatible with the untouched public tables. A
rollback of `core` must account for its new application hooks and remove its
triggers; do not delete original evidence. Applied migration checksums are
immutable: subsequent schema changes require a new migration.
