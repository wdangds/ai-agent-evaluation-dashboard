# Project documentation

- [PROJECT_CLEANUP.md](PROJECT_CLEANUP.md): completed repository cleanup, web/pipeline dependency split, database maintenance and protected evaluation artifacts.

- [SMALL_MODEL_EVALUATION.md](SMALL_MODEL_EVALUATION.md): seven-model scored expansion from verified GPU exploration, reuse of 600 existing outcomes, date-stable templates and bundled UVA submission.

- [DASHBOARD_EGRESS.md](DASHBOARD_EGRESS.md): measured Supabase egress investigation, compact SQL reads, shared cache, outage recovery and verification.

- [EVALUATION_PREPARATION.md](EVALUATION_PREPARATION.md): completed two-model protocol amendment, deterministic shared 200-example freeze, pinned upstream matcher, synthetic validation and CPU replay commands.
- [MODEL_PIPELINE.md](MODEL_PIPELINE.md): two-model deployment plan, validated smoke evidence bundle, additive model tables, weekly import and original HPC report collection.
- [MODEL_REVIEW.md](MODEL_REVIEW.md): completed metadata review of 758 candidates, family mapping, deferrals, evidence and the 48-model next-stage queue.
- [MODEL_COHORT.md](MODEL_COHORT.md): expanded API discovery, diverse full-study cohort design, and limits of model-count-based validity claims.
- [EVALUATION_PROTOCOL.md](EVALUATION_PROTOCOL.md): v0.1 model/dataset eligibility rules, pilot design, scoring and failure accounting; full eligibility is not yet enforced; discovery now performs only a preliminary metadata screen.
- [ROADMAP.md](ROADMAP.md): folder audit, completed cleanup, ordered implementation checklist and acceptance criteria.
- [ARCHITECTURE.md](ARCHITECTURE.md): proposed API -> storage -> profiling/HPC -> dashboard flow, database extensions and hosting decisions.
- [HPC.md](HPC.md): UVA public allocation/GPU findings and provisional model sizing.
- [PREFLIGHT.md](PREFLIGHT.md): step-by-step container, template and single-GPU development checks before scored evaluation.
- [DATASET_NEXT_STEPS.md](DATASET_NEXT_STEPS.md): CPU-side source review, BFCL profiling, evaluator checks and the first database path while GPU jobs queue.
- [DATASET_PIPELINE.md](DATASET_PIPELINE.md): implemented multi-dataset CLI, measurements, validation gates, PostgreSQL replay and weekly workflow setup.
- [DATASET_PROFILE_REPORT.md](DATASET_PROFILE_REPORT.md): generated statistical report from the pinned bundle's full selected-file scans.
- [DASHBOARD.md](DASHBOARD.md): local Dash startup, read-only PostgreSQL views, filtering and deployment boundaries; site downloads are disabled.
- [ORCHESTRATION.md](ORCHESTRATION.md): verified Supabase publication, complete Prefect Cloud refresh, private configuration and weekly GitHub activation steps.
- [DATABASE.md](DATABASE.md): normalized business entities, capability/license junctions, retained audit evidence and reporting SQL.
- [database_schema.dbml](database_schema.dbml): generated from actual hosted PostgreSQL constraints, grouped into business data, pipeline evidence and migration control. No public schema site has been deployed.

Implementation schemas live in `src/db.py`, the dataset profile/preview stores,
`src/catalog/store.py`, `src/warehouse.py`, and the evaluation model/result stores. Migrations 001–014
cover profiling, deployment evidence, scored results, discovery and content
profiles, compact quality audit publications and the normalized business catalog with RLS. Evaluation submission and return collection are
implemented; submitting and monitoring UVA jobs remains manual.

Generated profile tables and data sheets now accompany the dataset bundle run. Keep metadata-only sources separate from computed content findings.

- [Automatic full dataset-file profiling](DATASET_FULL_PROFILES.md): weekly full manifests, streaming statistics, revision reuse and explicit incomplete coverage.
- [Catalog-wide dataset previews](DATASET_PREVIEWS.md): optional bounded CPU diagnostics and historical sample evidence.
- [Broader CPU dataset quality audit](DATASET_QUALITY.md): whole-file schema/reference checks, byte mirrors, exact/split overlap, lexical near-duplicates and weekly resumable coverage.

- [Five datasets × ten checkpoints](FIVE_DATASET_EVALUATION.md): one private upload, five resumable UVA job arrays and the existing score publication flow.

- [Full eligible dataset evaluation](FULL_DATASET_EVALUATION.md): reuse the submitted pilot,
  evaluate the remaining records in resumable chunks, and combine verified returns.

- [Dashboard redesign and validation](DASHBOARD_REDESIGN.md): five-tab structure, task mappings,
  common-panel score rules, changed files and verification results.
