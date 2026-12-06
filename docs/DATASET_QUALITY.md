# Broader CPU dataset quality audit

The audit extends the original six-file schema-specific bundle without changing
its measurements, reference checkers, frozen UVA inputs, or model scores. It uses
the retained exact-version catalog and sealed full-profile manifests. All known
whole-file SHA-256 values participate in byte-mirror detection, including sources
whose content is unavailable or outside the project's task scope.

Content auditing covers supported files in candidate, training-reference, existing
review and documentation-pending datasets. It reads whole files to EOF, not a row
sample. Other dataset purposes, gates, absent manifests, unsupported formats,
parser failures and resource limits remain explicit outcomes. A completed file
scan is not evaluation approval or proof of correct reference answers.

## Run or resume

Install the CPU environment from `requirements-previews.txt`. The audit needs no
GPU runtime or model weights. Run against a full-profile artifact:

```bash
python -m src.orchestration.profiles quality \
  --profiles PATH/TO/FULL_PROFILE_RUN/report.json --target none
```

The adjacent `input.json` supplies that run's frozen catalog. To use a saved
dashboard/catalog snapshot instead, add `--snapshot PATH`. Original selected-file
units join automatically only when their canonical source and exact revision are
present in that catalog. Their category labels are not guessed to be data splits.

The standalone entry point uses the same scanner and supports additional cached
source directories:

```bash
python -m src.datasets.quality --profiles PATH/report.json \
  --snapshot data/sample/dashboard_snapshot.json.gz

# No remote content requests; unavailable files remain explicitly unmeasured:
python -m src.datasets.quality --profiles PATH/report.json \
  --snapshot data/sample/dashboard_snapshot.json.gz --offline
```

Completed content checks live in ignored, disk-backed SQLite checkpoints under
`data/processed/dataset_quality/checkpoints/`. The cache identity includes policy,
scanner/checker code and JSON Schema/JSON/Parquet dependency versions. Each parser
format has a separate content-analysis identity: identical CSV/TSV bytes do not
automatically have identical parsed meanings. File completion, input fingerprints,
candidate indexes and near-pair checks commit together. An interrupted or failed
file rolls back completely; reruns preserve earlier successful files.

The default policy allows 8 GiB of requested content per run, 512 MiB per file,
one hour per run, ten minutes per file and a 4 GiB fingerprint index. Small files
run first. Deferrals never become sample estimates or zero scores. Temporary
downloads are deleted; raw prompts, answers and tool arguments are never stored
in the fingerprint index or published. Hashes can still identify known public
inputs, so local fingerprint databases stay out of Git, website responses and
downloadable workflow artifacts.

## Definitions

| Check | Meaning and limits |
|---|---|
| Message structure | Recognized conversation containers, roles and textual user prefixes; unsupported multimodal/other shapes remain counted |
| Tool schemas | Named tool definitions, duplicate names and supported JSON Schema parameter structures; native dialects such as BFCL/ToolACE `dict`, `float` or `tuple` remain unsupported, not mislabeled malformed |
| References | Presence, supported JSON tool-call parsing, offered function names and argument-schema compatibility; natural-language/other references remain unverified |
| Schema references | `$ref` schemas and unknown declared drafts remain unavailable; no external schema fetching or tool execution occurs |
| Byte mirrors | Identical recorded whole-file SHA-256 across repositories; matching complete supported-file content multisets are also reported, independently of filenames |
| Exact requests | NFC text with collapsed whitespace, preserving case and user-message order; system prompts, tools and reference answers are excluded |
| Request/tool contexts | Exact requests plus the recorded tool representation; this stricter overlap is reported separately and is not complete-example equivalence |
| Split overlap | Shared distinct requests across observed JSON/row split labels or file-associated splits, within one exact dataset version |
| Near requests | Case-folded Unicode word five-shingles; bottom-eight hashed shingles retrieve candidates, then their complete hashed-shingle sets must have Jaccard similarity at least 0.85 |

Split provenance distinguishes intrinsic JSON/row labels, inferred filenames,
single publisher split declarations and unknown labels. Configuration-to-file
mapping is not independently approved: a train/test match is a review finding,
not automatically proven train/test leakage. Same-repository version history is
reported separately from cross-repository overlap. Duplicate physical exports
do not multiply shared-unique-request denominators.

Near matching is approximate candidate retrieval followed by exact Jaccard
verification over hashed shingles. Inputs shorter than twenty words, inputs with
more than 8,192 word shingles, more than 256 retrieved candidates per input, and
the one-million near-pair cap are explicit measurement limits. Candidate caps
mean incomplete recall. Paraphrases, translations and semantic duplication are
not measured. No observed match is not proof of independence or contamination
absence. Matching bytes do not establish common licensing or authorship.

The generic reference checks do not join arbitrary answer-key files to questions,
infer abstention gold rules, or replace the reviewed source-specific checkers.
Publisher schemas may use dialects this audit cannot validate. Findings describe
only the supported representations and recorded scopes.

## Reports, publication and dashboard

Each run writes `report.json`, `DATASET_QUALITY_REPORT.md`, dataset findings and
exact/split/near-overlap CSVs below a dated ignored output directory. The sealed
report preserves source versions, file outcomes, policy/dependency provenance,
coverage and unavailable reasons. `latest_complete.json` means the inventory run
finished; per-dataset/file statuses still determine content coverage.

Publish an already generated report without rescanning:

```bash
python -m src.orchestration.profiles quality --target hosted --init-db \
  --report data/processed/dataset_quality/RUN_ID/report.json
```

The additive quality table stores one compact aggregate display payload per run;
full file manifests and fingerprint databases remain pipeline artifacts/local
checkpoints. Supabase row-level security has no browser policies. The website
reads the latest compact payload, detects publication changes through a scalar
run ID, and joins findings only to the same repository revision. Existing profile
validation tables show the results; no new tab or download feature is added.

The shared database-wide report incorporates the same published audit. Its
original fifteen exact-input comparisons retain their original definitions;
broader request-only/context comparisons remain explicitly separate.

The existing Monday 07:17 UTC GitHub workflow runs the Prefect quality flow after
full profiling and before database-wide reporting. It consumes that workflow's
sealed artifact, restores/saves the private fingerprint cache, and publishes only
compact aggregates to PostgreSQL. `report_only=true` skips the quality scan as
well as the other source jobs. This CPU stage neither submits nor modifies UVA
jobs. Workflow changes take effect after they are published to the default branch.

Implementation references: [JSON Schema validator behavior](https://python-jsonschema.readthedocs.io/en/stable/validate/),
[Hugging Face split/file configuration](https://huggingface.co/docs/hub/datasets-data-files-configuration),
and [SQLite transaction control](https://docs.python.org/3/library/sqlite3.html#transaction-control).
