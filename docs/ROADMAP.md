# Project audit and next-step checklist

Audit date: December 3, 2026. This audit inspected code, tracked/untracked files, generated local metadata, the notebook, configuration, and CI. It did not connect to the configured database or UVA account. Counts below describe the original local files only. A subsequent expanded model collection returned 1,806 repositories, including 758 preliminary metadata matches; see [MODEL_COHORT.md](MODEL_COHORT.md) for current results and remaining review requirements.

## What already exists

| Area | Evidence | Status / limitation |
|---|---|---|
| Model discovery | `src/models/discovery.py`; 13 records in local `known_hf_models.json` | Works as a discovery prototype; no agent or size restriction; identity is model ID rather than revision |
| Model downloads | `src/models/download.py`; tiny-gpt2 manifest | SHA resolution, dry-run and storage paths implemented; downloader is not an evaluator |
| Dataset discovery | `src/datasets/discovery.py`; local CSV with 299 candidates | Broad benchmark/agent/tool searches; every record unreviewed; irrelevant candidates included |
| Relational transformation | `src/datasets/transform.py`; four generated JSON tables | 299 sources, 299 snapshots, 1,172 tags, 4,194 source/tag links |
| PostgreSQL ingestion | `src/datasets/load.py` | Transaction/upserts implemented; live database state not verified |
| Card enrichment | `src/datasets/enrich.py` | Revision-pinned cards, metadata, raw record cache, current detail upsert; no dataset-row statistics |
| Canonical registry | `src/datasets/registry.py` | Manual CSV review -> benchmark identity; runtime/preservation bugs corrected in this cleanup |
| Schema documentation | `docs/database_schema.dbml` | Documents current seven tables; no model/profile/evaluation tables yet |
| Docker | `compose.yaml`, `Dockerfile` | PostgreSQL service exists; app startup and readiness configuration corrected; deployment unverified |
| CI | `.github/workflows/tests.yml` | Push/PR tests; no weekly ingestion or HPC workflow |
| Tests | `tests/` | Class examples replaced with project regression checks |
| Dash | `src/app.py` | Project landing page only; database queries, callbacks and analytical views absent |
| Notebook | `notebooks/10_23_2026.ipynb` | Useful exploration; table replacement cells unsuitable for production updates |

## Completed in this cleanup

- [x] Separate dataset and model code into packages; retain original command entry points.
- [x] Centralize project paths and all seven SQLAlchemy table definitions.
- [x] Remove database connections, reflection, DDL, and directory creation from pipeline imports.
- [x] Fix benchmark primary-key mismatch, review-file extension, lost review edits, display-name parsing, and verification-status assignment.
- [x] Write `verification_status` correctly; accept the old misspelling when transforming existing snapshots.
- [x] Raise on duplicate dataset IDs rather than relying on assertions that optimized Python can disable.
- [x] Make enrichment failures produce a failed process instead of an apparent successful run.
- [x] Align Docker and CI on Python 3.12; start Gunicorn; exclude secrets/weights/raw data from the image; add database readiness checks.
- [x] Replace unrelated environment placeholders and document host/container connection differences.
- [x] Replace template documentation and tests with project-specific material.

Validation: 11 offline tests passed; Ruff lint/format, Compose configuration validation, legacy CLI help commands, and a Dash HTTP 200 smoke check passed. Full Docker build/runtime, PostgreSQL ingestion, live API behavior, hosted deployment, and HPC jobs remain unverified.

## 1. Fix the research scope and evaluation protocol

Initial definitions are recorded in [EVALUATION_PROTOCOL.md](EVALUATION_PROTOCOL.md) and `config/evaluation_policy.json`. The rules are accepted; discovery now performs a preliminary metadata screen only. Full eligibility and pilot source/model/commit bindings remain pending. See [model cohort expansion](MODEL_COHORT.md).

- [x] Define the taxonomy: single function calls, multiple/parallel calls, multi-turn tool use, planning/task completion, and environment-based agents. Record inclusion and exclusion reasons.
- [x] Define a provisional 0.5–8B total-parameter main cohort; unknown size becomes `needs_review`.
- [ ] Verify cohort eligibility and memory/runtime with enriched metadata and a development GPU smoke job; record architecture, precision and context.
- [ ] Require reviewed evidence of tool/agent suitability (model card, tool template, supported adapter), accessible weights, license compatibility, and immutable model revisions. Do not use popularity as the sole quality criterion.
- [x] Define a pilot design: three model-size strata and a 200-example BFCL subset (50 each across four categories), with pinned prompting/evaluator settings.
- [ ] Bind reviewed model/source/evaluator revisions and freeze the shared example manifest before the scored pilot.
- [x] Define baseline-first evaluation; any later LoRA/SFT experiment is separately labeled with disjoint training/development/evaluation data.

Acceptance: a versioned protocol records eligibility, model/dataset revisions, splits, prompts/chat templates, seeds, inference settings, time/token limits, metrics, and hardware.

Model metadata review update: [MODEL_REVIEW.md](MODEL_REVIEW.md) records the 758-candidate pass, 500 supported single-family mappings and a 48-model next-stage queue. Runtime/terms approval remains pending.

Current execution update: [PREFLIGHT.md](PREFLIGHT.md) records successful SmolLM2 and Granite synthetic GPU checks; Hermes remains pending. The next independent work is [dataset source review and profiling](DATASET_NEXT_STEPS.md), beginning with the BFCL planning manifest in `config/dataset_pilot_sources.json`. These are development runs and a source-review plan, not completed scored evaluations or approved dataset profiles.

Bundle pipeline update: [DATASET_PIPELINE.md](DATASET_PIPELINE.md) now documents implemented HF/GitHub source extraction, six full selected-file profiles across BFCL/ToolACE/Glaive, token/duplicate/schema checks, offline replay, combined reports and additive PostgreSQL loading. Live extraction and isolated PostgreSQL replay/rollback have passed. A weekly/manual GitHub workflow is prepared but not deployed. [Generated findings](DATASET_PROFILE_REPORT.md) retain training/evaluation distinctions and quality issues; the larger catalog, official scorer, frozen pilot and dashboard remain unfinished.

## 2. Build a broad, reviewed dataset catalog

Dashboard implementation update: [DASHBOARD.md](DASHBOARD.md) documents the working local PostgreSQL-backed Dash explorer: coherent bundle reads, filters, comparison charts, file details, CSV exports, source coverage, run history and methodology. The local dataset view is implemented; scored model results and hosted deployment remain pending. Earlier audit entries above describe the original folder state.

- [ ] Extend discovery terms/tags to function calling, tool use, multi-turn, planning, and task completion; add author-maintained seed sources. Paginate/backfill rather than scanning only the newest 50 matches per term.
- [ ] Retrieve Dataset Viewer split/schema information and revision-pinned files where needed. Separate metadata-only, sampled-content, and fully-profiled coverage.
- [ ] Add a second independent API source: GitHub REST for linked benchmark repositories, code revisions/releases, licenses, and maintenance evidence. Preserve the join to canonical benchmark IDs.
- [ ] Deduplicate mirrors, reformattings, training derivatives, and benchmark versions. Count canonical benchmarks separately from HF repository IDs and splits.
- [ ] Review purpose (`training`, `evaluation`, `both`, `unclear`), modality, languages, task categories, author provenance, license, access, evaluator availability, and execution prerequisites.
- [ ] Persist review decisions with reviewer, timestamp, evidence links, and reason. Keep broad catalog inclusion separate from whether a dataset can run in the common evaluation suite.
- [ ] Add retries/backoff, request timeouts, rate-limit handling, immutable run manifests, raw response storage, and failed-source retry state. Reuse SHA-pinned metadata caches when unchanged.

Suggested starting points to review, not an already-approved suite: [BFCL](https://gorilla.cs.berkeley.edu/leaderboard.html) for function calling; [τ-bench](https://github.com/sierra-research/tau-bench) for tool-agent interactions; [ToolBench](https://github.com/OpenBMB/ToolBench) for tool-learning data. These require separate checks of versions, splits, licensing, dependencies, and evaluation cost. [BrowserGym](https://github.com/ServiceNow/BrowserGym) is an environment framework to investigate later, rather than another interchangeable dataset.

Acceptance: every approved catalog entry has provenance and a documented purpose; every evaluation-suite entry additionally has a reproducible adapter and evaluator.

## 3. Profile and document the datasets themselves

- [ ] Store version/config/split counts, features/types, sizes, language/domain/task coverage, missing fields, malformed rows, and license/documentation completeness.
- [ ] Compute prompt/response character and token length distributions (median, p90/p95, maximum), tool counts, argument/schema complexity, conversation turns, and steps where defined. Record tokenizer/version for token-based measures.
- [ ] Measure exact duplicate rates and train/test overlap with documented normalization. Add near-duplicate checks where affordable; describe limitations rather than treating overlap as definitive contamination proof.
- [ ] Report parseable function-call rate, required-argument validity, answer/evaluator coverage, tool availability, missing gold labels, and inaccessible task environments.
- [ ] Distinguish full scans from samples: report sampling frame, method, seed, sample size, observed count, and uncertainty. Unknown values stay unknown, not zero.
- [ ] Produce a per-dataset data sheet: purpose, collection/construction, provenance, schema, splits, descriptive statistics, evaluator, reproducibility, license, caveats, and intended uses.
- [ ] Write the comparative report: taxonomy and selection flow; canonical dataset counts; distributions and gaps; overlap/quality findings; limitations and reproducibility. Separate publisher-reported from computed statistics.
- [ ] Add meaningful validation checks (Pandera or equivalent): unique IDs, nonnegative counts, valid statuses, FK coverage, valid split accounting, and reconciliation with publisher totals where available.

Acceptance: regenerate dataset profiles and report tables from pinned inputs without manually editing numeric results. Catalog breadth, profiling coverage, and runnable benchmark coverage are reported separately.

## 4. Extend PostgreSQL and choose hosting

- [ ] Add versioned migrations; reconcile any pre-existing schema, including legacy `benchmarks.benchmark` and missing `card_metadata`, before deployment. Back up first; avoid notebook table replacement.
- [ ] Add `pipeline_runs`, API request/artifact manifests, dataset versions/configs/splits, profile measurements, review history, model versions, evaluation jobs/runs, metric definitions/results, and prediction artifact references.
- [ ] Define keys and uniqueness around immutable inputs and the evaluation protocol. Re-running the same task must not create duplicate results; changed model/dataset revisions must remain distinct.
- [ ] Add constraints/indexes and stable read queries/views for the dashboard; use a read-only dashboard connection and separate writer credentials.
- [ ] Provision Neon (recommended for continuity with class) or Supabase; test TLS and provider connection/pooling settings; load a small reproducible batch and verify joins/counts.
- [ ] Store large content, raw responses, predictions, and weights on durable artifact/HPC storage; keep database metadata, aggregates, hashes and artifact locations. Set retention and backup policies.

Acceptance: database survives redeploy, preserves review/history, and passes an actual PostgreSQL replay/idempotency and rollback test.

## 5. Connect UVA HPC and implement evaluation

- [ ] Confirm faculty/course Grouper membership, allocation name, expiry, actual GPU/QoS permissions, storage, and job limits using the account. Public cluster limits do not prove an individual entitlement. See [HPC notes](HPC.md).
- [ ] Create an isolated GPU environment or Apptainer image with pinned inference/evaluation dependencies; keep it separate from the web image.
- [ ] Implement a task adapter and deterministic evaluator for the pilot. Validate function/schema/argument matching; add execution/task-success metrics only when the benchmark supports them. Do not score function calls with plain text similarity.
- [ ] Write a Slurm batch template requesting one GPU, bounded memory/time, allocation and logs. Use a short smoke job before scaling; record CUDA/runtime, GPU, batch size, precision and peak VRAM.
- [ ] Capture per-example outputs and failures, evaluated denominator, latency/throughput under defined conditions, aggregate metrics and confidence intervals where appropriate. Keep official and custom metrics distinct.
- [ ] Import completed artifacts transactionally. Preserve failed/partial/OOM jobs and their coverage; incomplete runs must not replace published completed results.
- [ ] If training is included, add separate Slurm training jobs, training-data provenance, checkpoint manifests, hyperparameters, and paired baseline/fine-tuned evaluation under the same protocol.

Acceptance: one pinned model + dataset + protocol runs on UVA and appears as a reproducible database result with an artifact trail.

## 6. Automate weekly updates

- [ ] First implement a manually triggered pipeline that runs extraction -> validation -> load -> profile -> evaluation queue; record stage status/counts/errors in `pipeline_runs`.
- [ ] Wrap stages in Prefect tasks/flows if orchestration visibility/retries are useful. Choose one weekly scheduler; e.g. GitHub Actions cron + `workflow_dispatch`, with Prefect handling stages. Avoid duplicate schedules.
- [ ] Proposed schedule: Monday 07:17 UTC (`17 7 * * 1`), which is 02:17 EST / 03:17 EDT. Add concurrency control, timeouts, secrets, retries, and durable logs/artifacts; schedules can be delayed.
- [ ] Queue evaluation only for approved new/changed model revision × dataset revision × protocol, plus explicit reruns. Refresh metadata weekly without re-downloading unchanged weights or retraining every model.
- [ ] Select an authorized HPC bridge: an RC-approved worker polling the queue or approved SSH submission. Confirm network/MFA/service-account rules; do not assume a hosted GitHub runner can log into UVA unattended.
- [ ] Separate submission from completion collection so a GitHub runner does not wait through a long Slurm queue. Persist job IDs, claim/lease state, retries, deduplication, timeouts and completion checks.
- [ ] Refresh dashboard queries/cache from completed results, retaining the last good snapshot on failure. Add a freshness indicator and actionable failure notification.

Acceptance: run the workflow twice without duplicate work, simulate a failed source/job, and demonstrate recovery before enabling the weekly cron. No scheduled workflow has been enabled yet.

## 7. Build and deploy the Dash dashboard

- [ ] Dataset explorer: task/language/license filters; reviewed status; canonical identity; data sheet; distributions and quality/coverage details.
- [ ] Model evaluation views: model size/revision, task and dataset split, protocol, quality metrics, hardware-aware speed, sample size, uncertainty and failure counts. Compare only compatible protocols; avoid averaging incompatible metrics into one universal score.
- [ ] Pipeline status: last successful ingestion/profile/evaluation, pending/failed jobs and stale data.
- [ ] Query PostgreSQL through read-only access, parameterized queries, pagination and a short refresh/cache policy. No model loading or training in Dash requests.
- [ ] Deploy to Render with Gunicorn `src.app:server`, `PORT`, hosted database secrets, basic health checks and production error handling. Test data freshness without requiring a web redeploy.
- [ ] Publish live app and schema documentation links; verify the demo after a cold start.

Acceptance: visitors can trace a displayed statistic or score to the dataset/model/protocol revision and see when it last updated.

## 8. Finish the data engineering deliverables

- [ ] Produce the final statistical/documentation report, ER diagram/data dictionary, source/license table, reproducible setup and operating instructions.
- [ ] Include a weekly pipeline demonstration, actual PostgreSQL integration checks, limitations, and evidence of two related API sources.
- [ ] Update the AI-use disclosure and repository license decision; include `Assisted-by:` trailers as required by the class template.

Recommended immediate order: scope/protocol -> reviewed catalog + second source -> dataset profiles -> versioned database -> one HPC evaluation -> weekly automation -> dashboard and final report. Build a small complete path before expanding the evaluation matrix; the catalog can remain much broader than the runnable suite.
