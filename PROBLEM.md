# Problems we encountered and lessons learned

This is the project incident log, consolidated on **7 December 2026**. “Fixed” describes an implemented change, not a guarantee that every future run succeeds. Historical counts below belong to their incident dates.

## Website and database

| Problem | What we found and changed | Lesson / status |
| --- | --- | --- |
| Supabase egress exceeded the free allowance on 5 Dec | Reported usage was 7.35 GB against 5 GB; a later screenshot showed 8.91 GB. Every browser tab refreshed three snapshots each minute. Full content reports, repeated verification reads and preferred entries exceeded 40 MB per catalog refresh. We introduced SQL-side projections/file-list limits, a shared cache, hourly publication-ID checks, 15-minute browser polling and last-good compressed fallback evidence. | **Fix implemented.** Egress is outgoing traffic, not database size. Exact attribution of the billing total is unavailable. Watch the new daily rate; the cumulative counter cannot decrease. Five open verification tabs amplified requests. |
| The live site became unavailable during that investigation | `/healthz` returned 502 even though it performs no SQL and PostgreSQL was readable. | **Service recovered; exact outage cause unproven.** Quota restriction or process memory pressure cannot be concluded from that observation alone. Keep process/deploy logs as well as usage graphs. |
| Render reported `No module named app` | Render's `app:server` target needed a root importable module. Added root `app.py` exporting the Flask server and kept the repository root as Render's working directory. | **Fixed.** The WSGI target, root directory and deployed commit must agree. |
| Dash reported a missing callback output after a release | Browser-held callback identities and the served release could disagree. Deploying the matching code and reloading the page restored operation. | **Recovered.** Check the deployed commit and reload old tabs after callback changes; health alone does not verify callbacks. |
| Supabase API credentials were confused with a database connection | SQLAlchemy needs a PostgreSQL URI/password, not a Supabase Data API key. Hosted configuration now uses private `DATASET_DATABASE_URL`, Session pooler connectivity and TLS. | **Fixed configuration.** GitHub secrets and Render environment settings are separate. Never put credentials in code, task parameters or chat. |
| Multi-valued capabilities made the business model hard to explain | Added normalized `core` repositories/versions, capability/license junctions and scalar profile observations; synchronized them with ingestion and switched metadata reads to core. Original immutable reports remain evidence. | **Integration implemented.** Normalize business relationships without erasing provenance. Migration ledgers are used controls, not disposable clutter. |
| Cleanup/deployment left stale instructions and too many reports in the source tree | Retired the classroom ingestion path, notebook, unused downloader and screenshots. Consolidated maintained guides; generated reports now have an ignored output location. | **Cleaned locally.** Keep one documented path for each operation. File cleanup does not automatically reduce database egress or process RAM. |
| Updating the public fallback snapshot broke historical count/score tests | The tests implicitly expected an earlier catalog cohort. Pinned that real reviewed cohort in `tests/fixtures/dashboard_reviewed_2026_12_07.json.gz`, while general tests continue using the current production seed. | **Fixed.** Test a fixed historical claim against fixed evidence; let operational snapshots evolve. |
| Dash emits DataTable deprecation warnings | The pinned runtime still supports the existing tables; their presentation is isolated in shared components. | **Future maintenance remains.** Replace the deprecated component and verify its filtering/selection behavior before upgrading to a version that removes it. |
| Model Profiles appeared to show zero completed datasets for every model | Imported BFCL results were present, but the unsorted first page contained only unevaluated discovery checkpoints. Sorted evaluated checkpoints first and clarified exact-revision dataset counts, including reference diagnostics. Removed the redundant score/review columns. | **Fixed locally.** Check pagination and ordering before concluding that imported results are missing; never transfer scores between model revisions. |

## UVA infrastructure and experiment reproducibility

| Problem | What we found and changed | Lesson / status |
| --- | --- | --- |
| `python` was unavailable in the login shell | UVA provides the supported environment through modules and an Apptainer PyTorch image. Python commands run inside that container. | **Working setup established.** Record actual Python/PyTorch/CUDA versions and image hash; the `pytorch/2.11.0` module label did not match the reported PyTorch build. |
| The first preflight exited 1 immediately after module messages | The likely defect was a host-side executable check on a Python symlink whose target exists only inside the container. A local reproduction confirmed that failure pattern. Changed the host check to `venv/pyvenv.cfg`, launched Python inside Apptainer and added startup/error-line logging. The next supplied run passed. | **Fixed for the observed workflow.** Check executables in the environment where they actually run. |
| Full-suite tasks failed with `/home/...` versus `/sfs/gpfs/...` path errors | Apptainer and host aliases resolved the same project differently, breaking the task-plan containment guard before model loading. A separate recovery helper mounts the unchanged frozen bundle at `/agent-evaluation`. Diversity uses its own stable mount. | **Recovery verified; replacement waves submitted.** Use one container-visible root. Do not patch frozen experiments in place. Completion still requires result coverage checks. |
| Queue waits were long and repeated job names looked like reruns | Slurm arrays release bounded waves. Names can repeat while task IDs refer to different model/chunk pairs. `%1` limits concurrency; `JobArrayTaskLimit` is expected for waiting array entries. | **Operational constraint remains.** A 100-task wave is not a 100-row sample. Resume journals and planner counts determine progress; job names alone do not. |
| Jobs could say FAILED despite useful saved progress, or COMPLETED with more work left | Deliberate worker budget pauses can exit 3; infrastructure attempts are bounded. Completed chunks can coexist with pending/exhausted work. | **Handled by resumable journals.** Inspect exit codes, logs and full denominators. Retry infrastructure interruptions, not wrong answers. Never export while relevant writers are active. |
| Model prompts changed with the calendar date | SmolLM3's native template uses `strftime_now`. Froze the reviewed date expression, retained the original template hash and recorded the rendering rule separately. | **Fixed in the extension protocol.** Prompt hashes include hidden template behavior; pin clocks before comparing runs. |
| TaskBench loaded weights, then failed with `Worker tokenization differs from CPU preparation` | CPU preparation rendered publisher tool dictionaries before saving them through a key-sorting JSON writer. Reloading changed dictionary order inside the prompt text. An external recovery restores order from checksum-bound publisher files while retaining all frozen prompt/token checks. New preparations render the saved representation. | **Recovery prepared; UVA execution pending.** Render persisted inputs before freezing measurements. Do not weaken integrity checks or overwrite frozen suites. |
| Finished Slurm waves were mistaken for full experiment coverage | Returned chunks contained only part of the frozen matrix. Validate every expected model/case, retain missing tasks explicitly, and generate resume controls over the original journals. Source refactors also required checksum-bound archived collectors in isolated workspaces. | **Coverage checked per model and dataset.** A stopped queue is not full coverage. Store actual observations rather than empty placeholders, and keep PostgreSQL verification server-side to control storage and egress. |
| A model's metadata and loaded parameter count differed | Qwen3-0.6B reported 751,632,384 parameters while the GPU-loaded unique count was 596,049,920. The difference matched a tied embedding matrix. Both counts and their meaning were retained. | **Accounting discrepancy reviewed.** Record source and counting convention; do not guess size from checkpoint names. |
| Some models loaded but did not meet the chosen non-thinking interface policy | Nanbeige remained deferred because a documented compatible switch was not established. Danube3-500M was also deferred during template/interface review. | **Deferred, not “bad models.”** GPU loading success does not establish protocol compatibility. Never select admission using held-out answer quality. |

## Data quality and interpretation

The old `src.datasets.pipeline --offline` entry point defaulted to the initial BFCL/ToolACE/Glaive file list, even after catalog-wide profiling existed. The bundle now declares dynamic catalog membership and separate reviewed source overrides. Explicit `catalog`/`reviewed` scopes share the existing orchestration and storage paths. Catalog runs freeze `resolved_bundle.json`; offline catalog replay clearly identifies saved evidence and cannot silently fall back to the small reviewed bundle.

Audit coverage was easy to misread as a quality pass. General checks also skipped sources outside the model-task review scope, and quality scanning had stricter file/time budgets than full profiling. We separated coverage, findings and check applicability, added general whole-record duplicate checks across accessible supported sources, and raised bounded scan budgets. Unsupported schemas and non-tool references remain distinct from incorrect data. **A completed audit can contain findings; a deferred audit does not prove poor data.** Updated counters appear only after a new scan/publication.

| Problem | What we found and changed | Lesson / status |
| --- | --- | --- |
| Early dataset profiling covered only the reviewed bundle or samples | Added catalog-wide full-file scanning, checkpoint reuse, explicit exclusions/deferrals and one database-wide reporting path, including the original three sources. | **Pipeline expanded; coverage remains explicit.** “Full” is bounded by declared files, adapters, access and resources. A sample must never be labeled full. |
| Source handling contained a BFCL-only GitHub head/card path and a three-name profiling switch | Replaced repository branches with `DatasetSource`, configured provider paths, reusable schema declarations and configurable answer joins. Dashboard identities and labels now come from configuration or explicit stored repository IDs. | **Generalized without rewriting history.** Keep integrity checks for every source. Provider transport and input shape are reusable; benchmark-specific scoring still needs explicit reviewed semantics. |
| Many row/token/repetition measurements were missing | Separated unsupported formats/inputs, access failures, missing tokenizer evidence, parser errors, resource bounds and unattempted files. Recognized rows can still lack recognized task inputs. | **Diagnosis implemented; some gaps remain legitimate.** Missing is not zero. Never use answer text as a substitute input or silently truncate data. |
| One full-profile source contained invalid JSON | For `probityai/agent-evidence-vectors`, all 18 bytes of a pinned `trust.json` file were retrieved and a standard parser rejected them. Other completed files retained 4,996 scanned rows. | **Failure identified, not repaired.** Preserve partial coverage; do not call a failed manifest complete or assume the file's intended purpose. |
| A profiling run raised `UnicodeEncodeError` | A bounded prefix from `agent-distillation-hf/paper-urls-v2-glm-53-opencode-124-traces` did not reproduce the error. The exact record/stage remained unknown. | **Unresolved.** Isolate the offending record before changing encoding or fingerprints; keep earlier usable evidence. |
| Several repositories returned `RepositoryNotFoundError` | Five recorded lookups failed before any file was scanned. Anonymous failure did not establish deletion, privacy or a gate. | **Access cause unresolved.** Preserve the observed error without claiming an unsupported explanation. |
| Generic schema checks could mistake publisher dialects for malformed data | BFCL/ToolACE type spellings and unsupported references need explicit adapter treatment. Unsupported structures are now distinguished from demonstrated malformed data. | **Classification improved; unsupported cases remain.** Metadata, structure and semantic reference correctness are different levels of evidence. |
| Wider overlap and split checks were missing | Added whole-file byte mirrors, exact request/context overlap, observed split overlap and bounded lexical near-duplicate checks, backed by disk checkpoints. | **Implemented with limits.** Similar text does not prove equivalent examples, complete contamination coverage or independent datasets. |
| Completed audit scopes dropped from 197 to 5 after scope expansion | The new method audited 20,737 files but exhausted 90 minutes; 30,211 files were deferred. File ordering concentrated work in a few large repositories, and the chart showed only the newest run. Added dataset turns, a per-dataset time allowance, persistent visit order, audit-only continuation, and separate earlier-scope coverage. | **Fix implemented; new coverage requires another audit.** Preserve compatible checkpoints and label older methods separately. More files checked does not imply more complete dataset scopes. |
| Dataset tags, model families, licenses and sizes had review gaps | Added shared capability taxonomy, exact-version evidence reviews and supported family mappings. Unknown or conflicting declarations stay explicit. | **Review process implemented; gaps can remain.** Repository names, architecture and parent models do not prove a family, parameter count or inherited license. |
| Response-selection scores were poor across models | Pilot inspection found both strict JSON/interface failures and wrong choices. Added a separate complete-response likelihood protocol with class diagnostics and baselines; preserved old scores. | **New method prepared; better results not guaranteed.** Chance is 25%, majority baseline 35.46% on the full split. It contains no direct-answer gold cases. This follow-up is exploratory, not a fresh untouched holdout. |
| Performance views risked inconsistent categories or misleading comparisons | Shared the capability taxonomy across profiles/performance, retained genuine zeros, withheld missing/conflicting/incomplete results, and separated samples, revisions and training diagnostics. | **Analytical rules implemented.** Model count alone does not establish validity; never invent a global score across incompatible measurements. |

## Experiment naming

Runs accumulated names based on model count, dataset count and coverage stage. A shared `src.evaluation.experiment` entry point and `config/experiments.json` now use neutral `experiment-NNN` aliases for preparation, UVA controls, collection and publication. Historical runner schemas and frozen paths remain compatibility details; their scientific identities are never renamed or merged.

## Rules to reuse

1. Measure the cause before changing providers, deleting history or increasing budgets.
2. Keep frozen inputs, original returns, answer keys and applied migrations immutable.
3. Design resumable work and explicit missing states before launching large scans or GPU arrays.
4. Record the source, scope, denominator and protocol beside every claim.
5. Check the live release and its real pages after deployment; local success is a separate fact.
6. Keep unresolved causes visible. A workaround or pipeline completion is not proof that every issue is solved.

The previous detailed guides/reports are preserved in ignored `data/processed/documentation_archive/`. Scientific/runtime manifests and private returned results remain at their original paths. See [the main README](README.md) for current operating guides.

## Evaluation storage growth

Progressive imports copied all previously observed cases into each new collection. The case table reached roughly 385 MB of a 460 MB database. Migration 015 uses lossless compressed, content-addressed assessments and integer membership links, retaining historical collections and unchanged scores. Its resumable migration checks every replacement against sealed backups before retiring duplicate rows. Future imports reuse assessments automatically. Ordinary deletes alone do not guarantee smaller disk files; the migration vacuums empty tail pages before dropping the verified-empty legacy table.

Verified on 2026-12-10: storage fell from 459.6 MB to 213.4 MB (54% less), while retaining all 30 collections and 421,644 case memberships. The dashboard’s 162 evaluation measurements were unchanged.

Slurm spool paths also affected the TaskBench recovery helper: the copied batch script could resolve its resource directory inside Slurm’s spool. Recovery workers now receive the original resource directory explicitly. New model workers likewise receive their frozen root as an argument; focused tests emulate execution from a spool directory.

A progress export stopped when a listed scratch journal could not be opened.
The exact cause of the file's absence was not established. The exporter now uses
bounded retries, reports persistently missing records as unavailable evidence,
and preserves checksum/corruption checks. Interrupted exports can resume verified
chunk archives instead of discarding earlier snapshots. Workers remain untouched;
missing evidence never counts as a completed model outcome.

The first six-model expansion collected no scores because its frozen configuration
declared `scope` but omitted the legacy collector's `interpretation` report field.
The archived collector's captured stderr was also hidden by a subprocess error.
Collection now verifies the original files before deriving report prose from the
frozen scope/terms through an isolated compatibility adapter, whose identity is
recorded in the report. Scoring, runtime and request checks remain unchanged.
Future preparation includes this field before freezing; failures expose the
collector's actual error instead of only its exit status.

Larger progress imports also exposed repeated full scans in the finalized-case
consistency lookup. Migration 016 adds a concurrent partial hash index on item ID;
PostgreSQL still rechecks equality and every integrity comparison remains active.
The initial index used about 8 MB. A separate network interruption was recovered
by reconnecting and resuming immutable collection IDs rather than deleting or
overwriting saved results.
