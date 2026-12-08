# Run, change and deploy the app

Start with [the main README](../README.md). The public app reads stored evidence; it does not run pipelines on page visits.

## Code map

| Area | Owner |
| --- | --- |
| App creation and theme | `src/app.py`, `src/assets/dashboard.css` |
| Pages, callbacks and charts | `src/dashboard/` |
| Discovery, reviews and model lineage | `src/catalog/`, `src/models/` |
| Profiling, quality checks and reports | `src/datasets/` |
| Frozen experiments, inference and scoring | `src/evaluation/`, `scripts/hpc/` |
| Prefect flows and publication ordering | `src/orchestration/` |
| Database connections and normalized catalog | `src/db.py`, `src/warehouse.py`, `migrations/` |

Resource/workflow lifecycles use service classes. Parsing, scoring and analytical transforms stay functions where practical. Use `python -m src.evaluation.experiment` for every experiment. `config/experiments.json` owns neutral aliases; frozen workspaces keep their original identities. Add a new dataset through configuration plus a reviewed format adapter/scorer when needed.

Dataset handling has three declarations: `config/dataset_bundle.json` selects all retained catalog versions automatically and owns optional `source_overrides` for reviewed providers, pinned files, permissions and reference checks; `config/dataset_formats.json` owns reusable message/tool schemas; `config/dashboard_sources.json` owns readable labels and reviewed scoring bindings. `DatasetSource` in `src/datasets/sources.py` serves discovery, documentation, previews, full scans and quality inventories for GitHub and Hugging Face. A new source using an existing representation needs configuration, not a benchmark-name branch.

For a reviewed unit, `adapter` accepts a registered schema key or an inline schema mapping. `reference_file` optionally declares `url`, `format` (`jsonl` or `json_array`), `id_field`, `value_field`, `value_type` and checksum. It joins answers by the schema's native ID. Omit it for inline assistant references. Legacy `gold_url`, adapter aliases and stored reports remain readable so old evaluations are reproducible. A new file representation or scoring rule still needs reviewed parser/scorer code; metadata does not establish correct answers.

Source definitions may declare `path`, `documentation_path`, `head_ref`, `exclude_paths` and `schema`. The same declared input schema feeds selected-file, preview and full-scan length/duplicate measurements. Without one, general field recognition remains explicitly diagnostic. Cache reuse binds the source definition and format configuration; changing either cannot silently reuse incompatible measurements. GitHub scans reject truncated trees and record excluded answer files separately. Current branch observations never move evaluation pins.

`config/` owns reviewed sources, model cohorts, lineage evidence and capability taxonomy. An upstream revision change needs review before it changes a frozen evaluation. Related checkpoints are not independent model families.

## Customize appearance

Change `DASHBOARD_THEME` in `src/app.py` to a `dash_bootstrap_components` theme. Add custom styling in `src/assets/dashboard.css`. Plotly charts and Dash controls may need their own styling, especially for dark themes.

Performance uses reviewed metric-to-capability mappings, not dataset tags alone. Compare models within matching source/sample/protocol panels. Missing results stay blank; real zero scores remain visible. Dataset/model profiles show exact-version score history with diagnostics labeled separately. There is no invented overall score across incompatible metrics.

## Checks and local housekeeping

```bash
pip install -r requirements-dev.txt
python -m pytest -q
ruff check app.py src tests
ruff format --check app.py src tests

# Preview before deleting disposable caches:
python scripts/clean_project.py
```

Use focused tests for the part you change. Synthetic fixtures never become published scores. `data/sample/dashboard_snapshot.json.gz` is real public fallback evidence; `tests/fixtures/dashboard_reviewed_2026_12_07.json.gz` pins an older cohort for regressions. Keep both. Other sample JSON files are synthetic infrastructure/scorer fixtures.

`requirements.txt` is the small web runtime. `requirements-pipeline.txt` adds CPU tools; `requirements-dev.txt` adds checks. GPU preparation uses separately pinned evaluation requirements and UVA's container. Avoid casually upgrading hash-bound experiment dependencies.

## Render

The root `app.py` exports the Flask `server` required by Gunicorn. Keep Render's Root Directory empty.

| Setting | Value |
| --- | --- |
| Build | `pip install -r requirements.txt` |
| Start | `gunicorn app:server --bind 0.0.0.0:$PORT --workers 1 --threads 2 --timeout 120` |
| Health route | `/healthz` |
| `DASHBOARD_DATABASE_TARGET` | `hosted` |
| `DATASET_DATABASE_URL` | Private PostgreSQL Session pooler URI with TLS |

Remove `DASHBOARD_LOCAL_COMPOSE` on Render. Use Python 3.12. Docker deployments use the repository Dockerfile instead of the Python build command. `render.yaml` describes an optional new Blueprint; it does not reconfigure an existing service automatically.

After a release, verify the deployed commit, health route and actual profile/performance pages. A healthy web process does not prove the database read succeeded. Reload old browser tabs after callback changes. Publishing scores to Supabase and deploying code to Render are separate steps.

For automatic deployment, connect Render to `main` and set Auto-Deploy to **After CI Checks Pass**. Pushes/merges to that branch deploy after successful GitHub checks; other branches and local edits do not deploy. `render.yaml` declares this for Blueprint-managed services. An existing manually configured service needs the matching setting saved in Render.

## Keep transfer small

`DashboardRepository` selects compact SQL projections; `SnapshotCache` shares them across visitors. Browser polling is every 15 minutes; publication IDs are checked at most hourly per worker. Unchanged warm requests avoid SQL. Keep one Gunicorn worker because memory caches are per process.

Failures retain last-good evidence and use backoff. The compressed public snapshot supports recovery when the database is unavailable; it is labeled as saved evidence. Refresh it deliberately with `python scripts/export_dashboard_snapshot.py`. It is not a source for scoring or ingestion.
