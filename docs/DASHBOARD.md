# Dataset dashboard

The Dash application serves stored profiling evidence from PostgreSQL. Its research name is **Agent Atlas**. No raw dataset rows or model weights are loaded into the web process.

## Start on your Mac

From the project root, using the existing environment and database:

```bash
docker compose start db
.venv/bin/python -m src.app --local-compose
```

Open <http://localhost:8050>. Keep the terminal open; Ctrl+C stops the dashboard. If that port is already in use, add `--port 8051` and open that port instead. Python 3.12 is the project target; the existing Mac environment was also checked with Python 3.13.

To read the now-verified Supabase database instead of local Docker, use `.venv/bin/python -m src.app --hosted`. This reads the private `DATASET_DATABASE_URL`, preserving the local `DATABASE_URL`. See [ORCHESTRATION.md](ORCHESTRATION.md) for the verified full refresh and hosted configuration.

`--local-compose` reads the database's actual published port and changes only the in-memory connection host/port. It preserves credentials and never edits `.env`. It refuses to reroute a hosted database configuration. The default development server binds to loopback. PostgreSQL must already have the profiling tables and a completed run; web requests never initialize the database.

If the bundle has not been loaded yet, run this separately before starting Dash:

```bash
.venv/bin/python -m src.datasets.profile_database --local-compose --init-db
```

For Docker, the existing `compose.yaml` supplies `db:5432` internally. Use `docker compose up -d --build app` to build/start the current web image after stopping a host preview that occupies port 8050. Leave the persistent database volume intact. This dashboard change does not require schema migration or dependency changes.

## What each page shows

| Page | Contents |
|---|---|
| Dataset explorer | Bundle-wide dataset/file/row/review counts; dataset, purpose and validation filters; sorting; row, token-p95 and repeated-input-rate charts; provenance and validation details for the selected file |
| Pipeline & sources | Run timestamps and hashes, online/offline mode, tokenizer identity, recent stored attempts, pinned source revisions, metadata fetch timestamps, access scope, upstream-change flags and exact input overlap |
| Methodology | Definitions and limitations from the stored run |
| Model evaluations | Explicit pending state; development smoke checks are not ranked as benchmark accuracy |

The initial stored bundle has **three profiled datasets, six selected files and 125,300 scanned rows**, with two files needing review. The catalog additionally contains xLAM metadata; content was not downloaded. BFCL's HF metadata source and GitHub content source belong to the same canonical benchmark.

The overview always describes the whole displayed bundle. Table/chart/detail filters describe the selected subset. CSV download exports the filtered files, preserves missing measurements as empty cells, and includes purpose, reference denominators, revision and profile identity. It contains aggregates only.

Reference coverage means gold-ID/rule coverage for BFCL and assistant-response presence for training datasets. Token quantiles use the profiling tokenizer without model chat templates. Quantiles are never averaged or pooled across files. Duplicate counts are additional occurrences, and exact overlap cannot establish whether model training contained similar examples.

## Refresh and failure behavior

The browser re-queries PostgreSQL every 60 seconds and when **Refresh data** is selected. This does not download, profile, train or evaluate anything. The weekly pipeline must write new completed runs to the same database before they can appear.

Queries choose the newest `completed` or `completed_with_findings` run by the pipeline's UTC run ID and join only its profile links. A newer failed attempt remains visible in recent history; it does not replace the complete bundle. Missing links fail visibly instead of silently displaying partial measurements. The freshness label measures the profile run's age; source metadata fetch dates and offline replay are shown separately.

Database imports are lazy, and PostgreSQL connections set read-only transactions, an eight-second connection timeout and an eight-second statement timeout. Queries perform no DDL or ingestion. Driver errors, credentials and private artifact paths are not exposed in browser payloads. An empty initialized database and an unavailable/uninitialized database have distinct messages. A failed refresh shows the connection state; it does not silently substitute local sample data.

## Render deployment

The application logic stays in `src/app.py`. The root `app.py` re-exports the same Dash `app` and Flask `server`, so both `gunicorn app:server` and `gunicorn src.app:server` work when launched from the repository root. `app:server` means “import the Python module app, then serve its server attribute”; the Dash object itself is not the WSGI target. Gunicorn is already pinned in `requirements.txt`.

For your existing GitHub-connected **Python** Render Web Service, use:

| Setting | Value |
|---|---|
| Branch | `main` |
| Root Directory | Leave empty (repository root) |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `gunicorn app:server --bind 0.0.0.0:$PORT --workers 1 --threads 2 --timeout 120` |
| Health Check Path | `/healthz` |
| `DASHBOARD_DATABASE_TARGET` environment variable | `hosted` |
| `DATASET_DATABASE_URL` environment variable | Your private Supabase PostgreSQL Session pooler URI; retain `sslmode=require` |

Copy the database URI from your private local configuration directly into Render's Environment settings, never into GitHub code, build commands, logs or chat. Supabase API keys do not replace the PostgreSQL URI. GitHub Actions secrets are not automatically available to Render. Remove/disable `DASHBOARD_LOCAL_COMPOSE` if it is set; Render must connect directly to Supabase rather than a local Docker database. Keep the root directory empty: setting it to `src` breaks package imports and omits root configuration files.

`.python-version` requests the latest Python 3.12 patch on Render, matching the major/minor version used in Docker and CI. Remove an incompatible `PYTHON_VERSION` service override if present, because Render gives that environment variable precedence. If you specify `PYTHON_VERSION` manually instead, Render requires a full released patch version.

After saving Settings/Environment, choose **Manual Deploy → Deploy latest commit** if the service does not redeploy automatically. A deployment that reports `No module named app` must use the new commit containing root `app.py`, or use the existing `src.app:server` path. A green `/healthz` only establishes that the web process is alive. Open Dataset explorer and Model evaluations to verify that both read Supabase; database errors are displayed safely instead of exposing credentials.

`render.yaml` supplies equivalent Python/free-plan settings for a **new Blueprint** deployment, with the database URI entered privately during setup (`sync: false`). Adding this YAML does not automatically reconfigure an existing manually created service. Do not create a second service merely to apply these settings. [Render Flask deployment](https://render.com/docs/deploy-flask), [Blueprint specification](https://render.com/docs/blueprint-spec), [Python version selection](https://render.com/docs/python-version).

If your existing Render service uses **Docker**, keep the repository root and let the Dockerfile run `gunicorn src.app:server`; there is no Python build/start command to set. Supply the same two hosted environment variables. Do not use `--local-compose` on Render. For a host-side Gunicorn process only, `DASHBOARD_LOCAL_COMPOSE=1` enables the local mapping.

The root entry point and actual Gunicorn worker startup are verified locally. Render's live deployment remains unverified until its public service URL is checked. Supabase's pooler ignored session-startup read-only options in testing; the hosted connection additionally enforces psycopg's per-transaction read-only setting.

## Verification

`tests/test_dashboard.py` exercises isolated bundle selection, failed-run history, SELECT-only queries, missing/incomplete database handling, unknown metrics, reference semantics and Dash callback HTTP responses, including CSV filtering. Live local PostgreSQL checks verify the bundle totals and `transaction_read_only=on`. Browser checks cover the responsive layout and core interactions. No scored model results are implied by this verification.

## Model deployment view

The Model evaluations tab reads the model evidence tables independently of dataset availability. It shows two selected checkpoints and deferred Hermes, pinned revisions, family labels, smoke status, evidence provenance, Slurm IDs and observed memory. Benchmark scores stay Pending. Import once with `python -m src.evaluation.model_pipeline --target hosted --init-db`; see [MODEL_PIPELINE.md](MODEL_PIPELINE.md).
