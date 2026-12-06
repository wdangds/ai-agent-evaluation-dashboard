# Dashboard

The application uses Dash and Plotly with five primary tabs, with **Performance** as the landing page:

| Tab | Responsibility |
|---|---|
| Performance | Comparable model capability scores, coverage, heatmap and comparison chart |
| Model Profiles | Searchable model metadata, source links, catalog distributions and scored coverage |
| Dataset Profiles | Verified-first repository overview, readable profiles, publisher filters and measured data checks |
| Pipeline & Methodology | Actual ingestion, orchestration, manual HPC, result collection, storage and score semantics |
| About & Contributions | Project/source attribution, citations, licensing and contribution guidance |

## Run locally

```bash
docker compose start db
.venv/bin/python -m src.app --local-compose
```

Open `http://127.0.0.1:8050`. Use `--hosted` to read the privately configured hosted PostgreSQL connection. The website never initializes a database, downloads models, profiles datasets or submits jobs. Existing `app:server` and `src.app:server` WSGI targets remain valid.

## Evidence and interaction

The existing hourly shared cache, 15-minute browser poll, last-good fallback, SELECT-only connections and SQL-side 50-file inventory limit remain in place. Model smoke evidence is preserved in the pipeline/database but no longer queried or displayed by the website. Scored coverage now selects only required JSON fields in SQL rather than transferring a complete collection report for every model.

Pure shared aggregation lives in `src/dashboard/analytics.py`; reviewed task semantics live in `capabilities.py`. See [PERFORMANCE.md](PERFORMANCE.md) for panel selection, missingness, metric compatibility and limits. Model Profiles uses the same analytical model. Its columns include **Last Observed**, the metadata observation timestamp, and **Metadata review**, which distinguishes supported family evidence and unresolved size/licensing fields. No user-view timestamp is recorded or substituted.

Exact-version declarations in `config/model_metadata_reviews.json` fill missing model metadata. The weekly discovery flow also resolves publisher anchors and declared parent graphs using the shared family resolver. Architecture and checkpoint-name guesses do not assign families, and metadata review never grants tool-use eligibility. Existing curated values and scored evidence are retained.

All datasets in the configured evaluation registry remain visible, including When2Call before results are imported. Its documented MCQ, judge, SFT and preference splits remain separate; the judge split overlaps MCQ. If publishers omit column declarations, profiles show available **Observed columns (profiled files)** with their distinct measurement scope. The existing Pipeline page shows timestamps and outcomes from published snapshots without polling remote jobs or querying the database on interaction.

Dataset Profiles opens on **All Datasets**, showing one evidence-preferred version per repository, with verified profiles first. Exact versions and readable publisher names remain selectable. The existing collection analysis keeps scopes separate, uses physical rows rather than claims of unique examples, and never pools quantiles. File comparisons retain CSV export and source/version details. Native table search, filtering, sorting and pagination operate on the bounded cached metadata, not new database queries on each interaction. The profile comparison table paginates all matches in groups of 15.

The database-wide distribution chart includes every preferred-version profile, regardless of the table filters. Choose rows scanned, input-token p95, or repeated-input rate. Rows and tokens use ranges growing by powers of ten; repeated-input rates use five-percentage-point ranges with observed zeros counted separately. Stacked bars keep full manifests, partial scans, samples, and selected complete files distinct. Coverage text reports measured and missing profiles and the number of datasets represented. A dataset can contribute several file profiles; their quantiles and repetition rates are never pooled, and historical revisions are excluded. The chart uses cached measurements, without additional database queries.

No schema, dependencies, raw data, scoring rules or evaluation jobs were changed by the redesign. [DASHBOARD_REDESIGN.md](DASHBOARD_REDESIGN.md) records implementation choices and validation.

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

After saving Settings/Environment, choose **Manual Deploy → Deploy latest commit** if the service does not redeploy automatically. A deployment that reports `No module named app` must use the new commit containing root `app.py`, or use the existing `src.app:server` path. A green `/healthz` only establishes that the web process is alive. Open Performance, Model Profiles and Dataset Profiles to verify the served evidence; database errors are displayed safely instead of exposing credentials.

`render.yaml` supplies equivalent Python/free-plan settings for a **new Blueprint** deployment, with the database URI entered privately during setup (`sync: false`). Adding this YAML does not automatically reconfigure an existing manually created service. Do not create a second service merely to apply these settings. [Render Flask deployment](https://render.com/docs/deploy-flask), [Blueprint specification](https://render.com/docs/blueprint-spec), [Python version selection](https://render.com/docs/python-version).

If your existing Render service uses **Docker**, keep the repository root and let the Dockerfile run `gunicorn src.app:server`; there is no Python build/start command to set. Supply the same two hosted environment variables. Do not use `--local-compose` on Render. For a host-side Gunicorn process only, `DASHBOARD_LOCAL_COMPOSE=1` enables the local mapping.

The root entry point remains unchanged. This redesign is verified locally; publishing it and checking the live deployment are separate steps. Supabase's pooler ignored session-startup read-only options in testing; the hosted connection additionally enforces psycopg's per-transaction read-only setting.

Dataset Profiles also offers **Download database report**, a database-wide ZIP of the shared statistical report, per-dataset sheets, completeness CSV and machine-readable evidence. The download uses delivered aggregates and does not query PostgreSQL. The [reporting runbook](DATASET_REPORTING.md) covers weekly generation and offline replay.
