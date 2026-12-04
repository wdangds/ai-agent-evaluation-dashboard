# Dataset bundle pipeline

One CPU command processes the complete configured bundle:

```bash
python -m src.datasets.pipeline
```

Run from the local project root. Use the existing project environment, or create a separate Python 3.12 environment and install `requirements-profiling.txt`. No GPU, Torch, model weights, paid API key or Hugging Face login is needed for the default bundle. Raw inputs occupy approximately 310 MB before metadata/cache overhead. Large profiling jobs should not run on a UVA login node; this initial bundle was run locally.

## Stages and bundle contents

`config/dataset_bundle.json` is the runtime source of truth. It records immutable commits, purpose, selected files, formats, adapters, pinned license evidence and a diagnostic tokenizer. The earlier `dataset_pilot_sources.json` remains a historical planning document; it does not control this pipeline.

1. Validate the complete bundle configuration before downloading data.
2. Fetch anonymous HF/GitHub API metadata, compare the latest available revision with the pinned revision, and retain API evidence.
3. Verify license-document hashes and access state, then fetch bounded content files with retry/backoff and timeouts. The default file limit is 384 MiB.
4. Stream JSON arrays/JSON Lines, validate rows, retain issue positions and source IDs, and compute each profile. Two worker threads process units by default.
5. Compare normalized initial-input hashes across all successful units; write one report, CSV, data sheets, indices and source/code snapshots.
6. Optionally load all run/profile records transactionally into PostgreSQL. Promote `latest_complete.json` only after successful optional DB loading; failed runs retain their own reports without replacing that pointer.

| Canonical dataset | Purpose | Content in the bundle |
|---|---|---|
| BFCL | Evaluation candidate | Four V4 categories from pinned author GitHub code: simple Python, multiple, parallel, irrelevance; paired gold files for the first three |
| ToolACE | Training | Released conversation file |
| Glaive function calling v2 | Training | Released conversation file |
| xLAM/APIGen | Training | Metadata only; API reports gated access |

The author-associated BFCL HF repository is an additional metadata source for **the same benchmark**, with a different release inventory. It does not increase the canonical dataset count or replace the selected GitHub V4 files. Sources and selected files are not independent benchmarks. No source here is automatically approved for scored model evaluation.

The bundle's pinned source cards/repository license were inspected for local research profiling; their hashes and attribution URLs are retained. Raw datasets remain gitignored. xLAM content is not downloaded or accessed using another account/token.

## Measurements and validation

- Full scan of every selected file: rows seen, JSON parse failures, structurally valid/invalid rows, field/type coverage, native-ID duplicates and reference coverage. Source file coverage is distinct from coverage of all categories in a benchmark.
- Row validation checks message/tool container structure. Required-argument diagnostics check list/property structure and references to nonexistent properties. Original rows are not repaired or dropped from the accounting denominator.
- Native BFCL IDs join to its pinned gold alternatives; orphan/missing IDs are recorded. Irrelevance uses the explicit category no-call rule. Training reference coverage means an assistant response exists, not that it is a correct executable answer.
- Character/token length distributions use p50/p90/p95/max on structurally valid rows; each distribution reports its own denominator. Tool and message counts and required-argument counts are also profiled. Tokenization uses the pinned SmolLM2 tokenizer without special tokens on serialized initial messages plus tools. These are diagnostic lengths, not rendered model-context bounds.
- Initial-input duplicates exclude later assistant responses; record duplicates cover the source row except its ID. Hash normalization applies NFC, collapses text whitespace, sorts object keys and preserves list order. Exact matches cannot establish semantic overlap or model contamination. Near-duplicate/language detection is not implemented.
- ToolACE tools are parsed from JSON embedded in system text. Glaive tool JSON and transcript role markers are parsed with documented heuristics; these adapters do not execute tool-call strings. Source-row positions provide revision-bound training-row IDs.

The per-unit status `validated` means these structural checks passed, **not semantic dataset correctness**. `needs_review` preserves measured quality findings. `error` records an unavailable/incomplete source. The overall pipeline status is `completed`, `completed_with_findings` or `failed`. Default exit codes are 0 for completed profiling (including findings), 1 for failures; `--strict` returns 2 for findings. Row-specific problems appear in `issues.jsonl`. A JSON array syntax failure prevents calling its file scan complete.

Official BFCL scoring, argument-value correctness, source version equivalence, known model-training exposure, common rendered-context checks and the frozen 200-example pilot remain separate work. This pipeline does not run models or generate benchmark accuracy scores.

## Run, replay and inspect

```bash
python -m src.datasets.pipeline --workers 2
python -m src.datasets.pipeline --offline --workers 2
# Treat measured data-quality findings as a failed validation gate:
python -m src.datasets.pipeline --offline --strict
```

Online mode checks source heads but keeps the reviewed pins. New upstream commits are flagged for review; a weekly run does not silently change the evaluation dataset. Offline mode forbids HTTP requests and checks cached file hashes. Changed or missing cache entries fail visibly. `--skip-tokens` leaves token statistics unknown for a quick development run and creates distinct profile identities.

Outputs live under `data/processed/dataset_profiles/<UTC-run-id>/`:

- `report.json`, `report.md`, `summary.csv`: combined profiles, source evidence, revision changes, definitions, versions and exact overlap counts.
- `bundle.json`, `profiler_source/`: the actual bundle and profiler code used by that run.
- `source_evidence/`: pinned/latest API response bodies retained with the report, including weekly workflow artifacts.
- `<unit>/data_sheet.md`, `issues.jsonl`, `row_index.jsonl`: metrics, rejected/flagged row positions and normalized content hashes.

Raw API/file artifacts and hash metadata live under `data/raw/dataset_profiles/cache/`. Metadata refreshes retain previous response bodies by content hash. The latest-complete pointer records its status, so findings remain visible. Save reports/index artifacts to durable storage before moving to production; a local path is not a hosted artifact URL.

## PostgreSQL

Use your intended database's `DATABASE_URL` through the environment or local `.env`; credentials are never printed by the pipeline. For local Docker PostgreSQL, start the existing `db` service with `docker compose up -d db` and use its configured host port (5433 by default).

If `.env` uses Docker's internal hostname `db`, host Python cannot resolve it. To load the saved complete bundle from the Mac terminal without changing `.env`, start the existing container and use the dedicated loader:

```bash
docker compose start db
docker compose ps db
python -m src.datasets.profile_database --local-compose --init-db
# Repeat to verify that the stored totals stay unchanged:
python -m src.datasets.profile_database --local-compose
```

The loader reads Docker's actual published port, changes only the in-memory host/port, retains the configured database/credentials, and verifies every stored run/profile link. It does not extract/profile again or print connection credentials. `--local-compose` refuses to reroute a hosted database configuration. With no override it can load a saved bundle into an explicitly configured hosted PostgreSQL database. Use `--report PATH` to select an older saved report; otherwise it follows `latest_complete.json`.

First initialize the additive profile schema and load:

```bash
python -m src.datasets.pipeline --offline --init-db --load-db
```

Subsequent runs use `--load-db`. A saved report can be loaded without extracting/profiling again:

```bash
python -m src.datasets.pipeline --load-db --load-report data/processed/dataset_profiles/RUN_ID/report.json
```

Migration `migrations/001_dataset_profiles.sql` adds only `dataset_profile_migrations`, `dataset_profile_runs`, `dataset_profile_versions` and `dataset_profile_run_units`. It does not alter the seven legacy tables. The recorded migration checksum detects edited applied migration files. Future schema changes need a new migration and migration-runner extension; this is an initial additive migration, not a full Alembic framework.

Each attempt has a run ID. Profile identity binds source specification, content/gold hashes, profiler code and tokenizer. Replaying the same run cannot duplicate rows; unchanged profiles can be linked from later runs. Conflicting evidence under an existing run/profile identity aborts the transaction. Failed/partial runs can be retained for audit, while successful unit profiles remain inspectable. The larger dataset discovery catalog is not automatically approved or loaded into the old canonical registry by this command.

Validation used an isolated PostgreSQL 16 container: applying the migration twice and loading the same report twice preserved one run/six profiles/six links; a deliberately conflicting profile rolled back its newly inserted run. SQLite regression tests cover the same behavior. The existing project/hosted database was not used for this test; initialize your intended persistent database with the command above.

## Weekly operation

December 4 update: [ORCHESTRATION.md](ORCHESTRATION.md) records the now-verified Supabase connection, additive RLS migration, saved-bundle replay and complete online Prefect Cloud refresh. The weekly workflow now invokes `src.orchestration.dataset_flow` with `requirements-orchestration.txt`; GitHub remains the weekly clock, with optional Prefect Cloud monitoring. It reads `DATASET_DATABASE_URL` rather than substituting the local database URL. The raw profiling CLI above remains available.

`.github/workflows/dataset-profiles.yml` supports manual dispatch and Monday **07:17 UTC** (02:17 EST / 03:17 EDT). It runs this same CLI, caches public pinned inputs, limits overlapping workflow runs and retains reports for 30 days. It uploads failure reports too. It does not commit generated data or push model jobs.

The Supabase migration has been applied and manual publication verified. The repository secret `DATASET_DATABASE_URL` enables transactional hosted loading; without it, the workflow produces report artifacts only. `PREFECT_API_URL` and `PREFECT_API_KEY` retain weekly task states in the existing Prefect Cloud workspace. The workflow and required source were merged through PR #1; all three secrets are configured. The first GitHub-hosted manual run succeeded on December 4, 2026, and published a third run to Supabase. The cron is active; its first scheduled Monday execution is still to be observed. See the verification record in `data/manifests/orchestration_validation_2026-12-04.json`.

## Verification and results

The initial live API/full-content run and an offline replay completed with findings across all six units. All **53 project tests** and source lint/format checks passed. PostgreSQL 16.16 migration/replay/rollback and preservation of ten API response bodies were verified; evidence is in `data/manifests/dataset_pipeline_validation_2026-12-03.json`. See [DATASET_PROFILE_REPORT.md](DATASET_PROFILE_REPORT.md) for generated numerical findings and [the pipeline tests](../tests/test_dataset_profiling.py) for malformed input, duplicate IDs/gold, access/evidence gating, cache corruption, bounded downloads, offline replay, partial failure and transaction rollback checks. API metadata and source bytes were retrieved; no model inference was run for profiling.
