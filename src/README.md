# Pipeline code

Use `python -m src.<package>.<module>` from the repository root.

| Module | Responsibility |
|---|---|
| `datasets.discovery` | Hugging Face candidate metadata -> timestamped raw snapshot and CSV |
| `datasets.transform` | Snapshot -> normalized relational records; pure `normalize_snapshot()` for tests |
| `datasets.load` | Transactional PostgreSQL loading; retains history and review status |
| `datasets.enrich` | Revision-pinned cards and metadata; failures exit unsuccessfully |
| `datasets.registry` | Export/apply human reviews and resolve canonical benchmarks |
| `datasets.pipeline` | Orchestrate the complete pinned source bundle, metadata checks, profiling, reports and optional database loading |
| `datasets.artifacts` | Bounded HTTP downloads, retry/backoff, evidence hashes and offline cache replay |
| `datasets.profiling` | Streaming JSON/JSONL adapters, row checks, length/schema/reference/duplicate statistics |
| `datasets.profile_store` | Explicit additive migration, immutable profile versions and transactional run/profile loading |
| `datasets.profile_database` | Load a saved whole-bundle report, route a host connection to local Compose and verify persisted profile links |
| `datasets.hosted_database` | Private Supabase/Neon connection, additive Supabase RLS migration, saved-bundle publication and read-only verification |
| `orchestration.dataset_flow` | Prefect tasks for bundle checks, extraction/profiling, database replay/retries and latest-complete publication |
| `evaluation.prepare` | CPU-only model/source review, shared-tokenizer context checks and immutable evaluation freeze |
| `evaluation.sampling` | Deterministic cross-model pool, exact duplicate handling and category-balanced selection |
| `evaluation.adapter` | Versioned prompted JSON interface and strict response parsing; no tool execution |
| `evaluation.bfcl_scorer` | Hash-checked unmodified upstream Python matcher with explicit import wiring and project abstention rule |
| `evaluation.validate_scorer` | Synthetic scorer/adapter validation before sample freeze |
| `evaluation.frozen_bundle` | Atomic immutable artifacts and independent checksum/ID/quota verification |
| `evaluation.execution_bundle` | Private reproducible HPC transfer archive; no gold, credentials or weights |
| `evaluation.hermes_extension` | Admit the completed Hermes smoke checkpoint on the exact existing sample, without altering prior jobs |
| `evaluation.checkpoints` | Exclusive writers, atomic per-item journals and bounded resume attempts |
| `evaluation.scored_runner` | Frozen execution validation, CPU runtime gate and resumable model orchestration |
| `evaluation.gpu_backend` | Lazy pinned GPU inference, template/weight/runtime checks and budget outcomes |
| `evaluation.score_results` | Local gold join, pinned scoring and explicit incomplete coverage |
| `evaluation.collection` | Verify returned archives and reconcile the full three-model cohort |
| `evaluation.result_store` | Transactional scored sample/collection/model/case storage with fixed-denominator validation |
| `evaluation.result_pipeline` | Private local/hosted database publication and empty-schema preparation |
| `orchestration.evaluation_flow` | CPU collection/scoring, database retry and complete-pointer promotion; no GPU waiting |
| `evaluation.model_bundle` | Validate the two-model deployment plan and collect pinned smoke evidence |
| `evaluation.model_store` | Immutable model versions/bundles, atomic import and Supabase RLS checks |
| `evaluation.model_pipeline` | CPU-only bundled evidence import into local PostgreSQL or Supabase |
| `orchestration.model_flow` | Independent Prefect model evidence import; no GPU queue waiting |
| `orchestration.github_setup` | Configure encrypted repository secrets using stdin, without logging credentials |
| `models.discovery` | Multi-query metadata catalog, preliminary screen, query provenance and revision registry; full evaluation approval remains pending |
| `catalog.discovery`, `catalog.pipeline`, `catalog.store` | Bounded weekly model/dataset metadata, immutable snapshots and transactional PostgreSQL publication |
| `catalog.coverage`, `dashboard.catalog` | Read-only exact-revision scored coverage, profiling markers, metadata history and searchable tables |
| `dashboard.performance` | Empty/populated scatter and task heatmap views, count-weighted accuracy, comparable ranks and click details |
| `orchestration.catalog_flow` | Independent Prefect metadata refresh and publication retries; no UVA queue access |
| `models.exploration` | Bounded pinned small-model shortlist, tokenizer/config checks and reproducible UVA transfer bundle |
| `evaluation.exploration` | CPU runtime gate and resumable synthetic GPU checks for the exploration cohort |
| `models.evidence` | Cache public cards/configs/file inventories at pinned SHAs; optional shortlist license texts |
| `models.lineage` | Fetch missing declared parent metadata; preserve inaccessible references |
| `models.review` | Family graph, artifact/cohort triage, evidence exports and balanced review queue |
| `models.download` | Resolve immutable SHA, inspect/download snapshot, write provenance manifest |
| `db` | Shared seven-table schema, URL normalization and explicit connection setup |
| `config` | Shared repository paths |
| `app` | Dash layout, interactive callbacks, filtered CSV export and Gunicorn `server` entry point |
| `dashboard.data` | Lazy read-only database connection and coherent latest-complete bundle queries |
| `dashboard.views` | Dataset comparisons, provenance, pipeline evidence and measurement definitions |
| `assets/dashboard.css` | Responsive dashboard styling |

The root `app.py` re-exports `src.app.server` for Render/Gunicorn; application code and assets remain in `src`. Top-level scripts with the old names are compatibility wrappers. Keep business logic in the packages. Imports must not connect to a database, invoke an API, create directories, or change schema.

Keep raw observations immutable and derived outputs reproducible. Human review edits are an exception: preserve/back them up and eventually move decisions into a durable review-history table. `create_all()` creates missing tables but does not migrate existing schemas. Use the loader rather than the exploratory notebook's table replacement cells for recurring ingestion.

See the root README for commands and `docs/ROADMAP.md` for work that is not yet implemented.
