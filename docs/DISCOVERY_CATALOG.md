# Weekly discovery and evaluation coverage

The Monday 07:17 UTC GitHub workflow has three source/evidence Prefect jobs: selected
dataset content profiling, historical model development evidence, and public
model/dataset metadata discovery. UVA GPU submission remains manual. No HPC
credentials, login session, continuously running worker or model runtime is
needed by the scheduled catalog job. A fourth CPU preview job follows discovery and selected-file profiling; see [DATASET_PREVIEWS.md](DATASET_PREVIEWS.md).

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
new discoveries receive bounded generic content previews where public passive files are available. Full schema-specific validation and evaluation still require source/terms/adapter review. The model exploration/evaluation Slurm jobs download selected pinned
weights into UVA scratch storage when manually submitted. This keeps large model
storage and GPU execution on UVA. Frozen revisions never advance automatically.

## Readable dataset metadata

Dataset API listings request descriptions, card metadata and source timestamps in
addition to identity/access/popularity. The normalizer retains bounded plain-text
descriptions, human title, language/task/size declarations, split names with
publisher-reported counts, and top-level column names. It does not execute card
code, download dataset rows, infer quality, or sum potentially overlapping
configuration counts. Blank fields stay unknown. Search results can be unrelated;
a profile is not an eligibility approval.

Curated HF source pins receive explicit `dataset_info(..., revision=PIN)` metadata
requests. Current heads are checked separately, so a new README cannot silently
describe an older pinned revision. A failed required metadata request leaves the
refresh partial under the existing promotion rules. Previously retained historical
versions may have fewer metadata fields until observed again; their profile still
shows available evidence and missing fields explicitly. The selected GitHub BFCL
source uses the reviewed source configuration and measured file categories.

The UI binds file evidence by repository identity and revision, including a
source-key mapping for the reviewed GitHub BFCL source. It keeps the HF mirror
separate. Dataset profiles distinguish publisher declarations, selected-file
structural checks, and scored evaluation coverage. See [DASHBOARD.md](DASHBOARD.md).

`config/dataset_reviews.json` fills the existing profile descriptions and information
table with revision-bound source reviews. The 2026-12-05 first pass covers 285
repositories / 311 recorded versions: 22 research candidates, 95 training references,
48 result/artifact collections, 57 outside-scope sources, and 3 existing scoped
reviews. Another 63 need documentation and 23 need access clarification. These are
documentation decisions, not schema-validation passes or model-evaluation approvals.
Existing descriptions and reported metadata are retained; missing fields can be
filled only from that version's source card. No new dashboard tab or section is added.

`python -m src.catalog.reviews evidence` reads public, pinned cards sequentially and
saves resumable evidence under `data/processed/dataset_reviews/evidence/`. It downloads
documentation only, without querying PostgreSQL or executing dataset code. Source
checksums are retained in the review manifest; raw cards stay out of the public
repository. Inspect the evidence before editing decisions, then run
`python -m src.catalog.reviews validate`. A missing card, gated source or schema-only
card remains explicitly deferred. New discoveries and revisions await review;
weekly ingestion never promotes them automatically. Review joins do not alter
stored statistics, adapters, frozen HPC jobs, gold references or scored coverage.

Every recorded version also has an explicit capability disposition in its review:
217 are mapped from documentation or recorded-task evidence, 84 are not applicable,
and 11 await sufficient task documentation or authorized access. These fill the existing Capabilities
column, profile information and publisher aggregate fields. No new tab or section
is added. Each mapping includes its rationale and distinguishes documented tasks,
recorded experiments, synthetic fixtures and publisher-only descriptions. New
revisions and mirrors never inherit these mappings. Keyword matches, storage
formats and parent names do not establish specific task modes.

The shared content vocabulary in `src/catalog/dataset_metadata.py` covers the five
existing scored capabilities plus general function calling, routing, multi-turn
tool use, clarification, agent workflows, coding, retrieval, security, structured
output and planning. Routing alone does not imply argument correctness; sequential
calls do not imply parallel calls. A subset receives only its documented modes.
The profile's measured-capability field uses exact repository/revision scored
evidence, independent of these descriptive labels. Performance rankings retain
their existing five scorer-bound capabilities and require imported scored results;
descriptive mappings cannot add scores or mark any dataset/model evaluated.

`config/dataset_taxonomy.json` defines the project’s shared, versioned category
vocabulary (`agent-capability-groups-v1`): **Function Calling**, **Tool-use Decisions**,
**Agent Workflows & Planning**, **Information Retrieval**, **Coding**, **Safety &
Security**, and **Structured Output**. A dataset can have several tags. The existing
Capabilities column and profile line show these broad tags; detailed modes and
their evidence remain in the existing information table. Publisher summaries count
each member once per broad category, even when several of its modes map there.
Pending sources display **Unclassified**, while sources without a relevant model
task display **Not applicable**; neither is a task category or a zero capability.

The 2026-12-05 follow-up reviewed all 86 previously unclassified versions across
75 repositories. Pinned cards, file listings and bounded first-record inspections
resolved 49 versions to shared capability tags and 26 to Not applicable. Raw
examples remain private; `pinned_data_examples` evidence records retain the source
URL, inspected record count, sample checksum and available byte-range provenance.
This semantic inspection does not replace full structural profiles or establish
corpus-wide correctness. For example, `dusersad12/toolace-function-calls` contains
visible request/argument/response mismatches in inspected records, and
`cccxi/debug_apigen` omits user requests in inspected examples. Their profiles
record these limitations before evaluation use. Commercial Tervel listings use
publisher-only scope, with access and rights limitations retained.

The remaining 11 versions are AgentS4D (AISec-Team), multistep-tool (EdwardSJ151),
five Toolathlon Annoy copies, two dipta007 chain-of-thought variants,
qwen4-pi-agent-sft-v2 (jamesarslan), and code-agent (ming9999). Ten require readable
authorized source content; multistep-tool has resource directories without a
documented prompt/action/reference task. Their existing profiles state the
specific blocker and next review step. No tags are inferred from mirror names.
The mapping is derived from reviewed detailed tags, without dataset-name rules,
parent inheritance, new database columns or changes to scoring. This is our project
taxonomy, not a claim of an external standard. Update its version when category
meanings change so future dataset additions use the same definitions.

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
`src/catalog/coverage.py` -> Dash **Model discovery** and **Dataset explorer**.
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
The dashboard refreshes every 60 seconds. Model discovery provides model evaluation
filters; Dataset explorer combines dataset discovery and coverage with verified-first
ordering and clickable profiles for every version. Both catalogs provide native
column filters, sorting and pagination, without download or export controls. Detailed selected-file
measurements and historical smoke evidence remain available.

After a manual UVA evaluation, export and download reports, then run the validated
[scored result collection pipeline](RESULT_COLLECTION.md). Its existing Prefect
publication updates the same database; catalog coverage needs no checkbox or
separate manual status edit. The currently supported importer binds the original
three-model BFCL pilot; new model/dataset cohorts require explicit execution and
scoring support before their results can be published.

Sources: [HF API listings and revision metadata](https://huggingface.co/docs/huggingface_hub/en/package_reference/hf_api),
[HF dataset card metadata](https://huggingface.co/docs/hub/datasets-cards),
[Prefect flows and tasks](https://www.prefect.io/docs/v3/how-to-guides/workflows/write-and-run),
[GitHub scheduled workflows](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule).
