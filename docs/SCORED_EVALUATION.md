# Experiments: one workflow for every run

An **experiment** specifies models, datasets/tasks, input scope, generation settings and scoring rules. Those are properties, not different experiment types. Use neutral IDs such as `experiment-001`; the workflow stays the same as coverage grows.

## Existing experiments

| ID | Models | Scope |
| --- | ---: | --- |
| `experiment-001` | 10 | One shared 200-input BFCL comparison |
| `experiment-002` | 10 | Five sources, 500 eligible inputs per source |
| `experiment-003` | 10 | Remaining eligible records in those sources, reusing experiment-002 |
| `experiment-004` | 14 | Three additional task protocols; four additional models on existing comparisons |
| `experiment-005` | 6 additional | All nine existing tracks, with unchanged frozen inputs and scorers |

`config/experiments.json` maps these names to the existing frozen workspaces. Original internal schemas, filenames and checksums stay intact so running jobs and returned results remain verifiable. Model bridges retain the original comparison's display name; they do not become a duplicate scientific sample.

The dashboard uses these same aliases. Scores still distinguish source revision, frozen inputs and protocol; renaming does not merge results. Unregistered comparisons are labeled explicitly rather than assigned a misleading registered ID.

## Inspect and prepare locally

```bash
python -m src.evaluation.experiment list
python -m src.evaluation.experiment show experiment-004
```

To prepare a new experiment, supply a reviewed configuration and a new ID in the pinned CPU preparation environment:

These commands record the existing build. Choose a new ID and reviewed configuration for another cohort.

```bash
.venv-evaluation/bin/python -m src.evaluation.experiment prepare experiment-005 \
  --config PATH_TO_REVIEWED_CONFIGURATION.json
```

The configuration owns model revisions, datasets, tasks and sample/context rules. The shared entry point selects the compatible versioned implementation. If the configuration reuses an earlier input/result workspace, register that workspace and use `--reuse experiment-NNN` where required. `--online` is available for the implementation that explicitly supports online source preparation.

New artifacts go under `data/processed/experiments/experiment-NNN/`, with an `experiment-NNN-upload.tar.gz` alias and matching checksum. No GPU jobs or database writes occur during preparation. Reusing an existing ID/output is rejected. Existing artifacts are never relocated or rewritten.

## Upload and run on UVA

Generate the same control interface for any registered experiment:

```bash
python -m src.evaluation.experiment hpc-script experiment-004
```

This prints the neutral archive/checksum and a `controls/` directory containing `experiment.sh` and `path_recovery.sh`. The archive is linked without repacking or duplicating its bytes. Upload the two archive files and both control scripts to a directory such as `$HOME/experiments/experiment-004` on UVA.

From that directory:

```bash
sha256sum -c experiment-004-upload.tar.gz.sha256
tar -xzf experiment-004-upload.tar.gz
bash experiment.sh --root "$PWD" setup
bash experiment.sh --root "$PWD" submit smoke --test-only
bash experiment.sh --root "$PWD" submit smoke
```

`smoke` applies to experiment-004's required fourteen-model GPU gate. Its scored tracks are `when2call_likelihood`, `structured_rag` and `taskbench`, followed as capacity permits by the six configured `bridge_*` tracks. Other experiments accept their configured dataset/model keys. Inspect `show` first; smoke correctness is never model admission evidence.

After the required smoke checks pass, the submission interface is always:

```bash
bash experiment.sh --root "$PWD" submit TRACK --test-only
bash experiment.sh --root "$PWD" submit TRACK
```

The control detects the extracted frozen layout and delegates to the original verified scripts. For experiment-003 it automatically uses stable-path recovery. Keep the controls at their uploaded location while submitted jobs are active. If an experiment is already uploaded/running elsewhere, generate the controls locally and upload only those two scripts; point `--root` at the existing upload instead of extracting another copy or submitting duplicates.

Waves are scheduling units, not dataset samples. Current bounded runners default to at most 100 tasks per wave and one concurrent task per array; each task handles a model/chunk. Repeat the same track command only after its previous wave stops. Require no pending or exhausted work before claiming complete coverage.

For a small mixed batch, `scripts/hpc/submit_balanced.sh` reads a generated
`batch.tsv` beside it and caps the total at 100 GPU tasks across all tracks,
rather than 100 per track. Its package includes the existing path/tokenization
recovery controls. Native planners select only unfinished chunks; active waves
are skipped. Each invocation writes a submission receipt. Batching changes
scheduling only; datasets, models, scoring and full-coverage requirements stay frozen.

For the existing TaskBench upload's JSON-key-order failure, use the separate
`taskbench-recovery` resource folder and `recover_taskbench.sh submit` for subsequent
TaskBench waves. Its CPU check validates one input per domain for every model; each
GPU worker still checks every input against the original frozen prompt/token hashes.
It uses the existing planner, journals and collector without replacing frozen files.
Other tracks keep their usual controls. New preparations render the persisted shared
descriptions, preventing this mismatch.

The selected account is `uvads-graduate-orientation`, QoS `class`; queue waits and actual limits are controlled by UVA. Monitor from its terminal:

```bash
squeue -u "$USER"
sacct -j ARRAY_ID --format=JobID,State,ExitCode,Elapsed,MaxRSS
```

## Return, collect and publish

While jobs are still active, use the separate progress exporter instead of the
native export command below. Build its small upload with
`python -m scripts.hpc.export_progress package`; upload/extract its archive and
checksum, then run `bash export-progress/export_progress.sh` on UVA. Deployment
paths are configured in `config/hpc_returns.json`. It snapshots immutable terminal
journals (including truncations/timeouts), skips active records, and never locks
or changes workers. Download the printed timestamped archive and checksum,
verify/extract locally under `data/raw`, then run
`python -m scripts.hpc.export_progress collect data/raw/evaluation-progress-TIMESTAMP`.
This validates native chunk checksums and delegates to the same frozen scorers,
preserving full denominators and incomplete coverage. It does not publish scores.
If an export stops midway, run the updated helper with `--resume-latest` to reuse
its checksum-verified chunk archives. Missing journal files receive bounded
retries and are recorded as unavailable; corrupt evidence still stops the export.
Resumed archives retain their earlier capture point. Run without the flag for a
fresh snapshot that includes subsequent progress in those chunks.

Legacy expansions missing report `interpretation` text use an isolated,
provenance-recorded adapter to derive it from their frozen scope/terms. Submitted
configuration bytes, answers and scoring modules remain unchanged.
PostgreSQL schema initialization also applies migration 016's concurrent equality
lookup index to compact case storage; it changes import speed, not scoring rules.

After the relevant writers stop:

```bash
bash experiment.sh --root "$PWD" export
```

Download the printed return folder, including all archives, checksums and inventory, into a private local directory such as `data/raw/experiments/experiment-004/`. Keep internal return filenames unchanged.

```bash
python -m src.evaluation.experiment collect experiment-004 \
  --returns data/raw/experiments/experiment-004
```

Use `--track KEY` to collect one track. For experiment-003, also provide `--reuse-returns PATH_TO_EXPERIMENT_002_RETURNS`; its frozen reuse relationship is checked by the underlying collector. For experiment-001, the return directory must contain all three original execution archives.

Archived task experiments collect in an isolated temporary source workspace using
their checksum-bound runner and scoring dependencies. Current source edits do not
replace frozen scoring code; private environment files and model weights are not
copied. Validated bundles return to the usual scored-results directory.

Collectors retain the existing integrity gates and produce the same `data/processed/scored_results/COLLECTION_ID/bundle.json` shape. Review a validated complete bundle, then:

```bash
python -m src.evaluation.experiment publish \
  --bundle data/processed/scored_results/COLLECTION_ID/bundle.json --target hosted
```

Publication uses the existing Prefect flow. Render must also have any required metric-reader code deployed. Publishing database scores does not deploy application code or automatically submit another job.

Partial collections can publish progress, but incomplete model/task scores remain
unavailable and do not displace completed comparisons. The database stores observed
case records; expected counts and missing cases remain explicit in report summaries
and sealed local bundles. PostgreSQL verifies each inserted page server-side to avoid
transferring all case assessments back across the database connection.

## Interpretation rules

- Pin models, data, templates, runtime and scorer; use matching inputs/settings across compared models. Preserve gold locally. Size bounds are study choices, not UVA policy.
- “Full” covers declared eligible source files/tasks, not every upstream row. Coverage reports record exclusions. Glaive, ToolACE and APIGen reference-call results remain diagnostics.
- Wrong, malformed and truncated outputs are final outcomes. Retry bounded infrastructure interruptions only. Exit 3 can be a resumable pause; Slurm COMPLETED alone does not establish full coverage or correctness.
- Response likelihood, generated-choice accuracy, JSON conformance and plan-graph match are different measurements. The latter two do not establish semantic answer truth or real-world tool success.
- The When2Call likelihood protocol is a separate exploratory follow-up: 25% four-choice random and 35.46% majority-class baselines; no direct-answer gold cases. Preserve earlier scores and inspect class diagnostics.
- Missing or conflicting results stay unavailable. Do not pool incompatible protocols, overlapping samples, related families or training diagnostics into an invented overall ranking.

See [PROBLEM.md](../PROBLEM.md) for failures and lessons. The original workspaces and archived documentation remain available for historical reproduction; new operators need only this workflow.

## Current full-coverage upload

`config/evaluation_expansion.json` adds six pinned checkpoints. Its CPU preparation
reuses the archived worker/scorer bytes and every eligible parent input. It rejects
a new model that cannot fit that scope instead of dropping inputs. Publisher key
order is persisted before tokenization. No weights or GPU inference run locally.

```bash
.venv-evaluation/bin/python -m src.evaluation.experiment prepare experiment-005 \
  --config config/evaluation_expansion.json --reuse experiment-004 --online
.venv-evaluation/bin/python -m src.evaluation.expansion package \
  --config config/evaluation_expansion.json \
  --prepared data/processed/experiments/experiment-005
```

The generated `evaluation-followup-upload.tar.gz` contains recovery controls for
unfinished prior tracks, six `submit_MODEL.sh` wrappers, and `new_models.sh`
(`setup`, `submit all`, `status`, `export` via its underlying controller).
At the top level use `bash new_models.sh submit all`. Each new model has 61,042
inputs over 614 chunks; the array split is a scheduling boundary. Every scored
array depends on that model's successful infrastructure smoke. Repeating commands
after jobs stop schedules only unfinished chunks; exhausted retries remain explicit.
The recovery helper inspects live UVA journals and skips active waves.

Slurm copies batch scripts to its spool. Worker arguments therefore carry the
actual frozen root and recovery-resource directory explicitly; they never derive
those locations from the copied script. Return collection and publication use the
same `experiment collect experiment-005` and compact-storage pipeline as earlier runs.
