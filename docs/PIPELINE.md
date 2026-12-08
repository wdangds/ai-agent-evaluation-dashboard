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

`.github/workflows/dataset-profiles.yml` runs each Sunday at **8:17 p.m. America/New_York (Eastern time)**, automatically following daylight saving time. The 17-minute offset avoids the busier start of the hour for GitHub scheduled jobs. GitHub provides the schedule; Prefect records stages, retries and outcomes. Do not add a second schedule for the same work.

The workflow refreshes discovery, the reviewed profiling bundle, model smoke evidence, supported full-file profiles, broader quality checks and the database-wide report. It does not submit UVA jobs or download every model's weights.

Install `requirements-pipeline.txt`. From the repository root:

```bash
python -m src.orchestration.catalog_flow --target hosted
python -m src.orchestration.dataset_flow --target hosted
python -m src.orchestration.model_flow --target hosted
python -m src.orchestration.profiles full --target hosted
python -m src.orchestration.profiles report --target hosted
```

These are separate manual entry points, not a replacement schedule. The weekly workflow supplies its quality stage with the sealed full-profile report:

```bash
python -m src.orchestration.profiles quality \
  --profiles PATH_TO_FULL_PROFILE_RUN/report.json --target hosted
```

For any configured reviewed source bundle, `python -m src.datasets.pipeline --bundle PATH.json --offline` replays hash-checked cached files without source requests. Omit `--offline` for downloads and omit `--bundle` to use the project registry. Caching applies to every declared artifact, including optional answer files. The Prefect flows also support saved-report replay; use their `--help` before a targeted retry. A replay should not launch unrelated scans.

## Credentials and manual runs

Store the PostgreSQL Session pooler URI in private `.env.hosted` as `DATASET_DATABASE_URL`, with TLS enabled. A Supabase API key is not a database password. GitHub and Render each need their own private environment settings.

GitHub secrets are `DATASET_DATABASE_URL` and, for Cloud monitoring, `PREFECT_API_URL` / `PREFECT_API_KEY`. Without Cloud credentials, Prefect can use a temporary local API. Do not put secret values in task parameters, code or chat.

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

Quality scans allow 2 GiB per file, 16 GiB of downloads per run, 20 minutes per file and 90 minutes per run, with a 4 GiB disk-index bound. Completed files resume when capacity budgets increase; changes to check logic or near-match policy create a fresh checkpoint namespace. New counters require a new audit; old published reports and model scores stay immutable. Gated/private sources and unresolved access reviews are still deferred.

Dataset versions and file profiles are different units. Do not sum repeat scans, pool file p95 values, or treat training-reference data as held-out benchmarks. Near-duplicate checks are lexical and bounded, not proof of semantic equivalence or complete contamination detection.

All sources use shared provider, schema, storage and reporting paths. The original reviewed profiles retain their checks through configured message schemas and answer joins. Supported GitHub subtrees and Hugging Face repositories both use automatic manifests for full scans. New declarations do not retroactively alter old profiles or scores. Capabilities/categories come from `config/dataset_taxonomy.json`; metadata classification does not grant evaluation approval.

## Outputs and recovery

Local reports/checkpoints are under `data/processed/dataset_profiles/`, `dataset_full_profiles/`, `dataset_quality/` and `dataset_reports/`. The report contains completeness, measurements, missing-value reasons and scan findings. Generate it with `python -m src.datasets.reporting --target hosted`.

A failed file rolls back its incomplete measurements. A failed publication does not advance the latest-complete pointer. Earlier successful exact-version evidence remains available. Keep checkpoints so subsequent runs can reuse verified work.

Detailed Markdown exports are generated artifacts, not maintained guides. Optional `--publish-docs` and metadata-review `--publish-report` copies go to ignored `docs/generated/`. Historical documentation is backed up under ignored `data/processed/documentation_archive/`.
