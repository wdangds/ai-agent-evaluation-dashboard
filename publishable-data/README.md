# AI agent evaluation: study data

This is a frozen, assessment-level data release for the AI Agent Evaluation Dashboard.
It combines attributed publisher metadata with our capability annotations, dataset
measurements, audit findings and model-evaluation observations. The accompanying
code lives in the parent repository. The live dashboard is a changing presentation;
these archives preserve the dated evidence described in `manifest.json`.

Snapshot: **14 December 2026, 17:23 UTC**. The captured database has **468 dataset
versions**, **621 model versions**, **2,388 profile observations** and **312 dataset
reviews**. Evaluation evidence covers **20 model versions**, **53 historical
collections**, **642,727 distinct assessments** and **1,062,371 membership links**.
Two additional validated local collections are separate supplementary material.
See `summary.json` for machine-readable counts and their units.

## What to download

Download **all ZIP parts for the groups you need** from the
[versioned GitHub Release](https://github.com/wdangds/ai-agent-evaluation-dashboard/releases/tag/study-data-2026-12-14)
and save them in this folder's `archives/` directory. ZIPs are Release assets rather
than Git-tracked application files. Each part is an
ordinary independent ZIP, not a split ZIP volume. Extract them into one directory.
The contents are UTF-8 JSON Lines: one JSON object per line, preserving numbers,
booleans, nulls and nested evidence without flattening lists into comma-separated text.

| Archive prefix | Contents | Origin |
| --- | --- | --- |
| `catalog-` | Repository/version identities, publisher-reported facts, license declarations, source attribution and discovery history | Third-party factual metadata, organized by this project |
| `annotations-` | Capability taxonomy, assignments, dataset documentation reviews, model-family grouping and evidence citations | Project annotations; source citations retained |
| `measurements-` | Normalized profiles, complete stored profiling evidence, file manifests, scan failures and compact audit summaries across runs | Project measurements derived from source material |
| `detailed-reports-` | Available local full profiling, audit/overlap and database-wide reporting documents | Project artifacts; historical runs remain separate |
| `row-diagnostics-` | Available per-row fingerprints and issue records, deduplicated by source artifact hash | Project diagnostics; no original row text |
| `exploration-history-` | Available earlier model-discovery facts and candidate-review documents | Attributed factual metadata and project reviews |
| `evaluations-` | Frozen sample/protocol definitions, collection reports, per-model summaries and planned item identities | Project experimental design and measurements |
| `assessments-` | Distinct decoded per-case assessments, stored once | Project measurements |
| `memberships-` | Links from collections/model results to assessments | Project provenance; links are not independent new experiments |
| `engineering-` | Initial infrastructure checks, including their verification status | Development evidence, not benchmark scores |
| `supplementary-` | Validated local collections not present in the dashboard database at capture time | Separate unpublished experimental history |
| `provenance-` | Configurations, software/schema migration fingerprints and control records | Project processing metadata |

`manifest.json` lists every archive, member, row count and checksum, the capture date,
published collection count, local-only collections, transformations and limitations.
`schema.json` records column types, primary keys and foreign keys for database exports.
`excluded-materials.json` inventories the source directories represented or excluded.
Archive member timestamps are fixed for reproducible packaging; use the recorded
observation/run dates rather than ZIP timestamps for analysis.

## What is original here

Original benchmark questions, conversations, tool definitions, reference answers and
model checkpoints belong to their upstream publishers. Our contribution is the
versioned curation, classification, profiling, auditing and computational evaluation
observations. Reported facts and project interpretations should be distinguished in
any downstream analysis. A model family assignment or capability tag is an annotation,
not a demonstrated performance result.

Original publisher prose is omitted from catalog projections. Credentials and private
host paths are excluded or redacted. Where a report has been projected/redacted, its
original identifier/hash still identifies the **source** document; use the archive and
member hashes in this release to verify the **released** representation.

## Units and joins

- A repository can have multiple immutable revisions. `version_id` identifies one
  repository/revision, not a scan or experiment.
- A profile observation describes one version and declared measurement scope. Several
  observations can refer to the same source across runs. Do not count profiles as
  distinct datasets or assume all profiles scan an entire upstream repository.
- A collection is one validated return snapshot. Historical collections overlap.
  `public.evaluation_collections` joins to `public.evaluation_model_results` using
  `collection_id`; a model-result key is `(collection_id, model_key)`.
- `collection_case_memberships` joins to a model result using that composite key, and
  to `case_assessments` using `assessment_sha256`. These replace the database's internal
  integer membership IDs with portable keys while retaining all associations.
- `evaluation_items` identifies planned items by `(freeze_id, item_id)`, including items
  that were not observed. Item identifiers are source/preparation identifiers; they
  are not assertions that examples across datasets or experiments are independent.
- `schema.json` describes the other table relationships. Source metadata/review joins
  use `version_id`; capability assignments can have several rows per version.

## Common measurement fields

| Field | Meaning / unit |
| --- | --- |
| `rows_scanned` | Rows actually inspected within the recorded scope |
| `complete_scan`, `coverage` | Scope-completion evidence; completion is not a quality judgment |
| `input_tokens_p95`, `initial_input_tokens.p95` | 95th percentile under the recorded tokenizer and input-recognition method |
| `repeated_input_rows`, `duplicate_initial_input_rows` | Repeated recognized inputs after the first occurrence, under that method |
| `repetition_denominator`, `recognized_input_rows` | Inputs eligible for the repetition calculation; preserve the denominator |
| `state` | Captured/unfinished outcome; completed, truncated and timeout are distinct |
| `model_key`, `item_id`, `category` | Model alias, source/preparation item identity and scorer-specific task category |
| `passed`, `parseable` | Scorer correctness and parsing outcomes; false is a real outcome, not missing data |
| `error_type` | Structured error/failure classification, where recorded |
| `input_tokens`, `output_tokens` | Token counts for the recorded model/tokenizer |
| `generation_seconds` | Measured generation duration in seconds; inspect first-generation flags before comparing timing |
| `peak_cuda_allocated_bytes`, `peak_cuda_reserved_bytes` | PyTorch CUDA memory measures in bytes; not total system RAM or energy |
| `attempt_count` | Recorded infrastructure attempts, not quality-based retries |
| `first_generation_in_process` | Marks first-generation timing conditions within a worker process |
| `record_sha256`, `output_sha256` | Original journal/output fingerprints; hashes do not recover the response text |
| `assessment_sha256` | Canonical hash of the original assessment fields, excluding this added hash column |
| `freeze_id`, `scorer_id`, `protocol_id` where present | Identify the declared inputs, scorer and comparison conditions |
| `expected_cases`, `captured_cases`, `complete` | Fixed denominator, captured coverage and whole-collection completion |

Null means unavailable/not applicable/unobserved according to the associated reason,
not zero. Keep access restrictions, unsupported inputs, resource limits, scan errors
and not-yet-attempted work separate. Definitions and tokenizer bindings can differ
between historical methods; do not pool their distributions silently.
Profile token lengths are not necessarily the lengths of rendered model prompts.
Assessment hashes use the project's sorted-key UTF-8 Python JSON serialization in
`src/evaluation/execution_bundle.py`, excluding the added assessment hash column.

Training-reference diagnostics are identified separately from evaluation datasets.
Partial evaluations retain their full planned denominators and must not be presented
as completed benchmark scores. Preserve source revision, input scope, scorer, runtime
and generation settings when comparing models. Overlap analysis is bounded by its
reported inventory/method; a near match is not proof of equivalent examples.

## Included history and excluded raw material

All database collections at capture time are reconciled against their locally sealed
bundles. Assessments are deduplicated, and historical membership links are retained.
Additional validated local collections have their own supplementary archive and are
not added to the dashboard totals. Detailed reports include the local artifacts that
exist at build time; complete artifacts for remote-only GitHub runs may need separate
retrieval, while their stored database evidence is included here.

This release does **not** redistribute benchmark example text, gold-answer text,
checkpoints, tokenizer assets, raw generated responses, Slurm logs, credentials or
working SQLite caches. Upstream source identities/URLs and declared licenses are
provided for attribution and reconstruction. Download permission recorded by the
pipeline is not redistribution clearance.

Codex assisted with code and documentation. Capability and family annotations follow
the project's configured, source-cited review process. This release contains no
inter-rater agreement measurements or claim of independent expert annotation.

`restricted/` is a **local-only, Git-ignored** convenience index of original raw
and processed source artifacts, linked without duplicating their bytes. It is not part of this public
release. Do not zip/upload the entire working folder including that directory.
Raw prediction text needs a source/content/terms review before a separate release.
Consequently, the public assessments support analysis of recorded outcomes but do
not, by themselves, permit independently rescoring every prediction. This boundary
must be disclosed in a data article; this folder is not a claim of editorial acceptance.

## Verify and use

After downloading the ZIPs, run this from the folder on macOS:

```bash
shasum -a256 -c SHA256SUMS
```

With GitHub CLI, download all ZIPs from the repository root:

```bash
gh release download study-data-2026-12-14 --repo wdangds/ai-agent-evaluation-dashboard \
  --pattern '*.zip' --dir publishable-data/archives
```

From the repository root, verify every archived row count/member hash and every
assessment identity without database access:

```bash
python -m src.publication verify --output publishable-data
```

Read a part without extracting it:

```python
import json
from zipfile import ZipFile

with ZipFile("publishable-data/archives/assessments-001.zip") as archive:
    with archive.open(archive.namelist()[0]) as stream:
        first_observation = json.loads(next(stream))
        print(first_observation)
```

Build another release into a **new** directory; never overwrite a cited release:

```bash
python -m src.publication snapshot --cache .cache/publication/NEW-SNAPSHOT
python -m src.publication build --cache .cache/publication/NEW-SNAPSHOT --output NEW-RELEASE
python -m src.publication verify --output NEW-RELEASE
```

Snapshotting is read-only. Case data are reconstructed from validated local sealed
bundles instead of bulk-downloading the PostgreSQL payload tables. The database cache
is private and ignored by Git; rebuilding archives does not require another database read.
For another release, copy/update this README and the license, refresh the summary and
release links, and create a new immutable GitHub release. Regenerate the ER schema
documentation before snapshotting if project tables have changed.

## License, citation and publication

Project-generated measurements and annotations are licensed under **CC BY 4.0**;
see `LICENSE.md`. Third-party source material retains its own terms, attribution and
restrictions. The dataset license does not relicense upstream corpora or checkpoints,
and it is separate from software licensing in the accompanying repository.

Cite the dataset title, project contributors, capture/release date, immutable Git tag
or commit, and repository URL. The manifest gives the source code commit and builder
fingerprint; the commit/tag containing this folder identifies this release. No DOI is
claimed. A journal submission should add the final author list and deposit this
version in an appropriate repository with a persistent identifier. The dashboard's
download buttons can remain absent: research-data access is provided separately here.
