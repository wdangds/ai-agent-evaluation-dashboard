# Pipeline: from source data to the dashboard

There are two paths. The **CPU path** discovers and describes data automatically. The **GPU path** evaluates selected models manually on UVA, then uses the same database publication step.

```mermaid
flowchart LR
    A[Hugging Face and GitHub] --> B[Discover and review]
    B --> C[Profile datasets and check quality]
    C --> D[(PostgreSQL)]
    B --> E[Freeze evaluation inputs]
    E --> F[Manual UVA jobs]
    F --> G[Download, verify and score]
    G --> D
    D --> H[Shared cache]
    H --> I[Dash on Render]
```

## Weekly CPU refresh

`.github/workflows/dataset-profiles.yml` runs each Monday at **07:17 UTC**. GitHub provides the schedule; Prefect records stages, retries and outcomes. Do not add a second schedule for the same work.

The workflow refreshes discovery, the reviewed profiling bundle, model smoke evidence, supported full-file profiles, broader quality checks and the database-wide report. It does not submit UVA jobs or download every model's weights.

For an audit continuation, manually run **dataset profiles** with `audit_only=true`
and `report_only=false`. It reuses the latest retained full-profile artifact and
quality checkpoints, skipping discovery and source profiling. If that artifact has
expired, run the normal workflow first. `report_only=true` only refreshes the report.

Install `requirements-pipeline.txt`. From the repository root:

```bash
python -m src.orchestration.catalog_flow --target hosted
python -m src.datasets.pipeline --scope reviewed --target hosted
python -m src.orchestration.model_flow --target hosted
python -m src.datasets.pipeline --scope catalog --target hosted
python -m src.orchestration.profiles report --target hosted
```

These are separate manual entry points, not a replacement schedule. The weekly workflow supplies its quality stage with the sealed full-profile report:

```bash
python -m src.orchestration.profiles quality \
  --profiles PATH_TO_FULL_PROFILE_RUN/report.json --target hosted
```

`src.datasets.pipeline` is the main profiling entry point. `config/dataset_bundle.json` declares **catalog** as its default scope: each run freezes every retained dataset version from discovery, including future weekly additions. Its `source_overrides` contain optional reviewed provider/schema/file/reference declarations; that list does not limit catalog membership. Each full run writes `resolved_bundle.json` with the expanded inventory and configuration hash. Reviewed file policies attach only to their exact pinned versions; discovery never approves scoring.

```bash
# All retained datasets: automatic full supported-file scans and database publication.
python -m src.datasets.pipeline --scope catalog --target hosted

# Profile a saved catalog snapshot/input.json locally, with no database publication.
python -m src.datasets.pipeline --scope catalog --snapshot PATH/input.json --target none

# Replay a full catalog report without source requests or rescanning.
python -m src.datasets.pipeline --scope catalog --offline --report PATH/report.json --target none

# Recompute the optional reviewed selected-file checks from cached raw files.
python -m src.datasets.pipeline --scope reviewed --offline
```

Catalog offline mode uses `--report` or the local full-profile `latest_complete.json` pointer and replays its frozen inventory; it cannot discover new upstream versions or recompute files that are not retained. If no saved catalog report is available, it stops with instructions rather than silently falling back to three datasets. Replay preserves the previous latest-complete pointer. Reviewed offline mode requires cached metadata, license evidence, selected files and optional answer files. Omit `--offline` to permit source requests. Catalog access/resource/format deferrals remain explicit outcomes.

The older `src.orchestration.dataset_flow` (reviewed files) and `src.orchestration.profiles full` commands remain compatible, but the weekly workflow uses the explicit scopes above. Custom legacy bundles with a `sources` list remain readable; they default to reviewed scope. Frozen experiments and their source/answer identities are unchanged.

## Credentials and manual runs

Store the PostgreSQL Session pooler URI in private `.env.hosted` as `DATASET_DATABASE_URL`, with TLS enabled. A Supabase API key is not a database password. GitHub and Render each need their own private environment settings.

GitHub secrets are `DATASET_DATABASE_URL` and, for Cloud monitoring, `PREFECT_API_URL` / `PREFECT_API_KEY`. Each GitHub job checks Cloud access before starting its flow. If credentials are missing or the workspace check fails, the flow runs with a temporary Prefect API on the runner and still uses the configured database. Check GitHub Actions logs for the selected backend. Do not put secret values in task parameters, code or chat.

```bash
# All weekly CPU jobs:
gh workflow run dataset-profiles.yml --repo wdangds/ai-agent-evaluation-dashboard

# Report only, without rescanning sources:
gh workflow run dataset-profiles.yml \
  --repo wdangds/ai-agent-evaluation-dashboard -f report_only=true
```

## What the measurements mean

| Measurement or state | Meaning |
| --- | --- |
| Rows scanned | Rows actually parsed in the stated file/scope; not necessarily unique questions |
| Input-token p95 | The 95th percentile of recognized input lengths for that profile |
| Repeated-input rate | Repeated recognized inputs divided by that profile's stated denominator |
| Full / selected file / sample / partial | Different coverage scopes; compare like with like |
| Schema/reference checks | Structural compatibility and supported reference checks; not proof that every answer is correct |
| Mirror / exact / near overlap | Matching file bytes, normalized requests, or similar requests; these are different claims |
| Missing measurement | Unknown, unsupported, inaccessible, unattempted or limited; never silently zero |

Audit coverage, findings and check applicability are separate dashboard views. **Scope completed** means all recorded audit files were inspected, including files with findings; it is not a quality pass. Basic parsing, record-shape and normalized whole-record duplicate checks run independently of evaluation eligibility. Task checks require recognized conversation/tool/reference representations. Natural-language answers do not need tool-call validation. Unsupported representations and resource limits stay separate from detected data problems; older missing counters stay unavailable.

Quality scans allow 2 GiB per file, 16 GiB of downloads per run and 90 minutes per run, with a 4 GiB disk-index bound. Pending datasets take one file per round, with a soft two-minute allowance per dataset per run, checked between files. A file already started keeps its 20-minute file limit so large files can finish. Previously unvisited datasets take priority on continuation. Interrupted files roll back and retry whole; completed files resume. Scheduling/capacity changes reuse the same checkpoints; changes to check logic or near-match policy create a fresh namespace. Gated/private sources and unresolved access reviews stay deferred.

The coverage chart separates the latest audit from the best earlier recorded scope
for each exact dataset version. Earlier scopes retain their date and method when
known; their findings are never pooled with current-method results. The bounded
history is assembled once during publication, with no extra dashboard history query.

Dataset versions and file profiles are different units. Do not sum repeat scans, pool file p95 values, or treat training-reference data as held-out benchmarks. Near-duplicate checks are lexical and bounded, not proof of semantic equivalence or complete contamination detection.

All sources use shared provider, schema, storage and reporting paths. The original reviewed profiles retain their checks through configured message schemas and answer joins. Supported GitHub subtrees and Hugging Face repositories both use automatic manifests for full scans. New declarations do not retroactively alter old profiles or scores. Capabilities/categories come from `config/dataset_taxonomy.json`; metadata classification does not grant evaluation approval.

## Outputs and recovery

Local reports/checkpoints are under `data/processed/dataset_profiles/`, `dataset_full_profiles/`, `dataset_quality/` and `dataset_reports/`. The report contains completeness, measurements, missing-value reasons and scan findings. Generate it with `python -m src.datasets.reporting --target hosted`.

A failed file rolls back its incomplete measurements. A failed publication does not advance the latest-complete pointer. Earlier successful exact-version evidence remains available. Keep checkpoints so subsequent runs can reuse verified work.

Detailed Markdown exports are generated artifacts, not maintained guides. Optional `--publish-docs` and metadata-review `--publish-report` copies go to ignored `docs/generated/`. Historical documentation is backed up under ignored `data/processed/documentation_archive/`.
