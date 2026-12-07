# Offline project regression checks

Run `python -m pytest -q` from the repository root after installing `requirements.txt`.

`test_transforms.py` exercises the real dataset normalization function against the synthetic `data/sample/benchmark_snapshot.json`: duplicate IDs, tag deduplication, old-field compatibility, empty input, deterministic replay, and preserved timestamps/revisions.

`test_validation.py` checks the PostgreSQL schema's foreign keys, URL/SSL preservation, side-effect-free database-module imports, preserved review edits, and repeatable registry upserts with the correct benchmark display name and verification state. Registry transaction tests use SQLite for the portable subset of tables, not as a substitute for testing PostgreSQL JSONB or the full loader.

`test_model_discovery.py` checks multi-query deduplication/provenance, zero-download candidates, missing metadata, size/access screening, partial-query failures, revision-history replay and preservation of the last complete catalog.

`test_model_review.py` checks lineage/architecture separation, missing and cyclic parents, mixed families, adapters/MoE/quantization evidence, template inheritance, context limits, thinking-only warnings, override hashes and review-queue caps.

`test_dashboard.py` checks latest-complete bundle isolation, failed-attempt visibility, read-only queries, missing-link/database states, reference semantics, unknown token values, filtering and actual Dash callback HTTP responses (including CSV export). These tests use SQLite; the local PostgreSQL dashboard connection has also been checked separately.

`test_hosted_database.py` checks provider routing, credential/SSL preservation, TLS defaults, rejection of API keys/local or misleading hosts, private configuration precedence and transaction-level read-only settings. `test_orchestration.py` checks publication ordering, replay, failure recovery, database error redaction, cache/parameter boundaries and stdin-only GitHub secret handling. Real online Prefect Cloud execution and Supabase publication/replay were also verified separately; these tests do not use real credentials or network access.

Profile pipeline and saved-bundle tests cover replay/rollback, source gates, malformed inputs and cache integrity; see `docs/DATASET_PIPELINE.md`. Hosted automation and official model scoring still need integration checks. Unused class-template CSVs have been removed.

`test_model_pipeline.py` covers cohort pins, bad report rejection, evidence provenance, duplicate reports, transactional/idempotent replay, retained original reports and actual model dashboard callbacks. It does not require a GPU or score the synthetic smoke tasks.

`test_evaluation_preparation.py` checks synthetic scoring cases, strict output parsing, deterministic shared selection, context exclusions, deduplication/quotas, gold separation, immutable artifact replay/tampering, failed-pointer preservation and upstream source integrity. It runs offline without Transformers, weights or GPU access.

`test_scored_evaluation.py` uses synthetic inputs/results to check reproducible private archives, no-gold export, path/hash checks, resume without outcome retries, bounded infrastructure retries, interrupted attempts, writer locks, runtime/request bindings, fixed scoring denominators, missing coverage, shell submission and container-only Python paths. Mocked generation checks EOS-at-cap and deadline classification. These tests do not establish actual CUDA compatibility or model quality; those require the UVA run described in `docs/SCORED_EVALUATION.md`.

Hermes extension tests also verify original execution compatibility, preservation of the parent manifest/IDs, unchanged generation bindings, context failure without reselection, single-model submission defaults and single-model score coverage without declaring a completed comparison.

`test_result_collection.py` uses synthetic three-model journals in temporary directories/databases. It covers shared 600-case reconciliation, explicit missing coverage, runtime compatibility, bounded safe archive extraction, duplicate snapshot rejection, fixed scoring denominators, atomic/idempotent loading, finalized-output preservation, complete-over-partial selection, pointer ordering and secret redaction. No synthetic result is published to the hosted database.

`test_model_exploration.py` checks the configured model bound (currently ten), family/size caps, revision and reasoning-mode requirements, explicit adapter deferral, reproducible no-weight archives, key-list tampering, eight-task defaults, optional scheduler dependencies, container-only Python paths, completed-report reuse and bounded infrastructure attempts. Actual new GPU compatibility remains to be checked on UVA.

`test_catalog.py` covers bounded metadata discovery, version history and replay, partial refresh isolation, safe publication failures, exact model/dataset revision coverage, zero-accuracy completed runs, missing-evidence states, mirror separation and real dashboard callbacks. Synthetic scored fixtures remain local to temporary test databases.

`test_performance.py` covers truthful analytical placeholders and populated future-result views: weighted task accuracy, zero scores, complete denominators, Wilson error bars, sample/protocol-separated tied ranks, missing heatmap cells, stale/invalid clicks, metadata details and real Dash selector/graph callbacks. Fixtures are synthetic and local; no example scores are published.

`test_architecture.py` exercises a 12-model, six-source cohort through real sealing, synthetic inference journals, strict collection, idempotent SQL publication, coverage display, dynamic Slurm array sizing and full/pilot union. It also enforces the infrastructure/orchestration import boundary. No GPU, live API or hosted database is used.

Historical review/count and original-score regressions use `tests/fixtures/dashboard_reviewed_2026_12_07.json.gz`. This fixed public evidence fixture preserves their original cohort; the production fallback in `data/sample/dashboard_snapshot.json.gz` can refresh with weekly discoveries and newly imported evaluations.
