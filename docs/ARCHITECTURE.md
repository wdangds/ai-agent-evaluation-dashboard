# Implemented architecture

The platform maintains two related outputs: dataset profiling and model evaluation. Profiling describes a source; it does not approve a benchmark or score a model.

PostgreSQL separates normalized business relationships in `core` from immutable
pipeline evidence in `public`. Capabilities and licenses use junction tables;
profile observations have scalar measurements. Database triggers maintain the
relationships during existing publications. The dashboard reads authoritative
business metadata from `core`; audit/profile/scoring evidence retains its
bounded projections. Review-only publications invalidate the shared cache. See the
[database design and generated ER diagram](DATABASE.md).

```mermaid
flowchart TD
    APIs[Hugging Face Hub and benchmark GitHub APIs] --> RAW[Timestamped raw metadata and pinned source files]
    WEEKLY[Weekly GitHub Actions] --> PREFECT[CPU Prefect flows]
    PREFECT --> APIs
    RAW --> TRANSFORM[Normalization, validation, deduplication and profiling]
    TRANSFORM --> DB[(PostgreSQL: Docker locally / Supabase hosted)]
    RAW --> FREEZE[Reviewed, frozen shared inference inputs and local answer keys]
    FREEZE --> UPLOAD[Manual upload and Slurm submission on UVA]
    UPLOAD --> GPU[Pinned weights cached on HPC; resumable inference journals]
    GPU --> RETURN[Manual private result archive return]
    RETURN --> SCORE[Integrity checks and local deterministic scoring]
    SCORE --> LOAD[CPU Prefect transactional result import]
    LOAD --> DB
    DB --> CACHE[Compact SQL projections and shared hourly display cache]
    CACHE --> DASH[Dash / Gunicorn on Render]
```

The weekly workflow refreshes model/dataset metadata, reviewed profiling and supported full-file profiling. It retains failures/deferrals and last successful evidence. It does not automatically submit GPU work. HPC model downloading occurs in manually submitted jobs at frozen revisions; browser requests do not download weights. There is no automatic training stage or unattended HPC bridge.

## Relational evidence

Existing additive migrations preserve dataset profile runs, immutable profile versions and run/unit links; discovery runs and artifact versions; full-profile metadata and file outcomes; and evaluation samples, collections, model results and case assessments. Collection/model/case links retain exact revisions, frozen sample identity and scorer/runtime provenance. Original data and raw prediction journals remain outside the web serving process.

The earlier display redesign added no tables. The subsequent normalized metadata
integration uses migrations 013/014, with `core` as the authoritative business
catalog. Display names and comparison panels remain read models over existing
facts. SQL projections exclude complete repeated collection reports and large
file inventories. An hourly shared cache checks compact publication IDs before
refreshing; browser polling and controls reuse delivered snapshots. Supabase
read-only enforcement and last-good fallback remain intact.

## Application modules

- `src/app.py`: application factory, cache wiring, health endpoint and development entry point.
- `src/dashboard/pages.py`: five page layouts.
- `src/dashboard/callbacks.py`: snapshot delivery, navigation, model catalog and retained dataset interactions.
- `src/dashboard/components.py`: shared neutral tables, charts, controls and summary strips.
- `src/dashboard/capabilities.py`: reviewed task/scorer mappings and metric purposes.
- `src/dashboard/analytics.py`: pure integrity checks, deduplication, common panels, scores and coverage.
- `src/dashboard/performance.py`: comparative performance layout, figures and callbacks.
- `src/dashboard/catalog.py`: model profile projection and catalog summaries.
- `src/dashboard/datasets.py` and dataset helper modules: metadata, verified-first catalog, scoped profiling and collection analysis.
- `src/dashboard/documentation.py`: implemented pipeline, methodology and attribution pages.
- `src/dashboard/repository.py`, `src/catalog/coverage.py`: bounded SQL display queries.
- `src/dashboard/cache.py`: shared display caching and real-evidence fallback.

The root `app.py`, Dockerfile and Render Gunicorn targets retain their existing interface. See [DASHBOARD.md](DASHBOARD.md) for deployment and [PERFORMANCE.md](PERFORMANCE.md) for aggregation choices.

## Service boundaries and code organization

The maintained packages are `models`, `catalog`, `datasets`, `evaluation`,
`orchestration` and `dashboard`. [The code map](../src/README.md) is the short
entry point; source modules retain their detailed API documentation.

| Boundary | Owner | Contract |
| --- | --- | --- |
| Database connections | `Database` in `src/db.py` | Resolve secrets lazily; infrastructure never imports Prefect; enforce read-only website transactions |
| Dataset formats and source access | `DatasetRegistry`, `DatasetAdapter`, `DatasetSources` | Explicit schema/scorer/purpose agreement and pinned source access; unknown formats fail before GPU preparation |
| Model inventory | `ModelCohort` | Exact manifest paths, optional ordered selection, unique keys/revisions, safe tokenizer paths and checksums |
| Preparation artifacts | `SuiteWorkspace` | One immutable output tree, shared tokenizer verification and deterministic upload archive |
| Returned results | `ResultCollector` | Verify every binding and case, dispatch legacy versions, preserve incomplete coverage and validate actual denominators |
| CPU profiling | `ProfilePipeline` | Freeze → scan → validate → publish/verify → promote; preview and full scans share this lifecycle |
| Website data | `DashboardRepository`, `SnapshotCache` | Compact read models and last-good evidence; controls do not run pipelines |

Pure normalization, scoring, statistics and analytical transforms remain
functions. Object ownership is used for resources, policies and workflow
lifecycles, rather than wrapping every function in an empty class.

Dataset evidence, readable labels and profile facts were consolidated into
`dashboard/profiles.py`; publisher grouping/analysis lives in `collections.py`
and its presentation in `collection_views.py`. The two content-profiling flow
modules became `orchestration/profiles.py`. Seven unused root compatibility
scripts and the two unused class-demo CSVs were removed. Canonical package CLIs
remain documented in the root README.

## Adding models and datasets

Discovery stays weekly and generic. Evaluation remains a reviewed manual freeze
and UVA submission, followed by the same verified database publication path.

1. Add approved, revision-pinned model manifests to `model_manifests` in an
   evaluation configuration. An optional `model_keys` list selects/reorders a
   cohort. `model_collection` is an optional check against an already completed
   cohort; remove that check when deliberately admitting new reviewed models.
   New models do not have to be previously scored. Keep the parent protocol and
   tokenizer/runtime requirements explicit.
2. Add dataset specifications with unique keys, pinned repositories/revisions,
   reviewed `purpose` and `metric`, an `adapter`, and a `source` access descriptor.
   `reviewed_bundle` sources reference reviewed bundle units;
   `cached_huggingface` sources declare local pinned content, card and metadata
   paths. These inputs are fetched/cached during source review, not by a GPU job.
3. Reuse a registered adapter for repositories with the same reviewed schema.
   A genuinely new format needs a reviewed `DatasetAdapter.normalize()`
   implementation registered with `DatasetRegistry`; the preparation functions
   accept that registry explicitly. New scoring semantics also require a
   versioned scorer and reviewed task mapping. Discovery tags do not establish
   task validity. Chat templates and immutable pins remain necessary input
   specifications, not manually duplicated dataset submission templates.
4. Set `examples_per_dataset` for a pilot and `chunk_size` for the full extension.
   Full reuse requires a matching pilot source, model cohort and generation
   protocol. A changed cohort needs a new shared pilot; old outcomes are not
   silently assigned to new checkpoints. Bounded chunks, archive limits and
   Slurm concurrency safeguards intentionally remain in force. Preparation checks
   the model count against the return-member budget: oversized pilots fail early
   with an allowable sample size; full chunks shrink to fit larger cohorts.

Use a new output directory for each freeze; existing frozen trees are never
overwritten:

```bash
# In the pinned CPU preparation environment, after source/model review:
.venv-evaluation/bin/python -m src.evaluation.suite_prepare \
  --config config/evaluation_suite.json --output data/processed/evaluation/new-cohort/pilot
.venv-evaluation/bin/python -m src.evaluation.full_suite_prepare \
  --config config/evaluation_full_suite.json --output data/processed/evaluation/new-cohort/full

# On UVA, inside the corresponding new uploaded bundle after setup:
bash scripts/hpc/submit_suite.sh DATASET_KEY --test-only
bash scripts/hpc/submit_suite.sh DATASET_KEY
# Full extension: one bounded resumable wave at a time.
bash scripts/hpc/submit_full_suite.sh DATASET_KEY --limit-tasks 100

# Locally, after downloading stopped jobs' archives and checksums:
.venv/bin/python -m src.evaluation.service \
  --prepared data/processed/evaluation/new-cohort/pilot --returns PATH_TO_RETURNS
# Feed each resulting bundle into the existing publication CLI/Prefect flow.
.venv/bin/python -m src.evaluation.result_pipeline \
  --target hosted --bundle PATH_TO_VALIDATED_BUNDLE
```

For a new full preparation, set its configuration's `pilot_prepared` to the new
pilot output first. For full collection, additionally pass `--pilot-prepared`
and `--pilot-returns` to the service. The transport root directory names retain
their old spellings for compatibility; they no longer impose dataset/model counts.

Generic full-file profiling now uses
`python -m src.orchestration.profiles full`; bounded previews use `profiles preview`.
The weekly workflow calls the same full-profile service. Publication precedes
latest-complete pointer promotion, so failures preserve the last successful run.

For new pinned Hugging Face sources, coverage reads the source identity from the
verified collection and checks its revision-pinned URL prefix. Python repository
name rules are unnecessary. The BFCL GitHub identity remains explicitly reviewed
to avoid equating a mirror with the authoritative release. Dataset capabilities
come from reviewed configuration or imported, protocol-verified measurements.

## Version compatibility and validation

New suites use v3 manifests with explicit dataset/model inventories. New result
designs use their frozen category counts, rather than assuming ten models, five
datasets or 500 cases. Legacy v1/v2 designs retain their original validation.
`ResultCollector` dispatches old suites to the unchanged original collectors.
Do not move or edit scoring-bound files or active experiment artifacts simply to
tidy their paths; their content identities are part of the evidence contract.

The expansion regression exercises 12 models and six synthetic sources through
actual sealing, mock inference journals, strict scoring, idempotent SQL storage,
dynamic Slurm array planning, coverage display and full/pilot reconciliation.
It uses no live APIs, hosted writes, checkpoint weights or GPUs. The existing real
10-model/2,000-case display snapshot is also checked unchanged. These checks do not
replace a real UVA runtime gate for newly admitted architectures or checkpoints.

The completed review passed **274 tests**, Ruff lint/format, Gunicorn configuration,
31 HPC shell syntax checks and a web-only import check without pipeline libraries.
No new schema, dependencies, hosted writes or deployment were required.

Dependency upgrades remain deliberate: Dash's built-in DataTable is deprecated
for a future major release. Its shared table boundary is isolated in dashboard
components, while pinned dependencies continue to pass the current checks. A
future Dash upgrade should replace that component and verify its filtering and
selection contract. Broader aggregation still needs CPU/RAM sized for the number
of returned cases; configurable inventories do not imply unlimited resources.
