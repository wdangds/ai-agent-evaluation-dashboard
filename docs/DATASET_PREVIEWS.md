# Catalog-wide dataset preview pipeline

The weekly job now uses [automatic full data-file profiling](DATASET_FULL_PROFILES.md). This document describes the optional bounded preview command and earlier sample evidence, which remain available for diagnostics and history.

The reviewed profiling bundle still performs schema-specific full scans of six selected files from three datasets. The discovery preview pipeline processes **every retained dataset version** independently, producing bounded content diagnostics where possible and a documented outcome everywhere else. It does not advance frozen evaluation inputs or replace the original profiling bundle.

## Pipeline

`retained PostgreSQL catalog → frozen input inventory → pinned access/file APIs → bounded passive parsing → sampled statistics → sealed report → transactional preview tables → Dataset explorer`

Prefect flow `agent-dataset-discovery-previews` separates freezing, profiling and publication. GitHub Actions runs it after weekly discovery and selected-file profiling attempts, using the last complete stored catalog even if a source refresh is partial. Partial metadata is still never promoted. The BFCL GitHub-head request uses the workflow’s existing read-only GitHub token, without adding token data to reports. The preview stage runs on the existing Monday 07:17 UTC schedule. It requires no GPU, model inference or UVA login. New revisions are separate identities. Successful previews are reused only when source revision, preview code, policy and tokenizer match; failed/deferred sources are retried. Hub API requests are paced at no more than 80 per minute, below the observed anonymous quota of 500 requests per five-minute window. A fatal flow/publication failure preserves the previous completed inventory. Individual deferred/error outcomes remain visible within a completed inventory, rather than being called successful profiles. Dataset profiles retain the best prior successful evidence for the same revision after a later failed/less complete attempt, with both the evidence run and latest attempt shown. Effective evidence counts and latest-attempt counts are kept separate; a SQL window query selects one historical evidence row per dataset rather than loading every historical report into the browser.

## Bounds and source handling

`config/dataset_previews.json` currently permits up to 200 rows, two lexically selected supported files, 1,000 listed tree entries and 8 MiB requested content per dataset; the bundle has a 512 MiB request budget and four CPU workers. Text reads use at most a 1 MiB prefix per file. Gzip text files are streamed with the same 1 MiB decompressed-output cap and compressed-download limits. Parquet reads inspect the footer and stream bounded batches from the first row group, subject to a 64 MiB uncompressed row-group limit. These are diagnostic nonrandom samples, not representative estimates or held-out splits. File ordering and format preference are recorded by the code/policy hashes.

All HF API and content requests bind an immutable commit SHA and use anonymous access. Public/ungated access is rechecked at the pinned revision. Gated/private/unconfirmed sources are deferred, without accepting terms or using local tokens. No dataset Python script, custom loader, tool function, archive or executable is run. Supported passive formats are Parquet, JSON/JSONL/NDJSON, CSV and TSV, including their gzip-compressed variants. Pinned GitHub sources still require explicit content manifests; HF mirrors are not assumed equivalent.

Content is read transiently to compute aggregates. Raw examples/row contents are not stored in PostgreSQL, GitHub artifacts or the dashboard. Reports retain pinned file links, blob identities, requested byte ranges and their hashes, sample identity, code/policy/tokenizer bindings, schema names, aggregate diagnostics and safe exception types. A sampled profile is not a source-terms approval or evaluation eligibility decision. License declarations remain visible for review.

## Outcome meanings

| Outcome | Meaning |
|---|---|
| Existing full-file profile | Exact source/revision already has reviewed selected-file profiling evidence; content is not downloaded again |
| Sample profiled · unverified | At least one parsed row was inspected; generic diagnostic metrics are available |
| Schema preview · rows deferred | Parquet footer/schema was read, but content rows were not obtained within limits |
| Preview deferred | Access, supported formats, resource limits or container layout prevented row sampling; reasons remain recorded |
| Preview failed · retry needed | API, network or parser operation failed; safe error types and file outcomes remain visible |

“Complete” on the run means every frozen input has exactly one outcome, including failures and deferrals. It never means every dataset was validated. New discoveries that arrive after freezing are handled on the next run. The dashboard keeps full-file profiles first, then sampled/schema previews, then deferred/failed/metadata-only candidates. Evaluation markers continue to require imported scored runs.

## Diagnostics

Metrics include sample/object/non-object row counts, parse errors in the inspected prefix, observed top-level column types and missing values, repeated records, recognized initial-input patterns and diagnostic text/token quantiles. Missing means absent, null or an empty string. Duplicate counts mean additional occurrences under the existing normalized fingerprint definition. Each metric has its own denominator; unrecognized input metrics remain unknown. Generic message/question/prompt patterns are not equivalent to the original schema-specific adapters. Assistant responses are not assumed to be correct answers. The same pinned profiling tokenizer is used without model chat templates; oversized inputs are excluded and counted explicitly.

Footer row counts describe individual files and are never summed into a whole-dataset count. Samples do not establish semantic correctness, contamination, task relevance or official benchmark scores. No sample is automatically promoted into an evaluation set.

## Run

```bash
# One-time additive preview schema/RLS initialization plus a new full inventory run:
.venv/bin/python -m src.orchestration.profiles preview --target hosted --init-db

# Weekly/manual incremental run:
.venv/bin/python -m src.orchestration.profiles preview --target hosted

# Run a frozen retained-catalog snapshot without database writes:
.venv/bin/python -m src.orchestration.profiles preview --target none --snapshot PATH_TO_SNAPSHOT

# Publish an already sealed run without downloading content again:
.venv/bin/python -m src.orchestration.profiles preview --target hosted --init-db --report PATH_TO_REPORT
```

Install `requirements-previews.txt` in the CPU worker environment. PyArrow is pinned only for the preview worker/tests; the Render web process does not need it. Private PostgreSQL settings stay in the existing environment configuration. Reports/checkpoints live in ignored `data/processed/dataset_previews/RUN_ID/`; successful publication promotes `latest_complete.json`. Interrupted runs leave checkpoints and never promote an incomplete inventory.

Migrations `009` and `010` add `dataset_preview_migrations`, `dataset_preview_runs` and `dataset_preview_entries`, with checksummed migrations and Supabase RLS enabled without browser policies. Appending or replaying the same report is idempotent; changed evidence cannot replace an existing run. Full-file profile tables and scored-result tables remain independent. The dashboard performs SELECT queries only.

Technical references: [HF revision-pinned file APIs](https://huggingface.co/docs/huggingface_hub/en/package_reference/hf_api), [Arrow Parquet batches and metadata](https://arrow.apache.org/docs/python/generated/pyarrow.parquet.ParquetFile.html).
