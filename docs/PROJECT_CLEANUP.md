# Project cleanup — 2026-12-05

The later 2026-12-06 database normalization is documented in
[DATABASE.md](DATABASE.md). Its `core` schema and generated ER diagram supersede
the earlier diagram; the historical maintenance measurements below are retained
with their original date.

This cleanup is local preparation for the dashboard release. It does not publish
code, deploy Render, or change the weekly workflow or submitted UVA jobs.

## Changes made

- Separated the seven direct web dependencies in `requirements.txt` from CPU
  pipeline tools (`requirements-pipeline.txt`) and development tools
  (`requirements-dev.txt`). Render's existing build command remains valid.
- Removed the unused model-storage bind mount from the app container. Docker
  excludes local caches, tests, documentation, submission scripts and non-web
  requirements. Gunicorn uses the root `app:server` entry point with one worker.
- Removed the obsolete smoke-model section from the dashboard's public seed,
  local cache, refresh loader and snapshot exporter. Older saved cache files are
  accepted with that section discarded. Scientific results remain in the catalog.
- Deleted disposable Python/test/lint caches and the old `sshleifer/tiny-gpt2`
  downloader demonstration, which is outside the evaluation cohort.
- Consolidated 12 byte-identical profiling indexes using hard links. Each
  completed run retains its original file path and exact bytes; duplicate copies
  now share storage. Only completed profile `row_index.jsonl` files qualify.

Project disk usage measured with `du -sk .` changed from 4,167,384 KiB to
3,978,072 KiB: **184.9 MiB less**, before subsequent checks recreate small caches.
Completed profile artifacts changed from 215,184 KiB to 33,240 KiB.
These are filesystem accounting measurements, not a claim about process RAM.
The existing development environments remain necessary for pipeline work.

## Database findings and maintenance

The Supabase database was approximately **35.0 MiB** at audit time. Its 19 public
project tables all support discovery, profiles, evaluation evidence or migrations.
The local database had nine project tables. The earlier 7.35 GB Supabase usage
was database **egress**, not stored size; deleting history cannot refund that
transferred data. Existing bounded SQL projections and shared caching address it.

Both databases received ordinary `VACUUM (ANALYZE)` to maintain reusable space
and query statistics. This does not force physical shrinking or take an exclusive
table lock as `VACUUM FULL` would. No schema changes or row deletions were needed.
Counts before and after maintenance matched, including:

| Supabase evidence | Rows retained |
| --- | ---: |
| Unique dataset profile versions | 6 |
| Profile run history / run-unit links | 9 / 54 |
| Discovery runs / checkpoint observations | 7 / 4,627 |
| Content profile runs / entries | 5 / 1,513 |
| Evaluation collections / model summaries / case assessments | 2 / 13 / 2,600 |
| Smoke bundles / model versions | 1 / 3 |

The six profiles are already normalized and shared across repeated runs. The
checked profile/model/sample tables had **zero unreferenced versions**. Profiling
run reports have distinct signatures. Old content-profile evidence can be the
best completed scan even when a newer attempt fails; discovery history supplies
first/last observation dates. These are used records, not abandoned duplicates.
The small smoke bundle remains deployment provenance, independently of its
removal from the website cache. The scored collections retain earlier evidence;
the leaderboard deduplicates overlapping evaluations instead of adding them.

## Repeatable local cleanup

```bash
.venv/bin/python scripts/clean_project.py          # preview allowlist
.venv/bin/python scripts/clean_project.py --apply  # execute
```

The command avoids raw caches, evaluation directories, answer keys, virtual
environments and database data. It only consolidates exact, completed profile
indexes and removes the explicit disposable-directory allowlist. Completed
profile indexes are immutable evidence: run the profiling pipeline to create a
new run rather than editing an old index in place, since hard-linked copies
share their bytes. Repeating cleanup is safe and reports no further index copies.

## Verification

The two running evaluation suites' archives, gold files and frozen Python files
were hashed before and after cleanup: **398 files unchanged**. The web entry point,
layout, health route, model catalog and performance charts were exercised with
pipeline/development libraries blocked from import. The saved analytical summary
remained 10 models, one scored dataset, four supported capabilities and 2,000
comparison cases.

The focused cleanup, cache, navigation, performance, dashboard and legacy pipeline
checks passed: **40 tests**. Ruff and Gunicorn configuration checks also passed.

Private detailed inventories and maintenance counts are saved under
`data/processed/cleanup/`, which is excluded from Git and deployment images.
No database credentials are included in those reports.

## Architecture follow-up

The subsequent maintainability refactor removed seven obsolete root script
wrappers and two unused class-example CSVs, consolidated dataset display helpers
and both catalog profiling flows, and introduced shared OOP service boundaries.
Model/dataset inventories and new sample denominators are now configurable.
The expansion path was checked with 12 models, six sources and matching full
extension returns; the complete suite passed 274 tests. See
[architecture and extension instructions](ARCHITECTURE.md) for the current code
map, configuration contract and retained legacy collectors. This follow-up made
no hosted data/schema changes and was not published or deployed.
