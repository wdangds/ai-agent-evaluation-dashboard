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
| Dataset explorer | Unified discovery catalog and evaluation coverage, structurally validated datasets first; clickable profiles for every version, including unverified discoveries; selected-file comparisons, charts, CSV and detailed measured profiles |
| Model discovery | Weekly model metadata, family/size/review labels, exact-version evaluation markers and refresh history |
| Performance | Model/dataset scatter plots and task ranking heatmaps; clear pending states until scored results are imported |
| Pipeline & sources | Run timestamps and hashes, online/offline mode, tokenizer identity, recent stored attempts, pinned source revisions, metadata fetch timestamps, access scope, upstream-change flags and exact input overlap |
| Methodology | Definitions and limitations from the stored run |
| GPU smoke evidence | Historical development smoke checks, separate from scored benchmark accuracy |

The overview describes the complete cached catalog: publisher collections, distinct member repositories, recorded versions and repositories with measured content. **All publisher collections** is the default comparison, using one evidence-preferred revision per repository. It includes pending profiles as well as measured profiles; no named dataset receives its own landing view, color or card type.

## Shared dataset profiles and collections

Every publisher uses the same collection page, including publishers with a single repository or revision. Glaive, ToolACE, BFCL and later discoveries follow the same catalog selection and rendering path. Publishers remain grouped by namespace and provider; matching account names across providers do not establish shared authorship. Every exact member revision remains available as an indented selector option.

Collection pages share publisher declarations, repository/version/evaluation counts, scoped aggregate analysis, a member inventory, comparison charts and profile selection. Purpose and check-status filters affect comparison panels; collection summaries describe all selected members. Publisher declarations remain separate from measured facts and do not apply automatically to all members.

Every member profile has identical sections: provenance, validation findings, reference coverage, measured distributions, observed columns/missing values, and source files/scan coverage. `dataset_profile_facts.py` maps existing stored evidence to common fields; `views.py` renders one template. The legacy preview renderer and separate training/evaluation callout layouts were removed. Profiling methods retain their meaning: generic parsed rows are not structurally valid rows, and assistant-response presence is not verified answer correctness. Missing measurements are shown as a dash or **Not measured**, never zero. Schema issues, reference checks, source hashes, exact revisions, retained earlier evidence and latest-attempt status remain available when recorded.

The default table displays the first 50 matching profiles; the chart displays up to 20 profiles with the selected measurement in the selected order. These limits keep the catalog-wide view readable. The searchable profile selector and CSV include every matching profile. Charts use a shared color and measurement definitions, with no dataset-name-specific styling. Generic repeated-input rates use recognized inputs; schema-specific file rates retain scanned rows. CSV preserves method, scope, denominator, member repository, revision and profile identity.

## Aggregate analysis

Analysis chooses one revision per repository, preferring reviewed file evidence, complete supported-file manifests, samples, partial scans, then metadata. Ties use metadata observation time, source modification time and stable identity; hashes are not treated as chronological. An older profiled revision may be selected over an unprofiled head. The inventory marks included revisions. Reviewed files take precedence over a generic scan of the same version, avoiding double counting.

Row counts and repeat rates remain separated by method, scope and intended use. Full manifests, selected files, partial scans and nonrandom samples are never added into one population total. Within each scope, repeat rates sum measured within-profile counts over their summed eligible-input denominators, with measured-profile counts shown. Overlap between profiles or repositories remains unmeasured, so physical rows are not unique examples. Percentiles keep their own observation counts and are not pooled or averaged across profiles.

Scores remain tied to the exact dataset revision, model checkpoint, frozen sample and protocol. Collection counts describe repositories with at least one complete run on any recorded revision and unique model checkpoints across those runs. Evaluated members do not mark siblings evaluated; unavailable run details leave counts unknown. No collection accuracy is computed across different tasks or protocols.

These display adapters use existing cached aggregates and the SQL-side 50-file display cap. Stored profiling reports, frozen evaluation artifacts and the weekly writers are unchanged; no database queries, scans, migrations or dependencies are added. Historical bundle details remain available under Pipeline & sources and Methodology. See [DATASET_PREVIEWS.md](DATASET_PREVIEWS.md), [DISCOVERY_CATALOG.md](DISCOVERY_CATALOG.md) and [DASHBOARD_EGRESS.md](DASHBOARD_EGRESS.md).

## Refresh and failure behavior

Browsers check the shared server snapshot every 15 minutes. **Refresh data** checks the same cache and does not bypass it. Once per hour per web worker, small publication-ID queries check for changes; only changed IDs trigger compact display reads. Unchanged browser stores are not retransmitted. The weekly pipeline must publish new completed runs before they appear. This does not download, profile, train or evaluate anything. See [DASHBOARD_EGRESS.md](DASHBOARD_EGRESS.md) for the measured transfer problem and fix.

Queries choose the newest `completed` or `completed_with_findings` run by the pipeline's UTC run ID and join only its profile links. A newer failed attempt remains visible in recent history; it does not replace the complete bundle. Missing links fail visibly instead of silently displaying partial measurements. The freshness label measures the profile run's age; source metadata fetch dates and offline replay are shown separately.

Database imports are lazy, and PostgreSQL connections set read-only transactions, an eight-second connection timeout and an eight-second statement timeout. Queries perform no DDL or ingestion. Driver errors, credentials and private artifact paths are not exposed in browser payloads. An empty initialized database and an unavailable/uninitialized database have distinct messages. A failed refresh retains the last successful real evidence and labels its retrieval time and unavailable live update. A reviewed, real public display snapshot ships as a startup fallback when the hosted database cannot be read. Synthetic fixtures never substitute for published evidence.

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

After saving Settings/Environment, choose **Manual Deploy → Deploy latest commit** if the service does not redeploy automatically. A deployment that reports `No module named app` must use the new commit containing root `app.py`, or use the existing `src.app:server` path. A green `/healthz` only establishes that the web process is alive. Open Dataset explorer and GPU smoke evidence to verify that both read Supabase; database errors are displayed safely instead of exposing credentials.

`render.yaml` supplies equivalent Python/free-plan settings for a **new Blueprint** deployment, with the database URI entered privately during setup (`sync: false`). Adding this YAML does not automatically reconfigure an existing manually created service. Do not create a second service merely to apply these settings. [Render Flask deployment](https://render.com/docs/deploy-flask), [Blueprint specification](https://render.com/docs/blueprint-spec), [Python version selection](https://render.com/docs/python-version).

If your existing Render service uses **Docker**, keep the repository root and let the Dockerfile run `gunicorn src.app:server`; there is no Python build/start command to set. Supply the same two hosted environment variables. Do not use `--local-compose` on Render. For a host-side Gunicorn process only, `DASHBOARD_LOCAL_COMPOSE=1` enables the local mapping.

The root entry point and actual Gunicorn worker startup are verified locally. Render's live deployment remains unverified until its public service URL is checked. Supabase's pooler ignored session-startup read-only options in testing; the hosted connection additionally enforces psycopg's per-transaction read-only setting.

## Verification

`tests/test_dashboard.py` exercises isolated bundle selection, failed-run history, SELECT-only queries, missing/incomplete database handling, unknown metrics, reference semantics and Dash callback HTTP responses, including CSV filtering. Live local PostgreSQL checks verify the bundle totals and `transaction_read_only=on`. Browser checks cover the responsive layout and core interactions. No scored model results are implied by this verification.

## Model deployment view

The GPU smoke evidence tab reads the model evidence tables independently of dataset availability. It shows two selected checkpoints and deferred Hermes, pinned revisions, family labels, smoke status, evidence provenance, Slurm IDs and observed memory. Benchmark scores stay Pending. Import once with `python -m src.evaluation.model_pipeline --target hosted --init-db`; see [MODEL_PIPELINE.md](MODEL_PIPELINE.md).

## Readable model and dataset names

Charts, selectors, rankings and coverage summaries show artifact names without
revision hashes. Publisher titles take precedence over repository names; matching
names from different repositories include the repository to distinguish them.
Multiple revisions of a repository use `snapshot N`, and multiple frozen samples
or protocols for a dataset version use `evaluation N`. These are deterministic
labels within the displayed catalog, not chronological version numbers; they can
change as the catalog grows. Immutable artifact IDs, plot click IDs and experiment
grouping still use the full recorded identities. Scores are never combined by name.

Click a performance point for its full revisions, frozen sample and protocol.
Model discovery has an expandable **Model information & exact revisions** table;
dataset profiles keep **Source & version** and the collection's expandable member
inventory. Coverage summaries offer **Exact run identities & revisions**. These
views reuse cached metadata and add no database queries or pipeline changes.
