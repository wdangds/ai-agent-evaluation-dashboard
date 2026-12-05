# Full eligible dataset evaluation

The submitted 500-example suite stays unchanged. This extension freezes every remaining
eligible unique input from the same five pinned source scopes and ten checkpoints.
It does not rerun the submitted pilot. No local model generation or training is required.

## What “full” means

All source records are examined by the same conservative adapters as the pilot. An input
must have a supported reference action, usable tool definitions, a unique normalized input,
and fit the 7,680-input-token limit for **all ten** pinned tokenizers. The output budget is
512 tokens. These rules are fixed before model outputs are inspected.

- BFCL: the four declared Python categories. The previously completed 200-example comparison
  remains separate; the submitted 500 and remaining extension cover its other eligible inputs.
- Glaive and ToolACE: supported first assistant tool calls; training-reference diagnostics.
- APIGen: supported first tool action with preceding dialogue and domain policy;
  training-reference diagnostic, subject to its noncommercial license.
- When2Call: its complete eligible test/MCQ scope, using generated JSON option selection.
  This measures response choice, not tool-argument correctness or official likelihood scoring.

Natural-language-only turns, unsupported references, malformed schemas, duplicate inputs,
and shared-context overflows are counted as exclusions. They are not scored as model errors.
`datasets/<dataset>/coverage.json` reconciles source, eligible, reused, and excluded counts.
Context exclusions also have an item-level audit. First limiting model counts are diagnostic:
rendering stops at the first over-budget tokenizer and does not claim others would fit.

These are five sources with some shared ancestry, not five independent populations. Keep
results separate by source and protocol; do not pool their accuracies into a global ranking.

## Prepare locally

Already prepared for this run; see `data/processed/evaluation/full-dataset-suite/prepared.json`.
To prepare another version in a **new** directory:

```bash
TOKENIZERS_PARALLELISM=false .venv-evaluation/bin/python -m src.evaluation.full_suite_prepare \
  --output data/processed/evaluation/full-dataset-suite-next
```

Preparation uses the existing cached, pinned datasets and tokenizer files. It checks the
submitted pilot identities and keeps its 500 IDs out of all new chunks. Answer keys remain
under local `answers/` and are excluded from the transfer archive. Keep that directory and
the original pilot preparation until all returned results have been scored.

## Upload and submit on UVA

1. In Open OnDemand Files, upload these two files to your home folder:
   `full-dataset-upload.tar.gz` and `full-dataset-upload.tar.gz.sha256` from the local
   `data/processed/evaluation/full-dataset-suite/` directory.
2. In the UVA terminal:

```bash
cd "$HOME"
sha256sum -c full-dataset-upload.tar.gz.sha256
mkdir -p "$HOME/agent-full-evaluation-upload"
tar -xzf full-dataset-upload.tar.gz -C "$HOME/agent-full-evaluation-upload"
cd "$HOME/agent-full-evaluation-upload/agent-full-dataset-evaluation"
bash scripts/hpc/setup_full_suite.sh
bash scripts/hpc/submit_full_bfcl.sh --test-only
```

The setup reuses the existing scratch venv and pinned Apptainer container. It verifies the
whole transfer and runtime without a GPU allocation or weights. A worker replays its own
chunk's rendered prompts/token IDs before loading its pinned weights.

3. After the submitted pilot arrays have stopped, submit one wave for each dataset:

```bash
bash scripts/hpc/submit_full_bfcl.sh
bash scripts/hpc/submit_full_glaive.sh
bash scripts/hpc/submit_full_toolace.sh
bash scripts/hpc/submit_full_apigen.sh
bash scripts/hpc/submit_full_when2call.sh
squeue -u "$USER"
```

Each task runs one checkpoint on up to 100 common inputs, on one A6000, with a two-hour
allocation. A submission defaults to at most 100 tasks and one running task per array.
Five submitted arrays can therefore request up to five simultaneous GPUs; actual scheduling
and allocation limits are enforced by UVA. These are planning settings, not claims about
your account quota. `--test-only` checks the request against the current scheduler.

When a wave stops, rerun its same command. It skips verified captured outcomes and completed
tasks, resumes interrupted tasks, and selects the next pending chunks. A task stopped at its
wall-clock budget exits 3 and can be resumed. Wrong, malformed, truncated, or item-timeout
outputs are final quality outcomes and are never regenerated to improve a score.
Infrastructure attempts are bounded at three per item; exhausted tasks are reported for
investigation rather than silently retried. A reported exhausted task means coverage is
not yet complete. A scheduler denial leaves journals intact: reduce `--limit-tasks` or inspect
the actual account limit before submitting again.

Optional bounded settings:

```bash
bash scripts/hpc/submit_full_glaive.sh --limit-tasks 50
bash scripts/hpc/submit_full_toolace.sh --limit-tasks 100 --max-parallel 2
```

An active wave blocks another submission for the same dataset. Submission plans and job IDs
are recorded under `plans/` and `logs/full-submissions.tsv`. No unattended scheduler
resubmission is installed. Rerun wrappers only after the preceding wave has stopped.

## Return and score

After waves stop, export whatever coverage exists:

```bash
bash scripts/hpc/export_full_suite.sh
```

Download the printed `full-dataset-results-...` folder. It contains one bounded archive per
started chunk, checksums, and an export inventory. It excludes weights, tokenizers, source
prompts and answer keys. Repeat exports replace that snapshot after later waves finish;
keep returned snapshots in separate local directories if you want an audit history.

Also export/download the original pilot with its existing `scripts/hpc/export_suite.sh`.
The collector needs both return folders:

```bash
.venv/bin/python -m src.evaluation.full_suite_collect \
  --returns data/raw/hpc_returns/full-dataset-results-REPLACE_ME \
  --pilot-returns data/raw/hpc_returns/five-dataset-results-REPLACE_ME
```

You can add `--dataset bfcl` (or another key) to score one source first. The original pilot
collector requires that all its ten model runtimes are present in that source's archive;
finish that pilot source before importing its return. A missing pilot archive or missing
extension chunks remain unknown, with no full accuracy until coverage is complete.

The collector verifies transport, frozen IDs, original request/runtime bindings, weight and
tokenizer identities, local answer keys, and scorer bindings. It combines disjoint per-item
assessments using full eligible denominators, not an average of chunk percentages. Original
GPU execution IDs and record hashes are retained in provenance; aggregation receives its
own explicit identity. It produces the existing scored-bundle shape for the dashboard's
Prefect publishing flow. It does **not** write to Supabase automatically.

After reviewing a complete scored bundle, use the existing publishing path:

```bash
.venv/bin/python -m src.orchestration.evaluation_flow \
  --saved-bundle data/processed/scored_results/COLLECTION_ID/bundle.json --target hosted
```

Database case inserts are bounded to 1,000 rows per statement within the same transaction.
Review hosted storage before publishing full case collections; local journals remain the
source evidence, and inference outputs are excluded from dashboard case records.
