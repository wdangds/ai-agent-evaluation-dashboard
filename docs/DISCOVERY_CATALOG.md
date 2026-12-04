# Weekly discovery and evaluation coverage

The Monday 07:17 UTC GitHub workflow has three independent Prefect jobs: selected
dataset content profiling, historical model development evidence, and public
model/dataset metadata discovery. UVA GPU submission remains manual. No HPC
credentials, login session, continuously running worker or model runtime is
needed by the scheduled catalog job.

## What refreshes

`config/catalog_refresh.json` bounds the existing eleven model queries to 50
records each and six tool/agent/function-calling dataset searches to 40 each.
Model metadata screens reported size/access in the accepted 0.5–8B range; unknown
sizes remain review candidates. Discovery alone does not approve tool-use
eligibility, native templates, terms or an evaluation adapter. Search overlap is
deduplicated by repository and immutable revision. Curated pinned selections
remain visible independently of popularity rank, and their current upstream
heads are checked explicitly.

The scheduler downloads metadata, not every candidate's weights or dataset
contents. The existing dataset profile branch downloads approved pinned content;
new dataset discoveries remain unprofiled until their source/terms/adapter review
is complete. The model exploration/evaluation Slurm jobs download selected pinned
weights into UVA scratch storage when manually submitted. This keeps large model
storage and GPU execution on UVA. Frozen revisions never advance automatically.

## Status rules

| Dashboard field | Rule |
|---|---|
| Not evaluated | No captured scored outcomes for this exact version in the imported result database |
| Partially evaluated | Captured outcomes exist, but no complete scored model–dataset run has been imported |
| Evaluated | At least one complete validated imported scored model–dataset run for this exact version, even if accuracy is zero |
| Evidence unavailable | Result tables are absent/unavailable; never presented as a confirmed zero |
| Completed datasets (model) | Distinct dataset/revision pairs with complete imported scored runs |
| Completed models (dataset) | Distinct model/revision pairs with complete imported scored runs |
| Profiled | A saved profile matches an explicitly configured source identity and revision; independent of evaluation |
| New this refresh / first and last seen | Derived from complete catalog snapshots stored in PostgreSQL |

The imported result store validates fixed sample coverage before accepting a
collection. Complete means the frozen subset/protocol is complete, not every row
in an upstream dataset. Timeouts and truncations are finalized scored outcomes
under that protocol; infrastructure failures are not completed evaluation.
Smoke checks, profiler success, upstream card scores and queued jobs never mark
a model/dataset evaluated. The catalog does not poll Slurm or infer live job state.

Evaluation coverage is queried on each dashboard refresh rather than copied into
weekly metadata. Importing a completed result updates the marker without waiting
until Monday. New revisions do not inherit older revisions' status. The view
shows that another revision was evaluated, with its separate result retained.
`evaluation_sources` explicitly recognizes the reviewed BFCL GitHub V4 source
from its immutable revision and file URL prefix. The HF BFCL mirror is not treated
as equivalent. Future dataset sources need an explicit mapping and validated
scored importer. Unmapped scored sources retain a separate frozen-sample identity.

## Pipeline and storage

`src/catalog/discovery.py` -> immutable JSON report ->
`src/catalog/store.py` -> three additive PostgreSQL tables ->
`src/catalog/coverage.py` -> Dash **Discovery & coverage**.
`src/orchestration/catalog_flow.py` wraps discovery, publication retries and
promotion as separate Prefect tasks. It reuses existing encrypted Supabase and
Prefect secrets. GitHub supplies the only weekly clock.

Migrations `007` and `008` create a checksum-tracked catalog schema and enable
Supabase RLS without anonymous/authenticated Data API policies. Server-side Dash
reads PostgreSQL; browsers never receive database credentials. Public metadata
snapshots are retained by run/revision. Partial refreshes are audited but cannot
displace the last complete snapshot, and missing bounded-search observations do
not delete history. Replaying a saved report is idempotent. A failed publication
does not promote the local complete pointer. API errors store exception types
rather than unbounded response/credential messages.

## Run and verify

```bash
# Metadata-only public API refresh, no database writes:
.venv/bin/python -m src.catalog.pipeline

# Full flow (first deployment only adds --init-db):
.venv/bin/python -m src.orchestration.catalog_flow --target hosted --init-db

# Later weekly/manual runs:
.venv/bin/python -m src.orchestration.catalog_flow --target hosted

# Replay a saved report without source calls:
.venv/bin/python -m src.catalog.pipeline --target hosted --report PATH_TO_REPORT
```

The weekly workflow expects the catalog schema to have been initialized once.
Reports are saved under `data/processed/discovery_catalog/RUN_ID/report.json` and
uploaded as GitHub artifacts for 30 days. Database history persists independently.
The dashboard refreshes every 60 seconds and provides model/dataset and evaluation
filters, native table column filters, sorting, pagination and CSV export. It
retains the detailed selected-file profiling and historical smoke evidence tabs.

After a manual UVA evaluation, export and download reports, then run the validated
[scored result collection pipeline](RESULT_COLLECTION.md). Its existing Prefect
publication updates the same database; catalog coverage needs no checkbox or
separate manual status edit. The currently supported importer binds the original
three-model BFCL pilot; new model/dataset cohorts require explicit execution and
scoring support before their results can be published.

Sources: [HF API listings and revision metadata](https://huggingface.co/docs/huggingface_hub/en/package_reference/hf_api),
[Prefect flows and tasks](https://www.prefect.io/docs/v3/how-to-guides/workflows/write-and-run),
[GitHub scheduled workflows](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule).
