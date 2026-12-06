# Dashboard redesign and refactoring — December 5, 2026

Implemented directly in the existing Dash application. The existing saved evidence still yields ten scored model checkpoints, one scored dataset, four measured capabilities and 2,000 scored cases. Model-level BFCL sample accuracies are unchanged.

## 1. Interface and application architecture

Navigation now has exactly five tabs, in order: Performance, Model Profiles, Dataset Profiles, Pipeline & Methodology, About & Contributions. Performance is the landing page. Custom branding, decorative backgrounds, colored badges, hero text, global catalog cards and obsolete execution-inspection panels were removed. Standard Dash controls and neutral Plotly figures use shared typography, spacing and 420px chart heights.

Performance has a searchable/sortable capability leaderboard, filters for family, parameter size and coverage, a model/capability heatmap and a comparative dot plot. Missing scores display N/A, including explicit heatmap gap labels. Current measured zeros remain zeros. The table retains all matching models; plots are capped at 30 matching rows with a conditional notice.

Model Profiles has exactly eight columns: Model Name, Repository, Evaluation Score, Completed Datasets, Model Family, Parameters, Last Observed and License. Repository labels link to pinned upstream revisions. Last Observed accurately describes the existing metadata observation timestamp: no user-view timestamp is recorded. Catalog statistics and family, size and license distributions are separate from benchmark performance. Unknown evidence is N/A, rather than an assertion that every model is unevaluated.

Dataset Profiles opens on All Datasets. Its catalog contains one evidence-preferred version per repository, with reviewed datasets first. Publishers have readable names, and exact revisions and publisher collections remain selectable. Source links, standardized capability labels and observed row counts are shown when supported. Existing profile measurements, collection scope separation, source/version details, filters are preserved. Website downloads and table exports have since been removed. Profile comparisons paginate all matches, 15 at a time. The database overview plots distributions across all preferred-version profiles, with no ten-profile limit, and distinguishes measurement scopes and missing values. Narrow screens keep long tables and charts scrollable within their containers.

Pipeline & Methodology consolidates the implemented architecture, manual HPC boundary, actual scorers, metric formulas, comparison rules and limitations. About & Contributions provides project links, source citations, separate license categories and contribution guidance. GPU smoke evidence remains available to the pipeline but has no dashboard page or callback.

## 2. Files

| Change | Files |
|---|---|
| Created — shared analytical layer | `src/dashboard/capabilities.py`, `src/dashboard/analytics.py` |
| Created — application separation | `src/dashboard/pages.py`, `src/dashboard/callbacks.py`, `src/dashboard/components.py` |
| Created — documentation/attribution | `src/dashboard/documentation.py`, `config/dashboard_sources.json`, this report |
| Created — validation | `tests/test_dashboard_redesign.py` |
| Refactored — application and pages | `src/app.py`, `src/dashboard/performance.py`, `src/dashboard/catalog.py`, `src/dashboard/datasets.py`, `src/dashboard/collection_views.py`, `src/dashboard/views.py`, `src/dashboard/names.py`, `src/assets/dashboard.css` |
| Improved — serving queries | `src/catalog/coverage.py`, `src/dashboard/repository.py` |
| Removed — obsolete presentation | `src/dashboard/provenance.py`; old overview, smoke evidence, pipeline/source and separate-methodology layouts; old performance run/pair selectors and their callbacks |
| Updated — documentation | `README.md`, `docs/README.md`, `docs/ARCHITECTURE.md`, `docs/DASHBOARD.md`, `docs/PERFORMANCE.md` |
| Updated — relevant tests | `tests/test_performance.py`, `tests/test_display_names.py`, `tests/test_dashboard.py`, `tests/test_catalog.py`, `tests/test_dataset_explorer.py`, `tests/test_dataset_groups.py`, `tests/test_uniform_dataset_ui.py`, `tests/test_dataset_profile_template.py`, `tests/test_model_pipeline.py`, `tests/test_dataset_full_profiles.py` |

Application construction, layouts, callbacks, SQL queries, scientific transformations and reusable components now have distinct modules. Both `app:server` and `src.app:server` retain the existing WSGI interface. No new dependencies were introduced.

## 3. Final taxonomy

Four capabilities currently have completed imported benchmark measurements:

| Capability | Meaning |
|---|---|
| Single Function Calling | Correct function and arguments for one available tool |
| Tool Selection & Calling | Select among available tools and provide correct arguments |
| Parallel Function Calling | Correct independent calls in one response |
| Tool Abstention | Correctly return no calls when no available tool applies |

Response Selection is a fifth registered, prepared capability for When2Call. It appears on Performance only after qualifying results are imported. Independent argument accuracy, sequential tool execution and end-to-end task completion are not reported because existing outputs do not measure them separately.

## 4. Original task mappings

| Scorer / source scope | Original task IDs | Capability |
|---|---|---|
| BFCL strict Python AST track | `simple_python` | Single Function Calling |
| BFCL strict Python AST track | `multiple` | Tool Selection & Calling |
| BFCL strict Python AST track | `parallel` | Parallel Function Calling |
| BFCL strict Python AST track | `irrelevance` | Tool Abstention |
| Glaive / ToolACE / APIGen reference-call track | Supported `simple_python`, `multiple`, `parallel` categories | Same descriptive call capabilities, with a distinct reference-match metric and diagnostic purpose |
| When2Call generated MCQ track | `decision_direct`, `decision_tool_call`, `decision_request_for_info`, `decision_cannot_answer` | Response Selection |

Mapping is keyed by reviewed **scorer and exact task ID**, not inferred from names or Hugging Face tags. The supported category set differs by source adapter. Descriptive compatibility does not make BFCL AST matching and training-reference matching interchangeable. Unmapped sources and unsupported metrics are withheld.

## 5. Aggregation and assumptions

`accuracy(c) = 100 × sum(passed cases in mapped task groups) / sum(expected cases in those groups)`.

Only complete, consistent counts qualify. Disjoint labels within one sample are combined by case counts. Identical repeated aggregate measurements count once. Conflicting repeats remain visible to the shared analytical layer and are withheld; compact database reads do not silently pick the best conflicting score.

For each source/metric, one common panel is selected before UI filtering: most complete model checkpoints, then largest frozen sample, then a deterministic identity tie-break. Model and dataset revisions and protocol identities remain distinct; task denominators must agree within a panel. Smaller overlapping samples are replaced, never summed into a larger one.

No unreviewed pooling across source populations or metric definitions is performed. If multiple candidate source measurements would compete for a capability, its aggregate is unavailable. Models with narrower coverage are labeled partial, with no extrapolated overall rating. Training-reference diagnostics remain available through dataset profiles and model completion metadata; diagnostic-only models do not become benchmark leaderboard entries.

There is no cross-benchmark overall leaderboard score. Model Profiles shows a source-specific Evaluation Score only when one common frozen sample uniquely defines it. Under the current BFCL panel it equals the previously imported sample accuracy. When multiple benchmark bases exist, that scalar becomes N/A. Missing/incomplete evidence is not zero; timeouts, truncation and malformed final responses remain failed quality outcomes under the existing scorer.

See [PERFORMANCE.md](PERFORMANCE.md) for the complete analytical contract.

## 6. Database and pipeline preservation

No tables, migrations or stored facts were changed. No raw data, evaluations, model revisions, source hashes or pipeline history were removed. The weekly workflows, Prefect ingestion/collection flows, HPC scripts, private answer keys and submitted jobs were not altered by this refactor.

The display reader now projects required collection fields in SQL instead of transferring full collection reports for every model. It preserves protocol fingerprints and category counts. The shared hourly cache, publication-ID checks, last-good fallback, read-only database connections and 50-file preview limit remain. Model smoke-evidence changes no longer trigger a website metadata reload, and the website no longer queries those evidence tables. Browser filters and charts operate on cached snapshots; page loading does not trigger ingestion, model downloads or evaluation.

## 7. Validation

The relevant suite passed **111 tests**. Coverage includes task mapping, weighted counts, genuine zeros, incomplete and unavailable evidence, conflicting repeats, exact model revisions, common-panel choice, overlapping samples, incompatible sources, response-choice aggregation, diagnostic separation, metadata projection, read-only retrieval, cache/egress regressions, dataset evidence/collection preservation, CSV, real Dash HTTP callbacks, five-tab ordering, default landing page, callback ID validity and WSGI entry-point compatibility.

`ruff check` passed for the changed application, analytical and relevant test modules. `gunicorn --check-config app:server` passed. The final analytical checks were rerun after the diagnostic-only leaderboard guard.

Browser checks used the existing saved real evidence, with no synthetic scores or hosted writes. Checked model search (Granite reduced the leaderboard to two rows), catalog links and missing values, dataset overview, methodology/math rendering, citations and licensing. Desktop verification used a 1440px viewport; mobile verification used 390px. The mobile document remains 390px wide, while each comparison chart scrolls within a 366px container with 640px content. Viewport overrides were reset after verification.

Local verification artifacts are under `data/processed/dashboard_redesign/`: desktop/mobile screenshots, mobile layout measurements and test logs. They are excluded from source publication by the existing processed-data ignore rules.

## 8. Remaining limitations and deployment state

- Current published evidence covers one frozen 200-item BFCL sample, not all discovered datasets. Queued/new results are not shown as scores until imported.
- Training-reference comparisons are intentionally separate from the benchmark leaderboard. Similar task names do not establish interchangeable metrics or independent populations.
- Family metadata remains unreviewed or unavailable for many discovered candidates; no family assignments were invented. Last Viewed is unavailable because access/view events are not recorded; the catalog accurately uses Last Observed.
- No project-level LICENSE file exists in this checkout. Its absence is stated explicitly; the refactor does not assign or modify a project license. External resource declarations and the vendored BFCL Apache-2.0 license remain separate.
- The pinned Dash DataTable component emits an upstream deprecation notice about a future major release. It works with the existing pinned dependencies; no replacement dependency was introduced.
- Tables paginate cached public metadata on the client. Current sizes (548 model checkpoints, 285 dataset repositories) are bounded; a substantially larger future catalog should use a dedicated paginated read API.
- These changes are implemented and verified locally. GitHub publication and the corresponding Render deployment have not been performed in this task.
