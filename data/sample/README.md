# Offline fixtures

`benchmark_snapshot.json` is small synthetic metadata for normalization tests. The `example/*` IDs are placeholders, not actual discovered datasets, and its counts must not enter the dashboard/report.

`evaluation_cases.json` and `preflight_tasks.json` are synthetic scorer and infrastructure fixtures. Unused class-template CSV examples have been removed.

`dashboard_snapshot.json.gz` is different from the synthetic fixtures: it is a reviewed export of real public display aggregates used only for hosted-dashboard outage recovery. It contains immutable source revisions, public metadata, aggregate profiling evidence and ten scored model measurements on the same 200-case BFCL subset. The UI identifies saved evidence when live refresh is unavailable. No raw examples, gold, generated outputs, credentials or database URIs are included. Regenerate deliberately with `scripts/export_dashboard_snapshot.py`; never use it as pipeline input. See [DASHBOARD_EGRESS.md](../../docs/DASHBOARD_EGRESS.md).
