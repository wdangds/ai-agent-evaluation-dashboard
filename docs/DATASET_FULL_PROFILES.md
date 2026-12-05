# Automatic full dataset-file profiling

The weekly catalog stage now defaults to **full supported-file profiling**, instead of a 200-row preview. The earlier sample pipeline remains available as a fast diagnostic command. The original reviewed six-file profiling bundle and frozen model evaluation inputs stay independent.

`Supabase catalog → freeze exact dataset revisions → enumerate complete repository trees → build automatic file manifests → download/checksum each file → stream every row → seal aggregate evidence → verify and publish to Supabase → Dataset explorer`

The Prefect flow is `agent-dataset-full-profiles`. GitHub Actions runs it after the discovery and reviewed-bundle attempts on the existing Monday 07:17 UTC schedule. It uses the last complete retained catalog if discovery is partial. No UVA interaction or per-dataset command is required. Model inference and scored result import remain separate.

## What “full” covers

For each pinned Hugging Face revision, the pipeline inventories the whole repository tree and selects **every** supported non-metadata file: Parquet, JSON/JSONL/NDJSON, CSV and TSV, including gzip text variants. There is no row cap, first-file selection, first-row-group restriction or sample extrapolation. Every selected file must download at its declared size, receive a whole-file SHA-256, and finish parsing before the record can claim `complete_scan=true`.

This is **full coverage of the recorded supported-file manifest**, not a claim that all arbitrary repository assets form a useful benchmark. Metadata/configuration files, logs and result directories are excluded by one shared policy; unsupported files remain listed outside the scope. Different configurations, splits or alternate exports can repeat examples. Totals count physical records across the manifest, not independent benchmark cases. A curated dataset loader can define a different logical dataset; the pipeline never executes that loader.

Root JSON arrays and standard `data`, `rows`, `examples`, `train`, `test`, `validation` and `dev` arrays are streamed. All standard split arrays in a container are processed. A standalone JSON row object is one record. Some `.json` files contain JSONL; the parser recognizes that layout. Unknown containers, malformed JSON structure and parser limitations produce explicit incomplete outcomes. Malformed JSONL lines are counted while scanning continues to the end, yielding “Full manifest profiled · parse findings.”

## Statistics and evidence

Whole-manifest metrics include parsed/object/non-object rows, parse findings, column types and missing values, normalized duplicate records across files, recognized initial inputs, repeated initial inputs and exact interpolated character/token quantiles. Duplicate hashes use a temporary disk-backed SQLite index; rows do not accumulate in memory. Quantiles use integer-length frequency tables. Missing means absent, null or an empty string.

The same pinned diagnostic tokenizer used for the earlier profiles measures all recognized inputs up to 100,000 characters, without model chat templates. Oversized or unrecognized inputs are counted separately. Generic input recognition is not interchangeable with the original schema-specific adapters. Full scanning does not establish task relevance, source-terms approval, reference correctness, benchmark eligibility or model evaluation. Evaluation markers still require imported scored runs.

Only aggregates, file paths, source identities, sizes, hashes and outcome evidence are published. Raw downloads are deleted after each file. Incomplete manifests retain a resumable SQLite index containing hashes and aggregate state, without row contents; the index is deleted after completion and excluded from downloadable report artifacts. The Render process reads stored aggregates and does not install or execute the heavy profiling worker.

## Incremental weekly operation

Completed immutable versions are reused only when revision, profiling code, policy and tokenizer bindings match. Sealed per-dataset aggregate checkpoints survive interruption and are restored through the Actions cache; the last completed database inventory is also checked. Interrupted manifests resume at the next unfinished file, with duplicate hashes, statistics and completed-file evidence committed in one SQLite transaction. An unfinished file rolls back and retries; it cannot partially alter the saved totals. Failed or deferred datasets retry automatically. New revisions receive separate profiles. This avoids repeating full downloads for unchanged completed sources and frees later runs to process unfinished sources after a run-wide budget is reached. Content requests share a resolver gate capped at 180 downloads per minute; HTTP 429 cooldowns apply to all workers, with automatic retries. Hub metadata requests retain their separate 80-per-minute pacer.

`complete` on the **run** means every frozen version has an outcome. It does not imply all sources completed. Dataset outcomes distinguish full scans, full scans with parse findings, deferrals and errors. Incomplete attempts retain explicit partial aggregates and per-file outcomes but never receive full status. The dashboard prefers previous successful evidence for that exact revision over a later failure and shows both provenances.

Resource limits in `config/dataset_full_profiles.json` bound the CPU worker: two workers, 128-row Parquet batches, 2 GiB per downloaded file, 8 GiB per dataset, 32 GiB per run, 20 minutes per dataset and 140 minutes per run. Compressed output is capped at 8 GiB per file; Parquet row groups are capped at 512 MiB uncompressed. Tree, column and individual record limits are explicit. Sources beyond a hard per-file/per-dataset limit remain deferred until worker capacity/policy changes; a weekly retry does not imply those limits have disappeared. Time/run-budget interruptions resume from completed files; one oversized or persistently unsupported file still requires a capacity/parser improvement.

Gated/private sources are not bypassed. Requests remain anonymous and pinned to immutable revisions. The GitHub BFCL source keeps its existing reviewed selected-file coverage; the generic full worker does not assume its HF mirror is equivalent. Unsupported archives and executable dataset code are not run.

## Commands

```bash
pip install -r requirements-previews.txt

# Freeze the retained catalog, scan full manifests and publish verified aggregates:
python -m src.orchestration.full_profile_flow --target hosted

# Run a frozen catalog offline from PostgreSQL, while reading its public source files:
python -m src.orchestration.full_profile_flow --target none --snapshot PATH_TO_CATALOG_SNAPSHOT

# Publish an already sealed inventory without downloading again:
python -m src.orchestration.full_profile_flow --target hosted --report PATH_TO_REPORT
```

Reports and checkpoints live in ignored `data/processed/dataset_full_profiles/`. Publication validates source identities, inventory completeness, manifest checksums, per-file EOF evidence and row-count reconciliation before a transaction. Existing append-only content-profile tables and RLS are reused; no historical migrations change. A publication failure never advances the completed pointer.

Implementation references: [revision-pinned HF APIs](https://huggingface.co/docs/huggingface_hub/en/package_reference/hf_api), [Arrow batch iteration](https://arrow.apache.org/docs/python/generated/pyarrow.parquet.ParquetFile.html), [ijson streaming interfaces](https://pypi.org/project/ijson/).
