# Code map

`warehouse.py` owns the normalized PostgreSQL business catalog, transactional
backfill, version-bound review publication and ER generation. `catalog/normalized.py`
provides its bounded read-only serving projection. Original store
modules retain immutable pipeline evidence. See [database design](../docs/DATABASE.md).

Run package commands with `python -m src.<package>.<module>` from the repository
root. Root `app.py` is the stable Gunicorn entry point. Obsolete standalone
wrappers were removed; no package imports them.

## Customize the dashboard theme

`app.py` in this directory defines `DASHBOARD_THEME`. Change that one value to
`dbc.themes.BOOTSTRAP`, `dbc.themes.FLATLY`,
`dbc.themes.LUX`, another [available theme](https://www.dash-bootstrap-components.com/docs/themes/),
or a Bootstrap 5 stylesheet URL. Restart the local app or redeploy Render after
changing it. The theme stylesheet is loaded from its CDN by the visitor's browser.

`assets/dashboard.css` contains the existing responsive layout and a commented
placeholder for custom Bootstrap variables. Local CSS loads after the theme.
This styles the page; Plotly charts, Dash tables and core controls retain their
own component styles and may need separate changes for a complete dark theme.
The root Gunicorn entry point stays `app:server`.

| Package / service | Responsibility |
| --- | --- |
| `db.Database` | Lazy local/Compose/hosted connection factory; read-only website access; no Prefect dependency |
| `models` | API discovery, eligibility/lineage review, metadata caching and bounded exploration |
| `catalog` | Weekly model/dataset observations, immutable versions and exact-revision coverage |
| `datasets` | Source ingestion, cached content, bounded previews/full scans and transactional profile storage |
| `evaluation.registry` | `DatasetRegistry`, `DatasetAdapter`, `DatasetSources`, `ModelCohort`: reviewed schemas, pinned access and explicit cohorts |
| `evaluation.suite_prepare` | `SuiteWorkspace`: shared tokenizer verification, sealed artifacts and deterministic archives; configurable pilot preparation |
| `evaluation.full_suite_prepare` | Full eligible coverage, matching-pilot reuse and disjoint bounded chunks |
| `evaluation.service` | `ResultCollector`: version dispatch, returned journals, strict scoring, complete/partial collections |
| `evaluation.result_store` / `result_pipeline` | Count validation, transactional/idempotent publication and bounded case inserts |
| `evaluation.checkpoints` / `gpu_backend` | `Journal` and `Backend`: exclusive writers, resumable outcomes and lazy GPU inference |
| `orchestration` | Prefect tasks/retries and publication ordering; `profiles.ProfilePipeline` shares preview/full lifecycle |
| `dashboard.repository` | `DashboardRepository`: lazy, compact read models; no ingestion or GPU work |
| `dashboard.profiles` / `collections` | Dataset evidence/facts/labels and publisher rollups; presentation in `datasets`, `collection_views`, `views` |
| `dashboard.quality_views` | Read-only measurement availability, audit coverage and finding charts; detailed metadata stays expandable |
| `dashboard.analytics` / `capabilities` | Pure, reviewed task semantics, deduplication and comparable score panels |
| `dashboard.cache` | `SnapshotCache`: shared hourly refresh, bounded queries and real saved-evidence fallback |
| `dashboard.pages` / `callbacks` / `components` | Five-page layout, interactions and shared tables/charts |

State, resources and workflow lifecycles belong to services. Scorers, parsers,
statistics and display transforms stay pure functions where possible; they do not
need classes with artificial state.

The original `suite_collect.py`, `full_suite_collect.py`, source adapters and BFCL
checker remain at their frozen paths for submitted UVA work. Earlier experiment
builders support existing evidence; new cohorts use the configurable suite path.
Do not modify archived upload trees or scoring-bound source files while their
returns are outstanding. See [architecture and expansion guide](../docs/ARCHITECTURE.md).

Database-wide reports use `datasets/reporting.py` for input ownership, analysis and export, and `datasets/report_render.py` for the shared Markdown templates. `orchestration/profiles.py report` adds the CPU Prefect stage. The operator CLI, Prefect stage and former export script call the same generator.
