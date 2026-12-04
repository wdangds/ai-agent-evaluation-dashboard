# Next work while Hermes waits: dataset review and profiling

Prepared December 3, 2026. Hermes remains an independent pending GPU check; none of the source review, CPU profiling, database work or evaluator unit checks below requires that job to finish.

Implementation update: the multi-dataset source/profiling pipeline and additive database schema are now implemented and tested. See [DATASET_PIPELINE.md](DATASET_PIPELINE.md) and [the generated report](DATASET_PROFILE_REPORT.md). The historical plan below predates that implementation; the official BFCL scorer and frozen pilot remain pending.

## What we have

- SmolLM2 and Granite have passed synthetic GPU smoke tests; these are not benchmark scores. The third smoke model is Hermes/Mistral 7B.
- The local dataset catalog contains 299 repository IDs, all `unreviewed`; it has metadata, not computed row-level profiles. It includes many BFCL derivatives/results, but **does not contain the author-associated `gorilla-llm/Berkeley-Function-Calling-Leaderboard` repository**. This illustrates why newest-first keyword results need curated source seeds.
- Discovery, metadata transformation, PostgreSQL loading, card enrichment and canonical identity review exist under `src/datasets/`. A GitHub collector, content profiler, BFCL adapter/scorer and versioned profile/result schema do not yet exist. Database state has not been verified in this work.
- `config/dataset_pilot_sources.json` now records the first source-review candidate and explicit unknowns. It is a planning manifest, not a completed extraction, data download or eligibility decision.

## The next concrete deliverable

Build **one reproducible BFCL dataset profile and data sheet from pinned inputs**, with a traceable route into PostgreSQL. This advances both project objectives: descriptive dataset analysis and the task inputs for the scored model pilot. Complete this small path before expanding to many dataset adapters.

### 1. Verify and bind BFCL sources

Use the author-associated [HF dataset](https://huggingface.co/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard) and the [GitHub repository linked by the official leaderboard](https://github.com/ShishirPatil/gorilla/tree/main/berkeley-function-call-leaderboard). Collect metadata from both APIs; save URLs, response timestamps, resolved revisions and artifact hashes. Join them to one canonical `bfcl` identity. Their exact file/version equivalence must be checked, not assumed.

The [official leaderboard](https://gorilla.cs.berkeley.edu/leaderboard.html) links reproduction commit `f7cf7359b7ac615a0b294831c5ba2bc95ee4a000`; this is a candidate baseline, not a claim about the latest release. Review its data/code terms and actual category/gold/evaluator layout before approving a source revision. Broad discovery should also gain curated seeds and deeper pagination; training derivatives, translations, mirrors and result dumps need separate source labels.

The HF card declares Apache 2.0 and describes category files as JSON Lines. It explicitly discourages `datasets.load_dataset`; its Viewer is unavailable. Plan for pinned file parsing rather than depending on Viewer rows or installing `datasets` into the smoke environment. The HF card and current leaderboard describe different release histories, so record which version each statement concerns. [HF loading instructions](https://huggingface.co/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard)

Acceptance: an immutable source manifest lists applicable terms, exact input/gold files and evaluator revision, or explicitly records an unresolved check. Content downloads remain disallowed in the planning manifest until those checks are recorded.

### 2. Implement CPU profiling and its first data sheet

Compute, for each pinned category/config/split:

| Measure | Required definition |
|---|---|
| Coverage | Full scan or sample; source counts, successfully parsed rows and rejected rows |
| Schema | Field types, missing required fields, malformed JSON, stable-ID uniqueness |
| Task structure | Category, tools per item, required arguments, conversation turns where applicable |
| Length | Character p50/p90/p95/max; tokenizer-based counts with tokenizer revision |
| Duplication | Exact normalized duplicate rate and category/split overlap; document normalization |
| Evaluation readiness | Gold-label coverage, evaluator availability and offline/environment requirements |

Keep publisher-reported counts separate from computed counts and unknowns separate from zero. Preserve rejection reasons and original row identifiers. Summarize statistics in JSON/CSV plus a readable data sheet generated from those artifacts. Do not use model outputs to choose easy tasks.

### 3. Validate the scored evaluator before GPU use

Implement the four agreed pilot categories: `simple_python`, `multiple`, `parallel`, `irrelevance`. Map the exact upstream files/category meanings at the chosen revision. Test deliberately correct calls, wrong arguments, extra calls, empty calls, invalid JSON and valid JSON with the wrong envelope. The Granite smoke response demonstrates why JSON syntax, required schema and semantic tool correctness need distinct checks.

Use the pinned official BFCL evaluator where applicable; label custom diagnostics separately. Establish the prompted output adapter before freezing the sample. After deduplication, input validation and context checks with all three pinned tokenizers, select the shared 200 examples using the accepted hash-selection rule in `config/evaluation_policy.json`. Reserve 512 output tokens under the 8192-token budget. Full-context GPU memory validation and final model/terms review remain prerequisites for scored execution.

### 4. Persist the first dataset profile in PostgreSQL

Add versioned migrations for pipeline runs, source versions/files, dataset categories/splits, profile measurements and review evidence. Load one reviewed BFCL profile through the pipeline into local Docker PostgreSQL. Replay it to demonstrate idempotency and verify joins/counts; then connect hosted PostgreSQL. The current seven-table metadata schema is not yet a versioned profile/result store.

Acceptance: a statistic can be traced from database row to profiler version, source revision and input hash. Database records should point to large artifacts rather than embed weights or full predictions.

## Order after the first path works

1. Finish Hermes and the common-context resource checks; freeze the scored pilot inputs/settings and run the three-model BFCL pilot.
2. Review a broader set of author-maintained dataset seeds; retain a broad descriptive catalog while growing runnable adapters deliberately.
3. Import evaluation artifacts, failures and denominators alongside dataset profiles. Use arrays for the measured model/dataset jobs.
4. Build the Dash dataset explorer and result views against database queries.
5. Automate a successful manual pipeline weekly, with change detection and an approved UVA submission/collection bridge. Queue submission and result collection must remain separate so the web/orchestrator does not wait for GPU availability.

No new API extraction, content profile, database migration, hosted resource or schedule was executed by this planning update.
