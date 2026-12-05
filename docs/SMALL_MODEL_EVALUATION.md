# Extend the scored pilot using the completed small-model exploration

The three completed models have **600 captured/scored outcomes** on the same 200
frozen BFCL cases. Their scores and original execution directories remain unchanged.
This extension adds **seven checkpoints / 1,400 generations**, giving **10 checkpoints /
2,000 outcomes** once all new results are returned and scored. Nine checkpoints are
small models; Hermes is the separate 7B reference. There are seven broad family groups
in the combined cohort, with related checkpoints retained as related observations.

## Candidate review

The eight new GPU exploration reports were returned successfully. Infrastructure
success alone does not approve a model for the agreed non-thinking scored protocol.
Admission follows publisher/interface/context evidence, never answer accuracy.

| Key | Checkpoint | Family | Decision / input maximum |
| --- | --- | --- | --- |
| qwen25_15b | Qwen2.5-1.5B-Instruct | Qwen | Admit; 746 tokens |
| qwen3_06b | Qwen3-0.6B | Qwen | Admit; non-thinking switch; 750 tokens |
| phi35_mini | Phi-3.5-mini-instruct | Phi | Admit; 800 tokens |
| smollm3 | SmolLM3-3B | SmolLM | Admit; non-thinking switch; 783 tokens |
| granite41 | Granite-4.1-3B | Granite | Admit; 745 tokens |
| danube_18b | h2o-danube-1.8b-chat | Danube | Admit; 813 tokens |
| minicpm5_1b | MiniCPM5-1B | MiniCPM | Admit; non-thinking switch; 758 tokens |
| nanbeige41 | Nanbeige4.1-3B | Nanbeige | Defer: documented compatible non-thinking mode not established |

Nanbeige's pinned card describes a reasoning-model lineage, while the reviewed card
and default template do not document a non-thinking switch. This is an unresolved
eligibility condition, not evidence that no such method could exist. Keep its successful
synthetic report; review a documented mode or use a separately defined reasoning
protocol before scoring it. Do not strip reasoning or silently add custom prompts.

Qwen3's GPU-loaded unique parameter count is **596,049,920**, versus **751,632,384**
reported in the original metadata. The difference equals one embedding matrix and
the pinned config ties word embeddings. Both values remain recorded, with the actual
loaded count bound into the scored runner. This is an accounting review, not a size
exception. Phi's declared custom mapping is not executed: native Transformers support
and `trust_remote_code=False` remain required.

SmolLM3's official template calls `strftime_now`, so it otherwise changes its prompt
on different dates/machines. The extension explicitly freezes its metadata date to
**04 December 2026**, the original preparation/synthetic-smoke date. Only that single
reviewed clock expression is replaced by a string literal for rendering. The original
official template file/hash is preserved, and a separate derived-rendering hash and
clock rule are bound in the extension manifest. Task messages and tool definitions
are unchanged. No template sandbox protections are disabled.

This expansion was prepared after inspecting the first pilot's scores. It is an
**exploratory expansion**, not a fresh held-out confirmatory test. Selection is purposive;
ten checkpoints do not establish statistical representation of Hugging Face or ten
independent model families. No fine-tuning/training is part of this baseline.

## Prepare on the Mac

```bash
.venv-evaluation/bin/python -m src.evaluation.cohort_extension
```

This runs offline against the existing pinned metadata/tokenizers and returned private
exploration archive. It verifies all eight original smoke reports, performs native
configuration and synthetic token replay, and renders the unchanged 200 cases for
each admitted model. It does not load weights, generate answers, submit jobs, publish
scores, or query the hosted database. It preserves original frozen artifacts.

Outputs under `data/processed/evaluation/small-model-extension/`:

- `small-model-scored-upload.tar.gz` and `.sha256`: private UVA transfer bundle.
- `prepared.json`: execution/extension IDs, admission decisions and context checks.
- `collection.json`: combined ten-checkpoint collection using the two original
  executions and the new seven-model execution; previously scored jobs are reused.
- `extensions/EXTENSION_ID/`: content-addressed new prompts and review manifest.
- `executions/EXECUTION_ID/agent-scored-evaluation/`: retained exact inference bundle
  for local scoring. Distinct builds have separate directories.

Keep the private transfer bundle off public GitHub: it contains frozen questions and
tokenizers. It contains **no gold answer file, model weights, credentials or returned
benchmark outputs**. Do not overwrite either prior UVA upload directory. Preparation
requires the original local private artifacts; cloning the public repository alone
does not recreate them.

## Upload and submit on UVA

Use Open OnDemand to upload the new archive and checksum file to your UVA home directory.
Then run in the HPC login shell:

```bash
cd "$HOME"
sha256sum -c small-model-scored-upload.tar.gz.sha256
mkdir -p "$HOME/agent-small-model-scored-upload"
tar -xzf small-model-scored-upload.tar.gz -C "$HOME/agent-small-model-scored-upload"
cd "$HOME/agent-small-model-scored-upload/agent-scored-evaluation"
bash scripts/hpc/setup_evaluation.sh
```

Setup must print **`cpu_runtime_validated`**. It reuses the working scratch virtual
environment and cached model weights without installing or changing packages. It
checks the exact previously observed container hash/runtime, then replays all 1,400
model-specific prompt tokenizations on CPU. Do not bypass a failure or silently
upgrade the runtime; keep the current research protocol reproducible.

Submit the whole bundle, once:

```bash
bash scripts/hpc/submit_evaluation.sh --test-only
bash scripts/hpc/submit_evaluation.sh
squeue -u "$USER"
```

The default is seven array tasks with **one active task at a time**. Each task
requests one A6000, four CPU cores, 32 GB host RAM and two hours under
`uvads-graduate-orientation` / class QoS. These are job requests, not a guarantee
of queue wait or allocation capacity. Do not submit the same work again while
its array is queued/running. A dry-run start estimate is not a confirmed start time.

Optional explicit subsets use the same bound execution, for example:

```bash
bash scripts/hpc/submit_evaluation.sh --test-only qwen25_15b qwen3_06b
bash scripts/hpc/submit_evaluation.sh qwen25_15b qwen3_06b
```

Choose either the full array or non-overlapping subsets. Only after a task stops,
inspect `logs/evaluation-ARRAY_TASK.out/.err` and its summary. Resubmit the **same
model key** only for incomplete/interrupted infrastructure work: saved case journals
are resumed, with a maximum of three infrastructure attempts. Captured wrong,
malformed, truncated and timed-out outputs are final outcomes, never quality retries.
Full-context memory/inference remains a GPU runtime gate; synthetic measurements
alone do not promise scored-job success.

## Return, score and publish as one pipeline

After the new array stops, export once on UVA:

```bash
bash scripts/hpc/export_evaluation.sh
```

Download the two printed files (results archive and checksum) into local
`data/raw/hpc_returns/`. Retain the two original returned scored archives there.
On the Mac, verify the new checksum, then collect all three archives together:

```bash
.venv/bin/python -m src.evaluation.collection \
  --config data/processed/evaluation/small-model-extension/collection.json --plan
```

The plan expects **2,000 cases total**, including the 600 already obtained. After
the new archive exists, run the flow with three `--archive` arguments: the two
existing `agent-evaluation-results-...tar.gz` files and the newly exported file.
Use `--config data/processed/evaluation/small-model-extension/collection.json` and
`--target none` first. Require all ten models to have 200 captured outcomes and
compatible runtime/protocol bindings. Uncaptured/infrastructure failures withhold
comparable accuracy; wrong answers remain in the denominator.

Publish the verified `bundle.json` with the existing flow's `--saved-bundle PATH
--target hosted` path. The dashboard's shared cache detects the new publication
within one hour. No dataset re-profiling, new schema, model-quality filtering or
Prisma migration is required. Detailed commands are generated alongside the bundle
in `NEXT_STEPS.md`; keep private paths/URIs out of public logs.
