# AI Agent Evaluation Dashboard

A data engineering project with two connected goals:

1. Evaluate moderate-size Hugging Face models on agent tasks and function/tool calling using UVA HPC.
2. Discover, verify, profile, and document datasets for those tasks, including their coverage and limitations.

The Dash dashboard now reads PostgreSQL to show dataset profiles, validation findings, pinned sources, and pipeline history. The model view shows a two-model deployment pilot, pinned checkpoints and development evidence; benchmark scores remain pending. **The [live Render dashboard](https://ai-agent-evaluation-dashboard-dio8.onrender.com/) reads Supabase successfully.** See the [dashboard runbook](docs/DASHBOARD.md).

Read [the eligibility rules and pilot protocol](docs/EVALUATION_PROTOCOL.md) for the initial research design. The rules are accepted; discovery performs a preliminary metadata screen, while full eligibility approval remains pending. See [model cohort expansion](docs/MODEL_COHORT.md) for the full-study design and [the completed candidate review](docs/MODEL_REVIEW.md) for evidence-backed family mapping and the next-stage queue.

The [two-model evaluation preparation](docs/EVALUATION_PREPARATION.md) freezes 200 shared BFCL examples and validates the scorer/adapter on 27 synthetic cases. The [scored evaluation runner](docs/SCORED_EVALUATION.md) packages private prompts without gold, submits both models as a resumable UVA Slurm array, and scores returned results locally. Actual scored GPU inference remains pending.

Hermes subsequently completed its queued GPU smoke check. The [Hermes extension](docs/HERMES_EVALUATION.md) admits it on the exact same frozen 200 IDs, with a separate Hermes-only submission and execution identity. Existing two-model jobs/results are preserved; no scored results have been returned yet.

The [result collection pipeline](docs/RESULT_COLLECTION.md) prepares the next stage while GPU jobs queue: verify both returned archives, reconcile and score the 600-case cohort, load immutable results into PostgreSQL/Supabase, and promote a complete collection through a CPU-only Prefect flow. Empty schema preparation does not publish benchmark scores.

The [small-model exploration scripts](docs/MODEL_EXPLORATION.md) prepare up to ten pinned 0.5–4B candidates across seven broad family groups. Two existing small-model smoke observations are reused; the default UVA array explores eight additional checkpoints on synthetic fixtures. This does not change the queued scored pilot or approve benchmark evaluation automatically.

The [weekly discovery catalog](docs/DISCOVERY_CATALOG.md) refreshes public Hugging Face model/dataset metadata into Supabase. Dashboard coverage is derived from exact-revision imported scored runs, independently of profiling and GPU smoke checks. New revisions remain unevaluated until their manual UVA results are imported.

The [Performance views](docs/PERFORMANCE.md) provide model/dataset scatter plots with point details and a task-specific model × dataset heatmap. Charts remain explicit placeholders until complete scored results arrive; rankings compare selected models within the same dataset, frozen sample and protocol.

See [the audit and ordered checklist](docs/ROADMAP.md), [the target architecture](docs/ARCHITECTURE.md), and [UVA HPC findings](docs/HPC.md).

Current development status: SmolLM2, Granite and Hermes/Mistral 7B have passed synthetic GPU smoke checks on UVA. The historical [two-model evidence pipeline](docs/MODEL_PIPELINE.md) supplies the current database/dashboard development view; Hermes is admitted separately by the extension above. These are infrastructure checks, not benchmark scores. The [dataset bundle pipeline](docs/DATASET_PIPELINE.md) profiles BFCL, ToolACE and Glaive together, retaining metadata-only sources separately. On December 4, 2026, the complete Prefect flow successfully refreshed these profiles and published them to Supabase. See the [orchestration runbook](docs/ORCHESTRATION.md) and [generated statistical report](docs/DATASET_PROFILE_REPORT.md).

## What this project does

The existing pipeline discovers model and dataset repositories on Hugging Face, normalizes dataset metadata into related tables, loads PostgreSQL, enriches dataset cards, and supports human review of benchmark identities. Model weights can be downloaded at a pinned revision.

Dataset discovery is intentionally broader than the final evaluation suite. A repository matching a search term or carrying a Hugging Face benchmark tag is a **candidate**, not proof of agent relevance, quality, or official authorship. A pinned subset now has computed content profiles and a database-backed dataset explorer; scored HPC execution, score ingestion, training and broader catalog coverage remain on the checklist.

## Data sources

| Source | Provides | Access and current status | License |
|---|---|---|---|
| Hugging Face Hub API | Model/dataset IDs, revisions, tags, popularity, dataset cards | Implemented; optional `HF_TOKEN`; pagination via `HfApi` | Each repository/card has its own terms; metadata access does not grant redistribution rights |
| Hugging Face revision-pinned files / Dataset Viewer | Rows, content statistics; optional Viewer schemas | Pinned JSON/JSONL profiling implemented for selected sources; Viewer integration remains planned | Pinned license evidence and access checks govern selected content |
| Benchmark authors' GitHub REST API and pinned files | Code revisions, task definitions, provenance | Implemented for the BFCL profiling bundle, linked to its HF source under one benchmark identity | Repository/data terms and attribution retained in bundle evidence |

The project template requires at least two related sources. Model and dataset endpoints on the same service may not satisfy that requirement: implement the GitHub source and confirm the interpretation with the instructor. Use publisher papers/cards for documentation and reconcile reported counts against locally computed counts.

Model discovery now unions 11 paginated queries capped at 200 results each by default; dataset keyword searches remain capped at 50. Neither is comprehensive. Add explicit search coverage, retry/backoff, raw response retention, and incremental processing before claiming broad coverage. Consult [Hub API documentation](https://huggingface.co/docs/huggingface_hub/en/package_reference/hf_api) and [GitHub rate limits](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api); respect response headers rather than hard-coding one quota.

## How the pipeline works

Current commands, from the repository root:

```bash
python -m src.datasets.discovery         # APIs -> timestamped raw snapshot + candidate CSV
python -m src.datasets.transform         # latest raw snapshot -> four normalized JSON tables
python -m src.datasets.load              # normalized JSON -> PostgreSQL transaction/upserts
python -m src.datasets.enrich --limit 10 # revision-pinned metadata/cards -> raw + database
python -m src.datasets.registry export   # database -> review_queue.csv
# Review the CSV manually: verified/rejected; fill canonical benchmark identity.
python -m src.datasets.registry apply    # reviewed CSV -> canonical registry

python -m src.models.discovery --limit-per-query 200  # broad metadata catalog; no weights
python -m src.models.download --model-id OWNER/MODEL --dry-run

python -m src.datasets.pipeline                     # complete profiling bundle -> reports
python -m src.datasets.pipeline --offline           # hash-verified cached replay
python -m src.datasets.pipeline --init-db --load-db  # additive profile schema + transactional load
```

The raw observation timestamp survives normalization and loading. Replaying the same observation does not create another historical observation. Routine source upserts preserve manual verification status. The review queue lives at `data/processed/benchmarks/review_queue.csv`; back up human edits because processed data is gitignored. A durable review/audit store is planned.

Old `python src/find_new_benchmarks.py` and similar script commands remain available through compatibility entry points. New code should import the modules below.

## Database

PostgreSQL with SQLAlchemy and psycopg 3. The seven legacy metadata tables are defined in [src/db.py](src/db.py). Four additive profiling tables are defined by [migration 001](migrations/001_dataset_profiles.sql) and [profile_store.py](src/datasets/profile_store.py): migration history, pipeline runs, immutable profile versions and run/profile links. See [the schema documentation](docs/database_schema.dbml).

The loader creates missing tables, then loads records transactionally. **`create_all()` does not migrate existing tables.** Back up any existing database and compare it with the schema before using the refactored pipeline. Profile and model evidence migrations are additive and checksum-recorded; scored evaluation job/result tables remain pending. The exploratory notebook uses `to_sql(if_exists="replace")`; use the Python loader for repeatable ingestion.

Current storage uses local PostgreSQL in Docker and hosted PostgreSQL in Supabase. Dash deployment on Render remains pending; Neon is an alternative supported connection provider. Keep weights, full datasets, and large prediction artifacts outside the database. See the hosting notes in [architecture](docs/ARCHITECTURE.md).

## Running this yourself

Use Python 3.12 (matching Docker and CI); the cleanup was also checked locally with Python 3.13. GPU evaluation will need its own compatible HPC environment; it does not belong in the Dash image.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit the local development placeholders in `.env`. Never commit credentials. `DATABASE_URL` is read lazily from the environment or `.env` for database commands. Hugging Face commands use `HF_TOKEN` from the process environment or an existing Hugging Face login.

### Docker

```bash
docker compose up --build
```

The app runs on [localhost:8050](http://localhost:8050). PostgreSQL is reachable from the host at `localhost:5433` by default and from the app container at `db:5432`. Your existing host-port override is retained. PostgreSQL data persists in the `pgdata` volume.

Run pipeline commands inside the container, for example:

```bash
docker compose exec app python -m src.datasets.discovery
docker compose exec app python -m src.datasets.transform
docker compose exec app python -m src.datasets.load
```

Alternatively, start just the database with `docker compose up -d db`, then run modules locally with the host `DATABASE_URL` from `.env.example`.

### Dashboard / Render entry point

The root `app.py` exports the WSGI `server` for Render’s `app:server` setting; the implementation stays in `src/app.py`. Leave Render’s Root Directory empty. See the [exact service and Supabase environment settings](docs/DASHBOARD.md#render-deployment). `render.yaml` is an optional Blueprint for a new service.

```bash
# Mac/host terminal, with the existing Compose database running:
.venv/bin/python -m src.app --local-compose
# Or, with DATABASE_URL already reachable from this process:
python -m src.app
# Read the verified Supabase bundle using private DATASET_DATABASE_URL:
python -m src.app --hosted
# Render/Docker uses:
gunicorn app:server --bind 0.0.0.0:$PORT
```

Open [localhost:8050](http://localhost:8050). The explorer supports dataset/purpose/status filters, charts, profile details and a filtered CSV download. It reads one complete stored bundle and refreshes from PostgreSQL every minute. It never runs profiling, migrations or GPU jobs from web requests. See [startup, database loading and troubleshooting](docs/DASHBOARD.md).

The Docker command starts Gunicorn and honors Render's `PORT`. Supabase database publication and manual Prefect Cloud flow execution are verified. The weekly GitHub workflow is active and its first hosted run passed; Render deployment remains pending. See [ORCHESTRATION.md](docs/ORCHESTRATION.md).

### Tests

```bash
python -m pytest -q
# Optional development checks:
pip install -r requirements-dev.txt
ruff check src tests
ruff format --check src tests
```

Tests exercise metadata normalization, review persistence, bundle profiling, malformed data, duplicates, source/cache gates, offline replay, job arrays and transactional profile loading. The profiling migration/replay/rollback has also been tested against isolated PostgreSQL 16, and the default bundle has completed a live extraction/full scan. Existing legacy PostgreSQL loading/JSONB and full Docker web deployment still need separate integration checks.

## Repository layout

```text
src/
  config.py              shared filesystem paths
  db.py                  seven-table schema and lazy database connection
  datasets/
    discovery.py         Hugging Face candidate discovery
    transform.py         pure normalization plus file I/O entry point
    load.py              PostgreSQL transactional loading
    enrich.py            revision-pinned metadata and README cards
    registry.py          human review and canonical benchmark identities
  models/
    discovery.py         Hugging Face model discovery
    download.py          pinned model snapshots and provenance manifests
  app.py                 Dash/Gunicorn entry point
  dashboard/             read-only bundle queries and presentation components
  assets/                responsive dashboard stylesheet
  orchestration/         Prefect bundle flow and encrypted GitHub-secret setup
  *_benchmarks.py, ...    compatibility entry points for original commands
notebooks/               exploratory work; not production ingestion
model_store/             ignored local weights; use HPC storage for real runs
data/raw/                ignored API observations / complete dataset cards
data/processed/          ignored catalogs, reproducible tables + local review queue
data/sample/             small offline fixtures (class-template CSVs retained)
tests/                   project regression checks
docs/                    audit, roadmap, architecture, HPC notes, DBML
```

## Limitations

The original folder audit on December 3, 2026 found 299 dataset candidates (all unreviewed) and 13 discovered model records. Expanded model-discovery counts are discussed in `docs/MODEL_COHORT.md`; metadata records do not establish evaluation eligibility. Two synthetic GPU smoke checks and a three-dataset content-profiling bundle are demonstrated, including a complete online Prefect refresh into Supabase and a live Render dashboard. The scored runner is tested offline; its GPU integration, score database ingestion, broader dataset coverage and training remain pending. The Monday 07:17 UTC GitHub/Prefect refresh is active and its manual verification passed.

Model discovery now collects across size strata, popular and recent listings, and tool/instruction keywords; it records reported size/license/base-model evidence without approving evaluation. Agent relevance, verification of reported parameters, architecture/runtime support, license terms, memory requirements, and evaluation scheduling for new revisions remain pending. A provisional 0.5–8B parameter scope is a project design choice, not a UVA policy limit.

## Use of generative AI

Codex assisted with this repository audit, code organization, regression tests, and project planning. Review and update this disclosure for the final submission. The course template requests an `Assisted-by:` trailer on AI-assisted commits; no commit was created by this cleanup.

## License

No project code license has been selected. Source models, datasets, and benchmark code retain their own licenses; record them before redistribution or evaluation.
