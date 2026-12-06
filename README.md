# AI Agent Evaluation Dashboard

A data engineering platform for two related research outputs: model evaluation on supported agent/tool-calling tasks, and dataset discovery, profiling and documentation.

The dashboard has five pages: **Performance**, **Model Profiles**, **Dataset Profiles**, **Pipeline & Methodology**, and **About & Contributions**. Its shared analytical layer currently exposes ten scored model checkpoints on a frozen 200-example BFCL sample. Catalog discoveries, training-reference diagnostics and infrastructure smoke evidence remain distinct from benchmark performance.

Hugging Face/GitHub metadata and dataset profiles refresh through weekly GitHub Actions and Prefect flows. PostgreSQL runs in Docker locally and Supabase for hosting; Dash/Gunicorn serves the website on Render. GPU inference and private result transfer remain manual UVA Slurm operations. New results appear only after validated import; visiting the website never launches data ingestion or evaluation.

- [Dashboard runbook](docs/DASHBOARD.md)
- [Automatic dataset report and completeness summary](docs/DATASET_REPORTING.md)
- [Implemented architecture](docs/ARCHITECTURE.md)
- [Capability mappings and score methodology](docs/PERFORMANCE.md)
- [Dashboard refactoring report](docs/DASHBOARD_REDESIGN.md)
- [Full eligible dataset evaluation](docs/FULL_DATASET_EVALUATION.md)
- [Orchestration and hosted configuration](docs/ORCHESTRATION.md)

The [Render service](https://ai-agent-evaluation-dashboard-dio8.onrender.com/) runs the published GitHub release. Local changes require publication and deployment before appearing there.

## What this project does

The existing pipeline discovers model and dataset repositories on Hugging Face, normalizes dataset metadata into related tables, loads PostgreSQL, enriches dataset cards, and supports human review of benchmark identities. Model weights can be downloaded at a pinned revision.

Dataset discovery is intentionally broader than the final evaluation suite. A repository matching a search term or carrying a Hugging Face benchmark tag is a **candidate**, not proof of agent relevance, quality, or official authorship. A pinned subset now has computed content profiles and a database-backed dataset explorer; scored inference and result ingestion are implemented for the reviewed protocol; model training and broader multi-turn evaluation remain outside the current scored study.

## Data sources

| Source | Provides | Access and current status | License |
|---|---|---|---|
| Hugging Face Hub API | Model/dataset IDs, revisions, tags, popularity, dataset cards | Implemented; optional `HF_TOKEN`; pagination via `HfApi` | Each repository/card has its own terms; metadata access does not grant redistribution rights |
| Hugging Face revision-pinned files / Dataset Viewer | Rows, content statistics; optional Viewer schemas | Pinned JSON/JSONL profiling implemented for selected sources; Viewer integration remains planned | Pinned license evidence and access checks govern selected content |
| Benchmark authors' GitHub REST API and pinned files | Code revisions, task definitions, provenance | Implemented for the BFCL profiling bundle, linked to its HF source under one benchmark identity | Repository/data terms and attribution retained in bundle evidence |

Hugging Face supplies model and dataset metadata; publisher GitHub releases supply independently pinned benchmark definitions and checker evidence. Publisher terms and attribution remain part of each reviewed source.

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

Use the package entry points below from the repository root. Obsolete standalone compatibility scripts have been removed; the versioned HPC collectors remain available for submitted jobs.

## Database

PostgreSQL with SQLAlchemy and psycopg 3. The seven legacy metadata tables are defined in [src/db.py](src/db.py). Four additive profiling tables are defined by [migration 001](migrations/001_dataset_profiles.sql) and [profile_store.py](src/datasets/profile_store.py): migration history, pipeline runs, immutable profile versions and run/profile links. See [the schema documentation](docs/database_schema.dbml).

The loader creates missing tables, then loads records transactionally. **`create_all()` does not migrate existing tables.** Back up any existing database and compare it with the schema before using the refactored pipeline. Profile and model evidence migrations are additive and checksum-recorded; scored evaluation job/result tables remain pending. The exploratory notebook uses `to_sql(if_exists="replace")`; use the Python loader for repeatable ingestion.

Current storage uses local PostgreSQL in Docker and hosted PostgreSQL in Supabase. Dash deployment on Render remains pending; Neon is an alternative supported connection provider. Keep weights, full datasets, and large prediction artifacts outside the database. See the hosting notes in [architecture](docs/ARCHITECTURE.md).

## Running this yourself

Use Python 3.12 (matching Docker and CI); the cleanup was also checked locally with Python 3.13. GPU evaluation will need its own compatible HPC environment; it does not belong in the Dash image.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-pipeline.txt
cp .env.example .env
```

Edit the local development placeholders in `.env`. Never commit credentials. `DATABASE_URL` is read lazily from the environment or `.env` for database commands. Hugging Face commands use `HF_TOKEN` from the process environment or an existing Hugging Face login.

### Docker

```bash
docker compose up --build
```

The app runs on [localhost:8050](http://localhost:8050). PostgreSQL is reachable from the host at `localhost:5433` by default and from the app container at `db:5432`. Your existing host-port override is retained. PostgreSQL data persists in the `pgdata` volume.

The app container installs only web dependencies. Run CPU pipeline commands in
the local environment above, for example:

```bash
python -m src.datasets.discovery
python -m src.datasets.transform
python -m src.datasets.load
```

Alternatively, start just the database with `docker compose up -d db`, then run modules locally with the host `DATABASE_URL` from `.env.example`.

`requirements.txt` is the small Render/Docker web runtime. `requirements-pipeline.txt`
adds CPU discovery, profiling and Prefect; `requirements-dev.txt` adds test/lint tools.
UVA evaluation continues to use its separate pinned requirements. For safe local
housekeeping, preview `python scripts/clean_project.py`, then add `--apply`.
See [cleanup scope and database audit](docs/PROJECT_CLEANUP.md).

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

Open [localhost:8050](http://localhost:8050). The explorer supports dataset/purpose/status filters, charts and profile details. The website has no download or export controls. A 15-minute browser poll uses shared cached publications. It never runs profiling, migrations or GPU jobs from web requests. See [startup, database loading and troubleshooting](docs/DASHBOARD.md).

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
