# Collect scored results while keeping GPU jobs separate

The user reported these submitted arrays pending on December 4, 2026:

| Array | Models | Planned cases |
|---|---|---:|
| 23918736 | SmolLM2, Granite | 400 |
| 23919346 | Hermes | 200 |

This is a historical user observation, not live Slurm polling. Leave the queued
jobs in place. `config/evaluation_collection.json` binds their exact two execution
IDs to one frozen sample and an explicit three-model cohort. The queue is outside
Prefect/GitHub Actions; no worker spends hours waiting for a GPU.

## What is ready before results exist

```bash
.venv/bin/python -m src.evaluation.collection --plan
```

This verifies the private frozen artifacts and both upload directories, lists
the submitted job IDs and reports **600 planned cases**. It does not create scores
or connect to the database. Keep the private frozen/upload artifacts; a public
Git clone alone lacks benchmark questions, gold and tokenizers by design.

The additive scored-result schema can be initialized without importing any cases:

```bash
.venv/bin/python -m src.evaluation.result_pipeline --schema-only --target local-compose
.venv/bin/python -m src.evaluation.result_pipeline --schema-only --target hosted
```

Use a running Compose database for the first command and the existing private
Supabase Session pooler configuration for the second. Credentials are resolved
privately. Initialization creates five new tables, records migration checksums,
and enables Supabase RLS with no browser policies. It preserves the dataset and
development-evidence tables and inserts **zero scores**.

| Table | Contents |
|---|---|
| `evaluation_result_migrations` | Schema and RLS migration checksums |
| `evaluation_samples` | Immutable frozen sample/method/source definition |
| `evaluation_collections` | Versioned complete or partial cohort reports |
| `evaluation_model_results` | Pinned model/execution links and category summaries |
| `evaluation_case_results` | Per-item outcomes, quality assessments, timing and provenance hashes |

Raw prompts, answer keys, generated text and model weights are not stored in these
tables. Preserve the returned private archives separately so provenance hashes
can be checked against the original journals. Hashes provide integrity checks;
they do not independently authenticate that a remote job executed the code.

## When the UVA jobs stop

Check occasionally from a UVA login shell:

```bash
squeue -u "$USER"
sacct -j 23918736,23919346 --format=JobID,State,ExitCode,Elapsed,MaxRSS
```

Inspect each task's logs if it failed. A runner wall-budget pause exits 3 and can
resume from saved cases; the existing runbooks explain resubmission. Do not submit
duplicates while tasks are pending/running. Export only after the relevant tasks
have stopped, so the archive does not race an active writer.

Export the two executions separately on UVA:

```bash
cd "$HOME/agent-evaluation-upload/agent-scored-evaluation"
bash scripts/hpc/export_evaluation.sh

cd "$HOME/agent-hermes-evaluation-upload/agent-scored-evaluation"
bash scripts/hpc/export_evaluation.sh
```

Each helper prints its results archive and checksum. Download all four files
through Open OnDemand into the Mac project's ignored `data/raw/evaluation_returns/`
folder. Check their SHA-256 digests with `shasum -a 256` against the supplied
checksums. Use one current archive per execution; overlapping snapshots are
rejected instead of silently overwriting completed predictions.

## One collection flow for all three models

From the Mac project root, after downloading both result archives:

```bash
.venv/bin/python -m src.orchestration.evaluation_flow \
  --archive data/raw/evaluation_returns/agent-evaluation-results-2b38ac41fc5304756be4f700ce4c0ca39db710be54be76d4915ce21451abc531.tar.gz \
  --archive data/raw/evaluation_returns/agent-evaluation-results-a89f0a4fc0a36621bb261a119be7067c208cd5445a9dc8fb00b2134c60058822.tar.gz \
  --target hosted
```

The CPU-only Prefect flow runs three stages:

1. Extract into fresh bounded staging; reject traversal, symlinks/hardlinks,
   unknown execution/model roots, duplicate files and oversized archives. Verify
   the execution/frozen/gold/journal bindings and score using the pinned matcher.
   Check compatible actual runtime versions, container, GPU, attention and common
   generation settings across the two executions. Native special token IDs can
   differ between models. No generated tool call is executed or repaired.
2. Reconcile all 600 model/item records against the exact ordered IDs/categories.
   Keep unseen/infrastructure outcomes explicit. Recompute fixed category
   denominators and withhold overall model accuracy for incomplete coverage.
   Save an immutable collection, then persist and verify it in one transaction.
3. Promote the local latest-complete pointer only after successful publication
   and only when every model has all 200 captured outcomes. A later partial import
   cannot replace the completed database comparison. Database retries do not
   regenerate predictions or rescore different outputs.

Files are saved under `data/processed/scored_results/<collection_id>/`.
Repeated imports of identical files are idempotent. New archive bytes or new
coverage create another auditable collection. Previously finalized outputs may
not change within the same model execution. Database failures roll back the
collection and leave the previous complete pointer intact.

Use `--target none` for validation/scoring only, or `--target local-compose` for
local PostgreSQL. `--init-db` can initialize missing tables before publication.
Replay a saved validated bundle with `--saved-bundle PATH` to retry database
publication without collecting again. A returned directory may be used instead
of archives with `--results PATH`.

No actual scored results existed when this pipeline was prepared. Synthetic
regression fixtures stay in temporary test databases and are never published to
Supabase. Current weekly profiling/development-evidence flows remain unchanged.
This collection flow is manually triggered on the machine holding the private
inputs; it has no new weekly schedule and is not automatically connected to the
remote HPC filesystem. Prefect Cloud observes it when the existing Cloud settings
are active; otherwise Prefect uses its local API.

After actual results pass collection, connect the scored tables to dashboard
coverage, category rates, uncertainty and failure views. The current dashboard's
development smoke observations are not benchmark scores. Additional dataset
profiling/documentation can proceed independently while the GPU jobs wait.


## Expanded cohorts

The original configuration above remains a three-model collection. Prepared
expansions use the same scoring, Prefect flow and database tables, with their own
`--config` and returned archives. Validation checks that every model key and
execution matches the ordered declared source inventory and rejects duplicate
model keys. It no longer restricts all collections to the original three keys.
Frozen sample checks, per-category denominators, runtime compatibility and
immutable-result checks still apply. No database migration is needed.

The ten-checkpoint expansion has 2,000 captured outcomes (200 per checkpoint)
on the same frozen BFCL subset. Truncated outputs remain in the denominator.
These are project-specific subset scores under the recorded strict JSON protocol,
not official full-dataset leaderboard scores.
