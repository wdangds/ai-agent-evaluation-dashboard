# Automatic database-wide dataset reporting

The report generator reads the same compact PostgreSQL projections, exact-version
reviews, preferred versions and profile adapters used by Dataset Profiles. BFCL,
Glaive and ToolACE use this shared path automatically. Their existing weekly
schema-specific profiling remains the producer of their richer measurements;
generic discovery diagnostics do not overwrite those checks or become validation
passes. No dataset-specific reporting code or manually edited numeric tables are
needed.

## Run

```bash
# Read published aggregates once; no source downloads, database writes or GPU jobs:
python -m src.datasets.reporting --target hosted

# Local Docker PostgreSQL:
python -m src.datasets.reporting --target local-compose

# Replay a saved aggregate input without network/database access:
python -m src.datasets.reporting --snapshot PATH/input.json.gz

# Regenerate the two repository documentation files from current database evidence:
python -m src.datasets.reporting --target hosted --publish-docs

# The former three-dataset export entry point delegates to the same generator:
python scripts/export_dataset_profile_report.py --target hosted

# Run the report through the existing CPU Prefect orchestration module:
python -m src.orchestration.profiles report --target hosted
```

Each invocation writes a new directory below `data/processed/dataset_reports/`
and promotes `latest_complete.json` only after all files are written. Input,
rendering or database failures retain the previous complete report. Published
source identifiers are checked before and after database reads; concurrent
publication causes a retry instead of silently combining changing inputs.
Credentials are resolved privately, and operational errors omit their details.

## Outputs

| File | Contents |
|---|---|
| `DATASET_PROFILE_REPORT.md` | Catalog counts, completeness, purposes, shared capabilities, distributions by scope and purpose, quality findings, recorded overlap and definitions |
| `DATASET_PROFILES.md` | One shared sheet template per preferred dataset, retaining all its selected file profiles and provenance |
| `summary.json` | Machine-readable dataset inventory, metadata, metrics, completeness, statistics, source publications and reporter/input checksums |
| `datasets.csv` | One row per preferred repository version |
| `profiles.csv` | All preferred profiles, with denominators, schema findings, reference presence and character/token/tool/turn distributions where measured |
| `completeness.csv` | Available, missing and total values for each metadata or measurement field |
| `input.json.gz` | Compact aggregate-only input for offline reproduction |
| `manifest.json` | SHA-256 of each generated artifact |

The dashboard's **Download database report** button produces the same bundle as a
ZIP from its already delivered snapshot. It covers all datasets regardless of the
table filters, performs no SQL or source requests, and adds no tab. Its source
freshness is the dashboard snapshot's freshness. The existing filtered CSV export
continues to work.

## Weekly execution

The existing Monday 07:17 UTC workflow runs `agent-dataset-database-report` after
selected-file profiling, catalog discovery and full supported-file profiling.
The job reads published database evidence, including retained earlier successes
when a later source attempt failed. Source publication IDs/timestamps and latest
attempt counts distinguish that situation; a report is not a claim that every
scan succeeded. GitHub retains the `dataset-database-report-RUN_ID` artifact for
30 days. Longer-lived copies should be archived separately.

To regenerate only the report, without starting discovery, profiling, model
downloads or UVA work:

```bash
gh workflow run dataset-profiles.yml \
  --repo wdangds/ai-agent-evaluation-dashboard -f report_only=true
```

Scheduled runs use the normal complete pipeline. Report generation does not
commit files back to GitHub or trigger a Render redeployment. The checked-in
Markdown files are a dated generated edition; weekly artifacts and dashboard
exports reflect the publications available when generated.

## Interpretation

Repository, immutable-version and file-profile counts are distinct. One preferred
version per repository contributes to the overview; all retained versions remain
inventoried in JSON. Scope and purpose remain separate when summarizing profile
values. Quantiles and repetition rates are not pooled across files or datasets.
Per-profile token-p95 distributions are not distributions of every individual
input token length. Physical rows are not globally unique benchmark questions.

Zeros are retained as measurements; missing values are not converted to zero.
A recorded documentation decision may still be pending or access-deferred.
Generic scans do not supply schema-validity or gold-correctness results. Declared
metadata stays distinct from observed columns and measured counts. Training
assistant-response presence stays distinct from gold answer correctness.

The original six profiles retain their exact distributions, issue counts,
reference rules and 15 recorded pairwise exact-input overlaps. Other pairs are
unmeasured. All datasets use the same sections even when those richer metrics
are unavailable. Revisions/hashes appear in provenance and machine-readable
exports rather than display titles.

The compact read model limits file listings to 50 entries and observed-column
names to 100; whole-manifest row/file counts retain their stored denominators.
This report is a reproducible analytical read model, not an ingestion, scoring or
source-integrity-verification input. Raw examples, answer keys, predictions,
model weights and database connection strings are not report artifacts.
