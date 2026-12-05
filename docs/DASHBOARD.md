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

The initial stored bundle has **three profiled datasets, six selected files and 125,300 scanned rows**, with two files needing review. The catalog additionally contains xLAM metadata; content was not downloaded. BFCL's HF mirror and selected GitHub V4 source retain separate version identities; their evidence is not interchangeable.

The overview always describes the whole displayed bundle. Table/chart/detail filters describe the selected subset. CSV download exports the filtered files, preserves missing measurements as empty cells, and includes purpose, reference denominators, revision and profile identity. It contains aggregates only.

Reference coverage means gold-ID/rule coverage for BFCL and assistant-response presence for training datasets. Token quantiles use the profiling tokenizer without model chat templates. Quantiles are never averaged or pooled across files. Duplicate counts are additional occurrences, and exact overlap cannot establish whether model training contained similar examples.

## Dataset profiles and discovery

Dataset discovery now lives in **Dataset explorer**. The initial catalog order is: current structurally validated file sets, current profiled sets with findings, previously profiled versions, then sampled/schema content previews, deferred attempts, and metadata-only discoveries. Users can search and sort table columns; clicking any row selects its immutable dataset version and scrolls to its profile. Automatic polling preserves the reading position. The version selector lists the same catalog. **Reviewed profiling bundle** restores the reviewed file comparison. Profile purpose/check-status/sort controls affect the measurement panels, not the metadata catalog.

Each dataset has a readable overview even before content profiling: a shortened plain-text publisher description, languages, task categories, declared size, license/access, available split counts and column names, measured file checks, imported scored coverage, and a pinned source link. Missing publisher fields say **Not reported**. Descriptions and split counts remain publisher declarations; configuration counts are never summed into a total or presented as locally verified. Large metadata lists are bounded. No generated scores or invented descriptions are used.

Every dataset version uses the same BFCL-style comparison, chart, profile selector and details template: provenance, validation findings, reference coverage and measured distributions. Reviewed files retain their schema-specific evidence. Other versions show one aggregate profile for their recorded full manifest, partial scan, nonrandom sample or metadata-only scope, with source-file outcomes and observed columns beneath the common sections. New upstream revisions and mirrors do not inherit measurements. Unprofiled versions retain the template with explicit pending checks and empty charts; unknown values are never converted to zero. A catalog outage preserves available measured profiles; missing score evidence remains unknown rather than zero. The browser remains read-only.

`src/dashboard/datasets.py` joins metadata with file evidence for presentation. `src/dashboard/dataset_evidence.py` adapts generic diagnostics into view-only profiles without modifying stored reports, the reviewed bundle, evaluation eligibility or overview totals. Generic parsed/object rows are not structurally valid rows, and reference coverage remains unknown until a dataset-specific check exists. Generic repeated-input rates use recognized inputs as their denominator; reviewed file rates retain scanned rows. CSV exports include measurement scope, profile kind and that denominator. Generic text quantiles use their recorded observations; tool/message/argument distributions stay unavailable until an adapter measures them. The shared template uses existing cached aggregates and the existing 50-file display cap, adding no SQL queries or ingestion runs. Weekly discovery uses `src/catalog/dataset_metadata.py` to normalize useful card fields; pinned HF metadata is fetched at the pinned revision independently of the current repository head. Metadata fields use existing JSON records. Catalog-wide content previews use separate additive preview tables and keep sampled diagnostics distinct from full-file checks. See [DATASET_PREVIEWS.md](DATASET_PREVIEWS.md). See [DISCOVERY_CATALOG.md](DISCOVERY_CATALOG.md).

## Publisher collections and aggregate analysis

The catalog now has one entry per publishing namespace. Multiple repositories or revisions under the same Hugging Face owner appear as a collection, with the BFCL-style comparison chart and member-profile selector. GitHub owners form separate groups; matching account names across providers do not establish shared authorship. Single-version publishers keep their individual profile. All exact member versions remain available as indented options in the dataset selector and in the collection's expandable inventory.

The saved release inventory groups 311 dataset versions into 132 publisher entries, including 43 collections. These counts describe the retained catalog, not newly downloaded sources. Each collection includes publisher declarations, repository/version counts, scoped row and repetition statistics, member comparisons, and exact-version scored coverage.

Aggregate analysis chooses **one revision per repository**, preferring reviewed file evidence, complete supported-file manifests, samples, partial scans, then metadata. Ties prefer the latest metadata observation, then source modification timestamp and a stable identity; commit hashes are not treated as chronological. An older reviewed revision may be selected over an unprofiled head. The member inventory explicitly marks included versions; historical versions never contribute twice to a repository's aggregate. Reviewed file profiles take precedence over a generic manifest from the same version to avoid counting the same source twice.

Row counts and repeat rates are separated by profiling method, measurement scope and intended use. Complete manifests, reviewed selected files, partial scans and nonrandom samples are not added into one total. Within each scope, a repeat rate sums measured within-profile repeat counts and divides by their summed eligible-input denominators; its measured-profile count is shown. Overlap between profiles or repositories remains unmeasured, so physical row counts are not unique examples. Unknowns remain unknown. Token percentiles remain per member; the dashboard does not average them or invent a collection percentile.

Evaluation tables retain each dataset revision, model checkpoint, protocol scope and accuracy. Collection counts describe datasets with at least one complete run on any recorded revision and unique model checkpoints across those runs. An evaluated member does not mark its siblings evaluated. Missing or inconsistent run details leave unique-model counts unknown. No collection-wide accuracy is calculated across different tasks or protocols. CSV comparisons retain member repository, revision, measurement scope and denominators.

Grouping and analysis run over the existing cached display data. They add no database queries, scans, workflow mutations or dependency changes. `dataset_groups.py` defines stable ownership groups and revision selection; `dataset_group_analysis.py` calculates scoped aggregates; `dataset_group_views.py` renders the collection profile.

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
