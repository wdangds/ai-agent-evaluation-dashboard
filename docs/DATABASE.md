# Database: what we store and why

We use PostgreSQL locally through Docker and online through Supabase. Most raw data stays on disk; the database holds metadata, measured profiles and verified evaluation evidence.

## Two layers

| Schema | Responsibility |
| --- | --- |
| `core` | Normalized business data: repositories, versions, capabilities, reviews, model families, licenses and profile measurements |
| `public` | Immutable pipeline observations, profile reports, evaluation results and migration records |

A repository is the source identity. A version pins one revision of it. A profile is a measurement of a version/file/scope. An evaluation records a particular model revision against a frozen dataset/protocol. These are different entities.

```mermaid
erDiagram
    repositories ||--o{ versions : has
    versions ||--o| dataset_reviews : documents
    dataset_reviews ||--o{ dataset_capabilities : assigns
    capabilities ||--o{ dataset_capabilities : defines
    capability_categories ||--o{ capabilities : groups
    versions ||--o| model_versions : describes
    model_families ||--o{ model_versions : groups
    versions ||--o{ version_licenses : declares
    licenses ||--o{ version_licenses : defines
    versions ||--o{ dataset_profiles : measures
```

For the complete diagram, use [database_schema.dbml](database_schema.dbml), generated from PostgreSQL constraints. The small diagram above is an overview, not the entire schema.

## Normalization

A dataset with several capabilities has several rows in `core.dataset_capabilities`, rather than a comma-separated value. Licenses, languages, splits and related declarations have their own relationships. Unknown parameter counts and measurements remain NULL.

Immutable JSON reports remain as evidence. This does not mean every archived document is in third normal form. The business catalog supplies normalized metadata; the evidence layer preserves what a pipeline actually observed.

Migrations 013/014 install normalized catalog synchronization and metadata serving. Ordinary ingestion updates related core records in the same transaction. The dashboard reads core metadata and bounded profile/score evidence; a review-only publication invalidates its cache.

New reviewed profiles carry an explicit repository identity. Ingestion registers that version/source binding before the existing normalization trigger runs; custom bundles need no new table or dataset-specific migration. Source keys cannot be reassigned to another repository. Historical profiles without the explicit identity retain their configured source-key mapping.

## Compact evaluation evidence

Migration 015 stores each distinct case assessment once in `evaluation_case_observations`.
A lossless, versioned compressed payload retains every original field; its SHA-256
covers the original assessment. `evaluation_case_memberships` links integer model-result
IDs to assessments, preserving every historical collection without copying its cases.
Reports, summaries, frozen denominators and scores are unchanged. Finalized-output
checks compare assessment hashes inside PostgreSQL to keep database egress low.

```bash
# Read-only plan; requires the locally sealed bundles for every stored collection.
python -m src.evaluation.compact_database --target hosted
# Creates a verified local backup, moves collections atomically, and resumes safely.
python -m src.evaluation.compact_database --target hosted --apply --output data/processed/storage_compaction/current
```

The command verifies old assessments against sealed local bundles before retiring
any duplicate rows. It vacuums empty tail pages between collections and stops at
its configured storage threshold. It does not use a full-table rewrite. Keep the
backup and audit receipts until independent reconciliation is complete. During a
paused migration, score publication waits; dashboard summaries remain readable.

## Safe operations

```bash
# Inventory only:
python -m src.warehouse --target hosted

# Apply missing business migrations and backfill:
python -m src.warehouse --target hosted --apply

# Regenerate the complete ER diagram from the actual database:
python -m src.warehouse --target hosted --write-erd
```

Use `--target local-compose` for the Docker database. `src/warehouse.py` owns these operations; `src/db.py` provides lazy connections. Store modules own their evidence tables.

Keep applied migrations and their ledgers: writers verify their checksums. Add a new migration for a schema change. Replaying the same evidence must not create conflicting duplicates; failed writes roll back. Earlier scans and scored collections may remain necessary even when a newer run exists.

Website connections are read-only. Supabase RLS is enabled for project tables without exposing anonymous browser policies; visitors use Dash rather than direct database credentials. Do not remove Supabase-managed schemas.

Database size is not egress. Egress means bytes sent out of Supabase. Compact SQL projections and shared caching control repeated transfer; deleting history cannot refund previously transferred bytes. See [PROBLEM.md](../PROBLEM.md).
