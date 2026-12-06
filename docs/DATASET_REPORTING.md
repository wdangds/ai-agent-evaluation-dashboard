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
| `missing_measurements.csv` | Mutually exclusive primary reasons for each missing measurement, with investigation/retry actions |
| `scan_attempts.csv` | Last recorded attempt per immutable version, including alternate versions, retained evidence and scan diagnosis |
| `input.json.gz` | Compact aggregate-only input for offline reproduction |
| `manifest.json` | SHA-256 of each generated artifact |

Reports are generated through the operator CLI and CPU pipeline only. The public
dashboard displays profiles and statistics without download buttons, CSV/table
export controls or report-download callbacks.

## Weekly execution

The existing Monday 07:17 UTC workflow runs `agent-dataset-database-report` after
selected-file profiling, catalog discovery, full supported-file profiling and
the [broader CPU quality audit](DATASET_QUALITY.md).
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
profiles reflect the publications available when generated.

## Interpretation

### Metadata review follow-up

The [metadata review report](METADATA_REVIEW_REPORT.md) inventories outstanding
dataset documentation/access reviews and model family, size and licensing gaps.
It describes a saved catalog cohort joined to current exact-version reviews;
ancestor evidence records are not additional dashboard model versions.

```bash
# Resume bounded anonymous metadata/card collection for unresolved catalog versions:
python -m src.catalog.metadata_evidence

# Regenerate the review summary without network or database requests:
python -m src.catalog.metadata_evidence --report-only --publish-report
```

Evidence stays in ignored operator storage under `data/processed/metadata_review/`.
Only reviewed declarations, pinned source URLs/hashes and plain-language findings
are published in the existing configuration files. Collection does not approve
reviews automatically. Existing source configurations retain the reviewed
ancestor graph; family lineage never transfers model sizes, licenses or scores.
Conflicting parent-version declarations are not resolved by iteration order.

Weekly model discovery now reads declared GGUF totals as well as Safetensors
totals, with a distinct source label. Missing totals stay unknown; filenames,
parent sizes and active-MoE sizes are not substitutes. Reviewed publisher-series
rules apply to future metadata refreshes. Review prose and source-document lists
are joined from configuration by the dashboard rather than duplicated in every
new weekly database entry; catalog reports retain the review configuration hashes.

Dataset access findings distinguish confirmed gates, unavailable anonymous
requests and public metadata. Externally licensed listings identify when no data
is hosted on the Hub. A training-reference disposition describes declared format
and inspected content; the explicit documentation gaps still govern provenance,
split, reference and terms follow-up. These reviews do not validate gold targets
or change UVA job bundles, imported scores or the website's download restrictions.

### Measurement interpretation

Repository, immutable-version and file-profile counts are distinct. One preferred
version per repository contributes to the overview; all retained versions remain
inventoried in JSON. Scope and purpose remain separate when summarizing profile
values. Quantiles and repetition rates are not pooled across files or datasets.
Per-profile token-p95 distributions are not distributions of every individual
input token length. Physical rows are not globally unique benchmark questions.

Zeros are retained as measurements; missing values are not converted to zero.
Missing row, token-p95 and repeated-input values receive evidence-based reasons
through `src/datasets/measurements.py`, shared by the profile UI and report. No
additional database queries or source scans are needed to classify stored
evidence. Weekly reports automatically refresh the reason counts and per-version
investigation inventory. The missing counts reconcile separately for each metric;
scan-attempt counts concern versions, not preferred file profiles.

Gated access, anonymously unavailable repositories, unsupported files/containers,
input recognition gaps, resource bounds, parser/encoding failures and unattempted
sources are distinct. A Hub not-found exception does not prove deletion or private
access. A JSON/encoding exception does not by itself prove malformed source data.
Scanned rows without recognized inputs retain their row counts. Artifact/outside-
scope documentation decisions explain task-input metrics that may remain
unavailable; other input shapes require an explicit reviewed mapping and rescan.
Column names alone never establish a valid input adapter. Older token-skip counts
combine absent tokenizer and length skips; the reason stays uncertain unless the
stored length distribution proves the cap was exceeded. No silent truncation,
substitution of answers as inputs, automatic access bypass or blanket budget
increase is performed. Failed files do not contribute partially scanned rows;
completed-file aggregates and prior successful exact-version evidence survive.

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

## Investigation of recorded scan failures (2026-12-06)

The original full-profiling artifact from [workflow run 47468714889](https://github.com/wdangds/ai-agent-evaluation-dashboard/actions/runs/47468714889)
was inspected separately from the compact dashboard projection. The projection
shows only the first 50 file outcomes and can omit the failing file. The original
artifact's aggregate `report.json` was read with bounded byte ranges without
downloading its checkpoint databases. These observations do not change stored
measurements or claim a successful rescan:

- `probityai/agent-evidence-vectors`: the failing pinned file is
  `vectors-aci/deployments/violates-aci-ser-001/trust.json` at revision
  `670511c0db3ae7d69b70a029308cd29b4423ea19`. All 18 bytes were retrieved;
  the standard JSON parser also rejects it at character 2. This confirms an
  unsupported/malformed JSON source file, rather than a download-size limit.
  The path suggests a negative test fixture, but intent has not been established.
  Its failed file is rolled back; 4,996 rows from completed files remain a
  **partial** manifest observation, not the size of the full repository.
- `agent-distillation-hf/paper-urls-v2-glm-53-opencode-124-traces`: the recorded
  failure is `UnicodeEncodeError` on `episodes/teacher/train-0of3.jsonl`, revision
  `d41665ec349882c83b8657da183b5687cfd1c21d`. A bounded 2 MiB prefix contained
  17 complete JSONL records that did not reproduce the fingerprint encoding
  failure. The exact offending record and whether it fails fingerprinting or
  tokenization remain unresolved. Do not replace invalid text silently, alter
  canonical fingerprints, or call this a resource/access failure. Preserve the
  earlier sample until an isolated reproduction and reviewed rescan succeed.
- Five `RepositoryNotFoundError` attempts have no failed-file outcomes because
  repository lookup failed before scanning. Their access/deletion/rename cause
  is unresolved; they are classified as unavailable sources rather than gated
  sources or parsing failures.

Input recognition is intentionally unchanged by this investigation. Existing
quantiles, duplicate fingerprints, complete checkpoints, schema-specific profiles
and evaluation artifacts retain their original definitions and identities.
Recoverable schema gaps are listed per profile in the generated report, together
with observed columns and the existing documentation decision. Reviewed task
adapters must define what counts as an initial input before new metrics are
computed; expanding a field-name allowlist alone is not sufficient validation.
