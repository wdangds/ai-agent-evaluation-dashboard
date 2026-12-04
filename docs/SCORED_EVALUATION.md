# Scored two-model pilot

This stage runs the already frozen 200-item sample against SmolLM2 and Granite:
400 generations in total, with 50 items in each of four categories. It evaluates
released checkpoints; it does not train models. Hermes remains deferred because
of queue access. Two checkpoints support a pipeline demonstration and a limited
paired comparison, not conclusions about model families or agents generally.

The existing weekly Prefect/GitHub workflow still updates dataset profiles and
development evidence only. GPU jobs are submitted manually to UVA. No scores are
published to Supabase or the dashboard by this stage.

## Prepare the private transfer archive on your Mac

CPU preparation must have completed first; see [EVALUATION_PREPARATION.md](EVALUATION_PREPARATION.md).
From the project root, use the directory printed by `latest_prepared.json`:

```bash
.venv/bin/python -m src.evaluation.execution_bundle \
  --frozen data/processed/evaluation/f729a1acbda4c568b53bf805450a3aeb06ac79c2f3077c944d1495f633caf69c \
  --output data/processed/evaluation/scored-pilot-upload.tar.gz
```

The archive includes checksummed code, pinned tokenizer files and frozen prompts.
It excludes `gold.jsonl`, credentials, model weights and the full dataset cache.
Keep it private: benchmark questions/prompts are not committed to GitHub. Its
execution ID binds the inference code and inputs; any code change requires a new
archive and execution ID. Do not overwrite a running bundle with another version.

## Validate and submit from UVA Open OnDemand

Upload `scored-pilot-upload.tar.gz` and its `.sha256` file to your UVA home folder.
In **Clusters → HPC Shell Access**, run:

```bash
cd "$HOME"
sha256sum -c scored-pilot-upload.tar.gz.sha256
mkdir -p "$HOME/agent-evaluation-upload"
tar -xzf "$HOME/scored-pilot-upload.tar.gz" -C "$HOME/agent-evaluation-upload"
cd "$HOME/agent-evaluation-upload/agent-scored-evaluation"
bash scripts/hpc/setup_evaluation.sh
```

Stop if setup fails. It reuses `/scratch/$USER/agent-dashboard-preflight/venv`
inside the site container, verifies the observed library versions, hashes the
actual SIF image and replays both tokenizers over all frozen prompts. It does not
download weights or request a GPU. The image filename alone is not an immutable
version; `runtime_gate.json` captures its actual SHA-256. A changed image/version
requires investigation, not an automatic package upgrade or dtype fallback.

If setup ends with `cpu_runtime_validated`, test and submit the bundle:

```bash
bash scripts/hpc/submit_evaluation.sh --test-only
bash scripts/hpc/submit_evaluation.sh
```

The second command submits one Slurm array with two tasks, one per model, with
**one active task at a time**. Each requests the confirmed
`uvads-graduate-orientation` allocation, class QoS, one A6000, four CPUs, 32 GB RAM
and two hours. A successful `--test-only` validates scheduling syntax; it does
not run inference or promise a start time. Pending jobs are normal on the shared
cluster. Do not submit duplicate arrays while the first is still pending/running.

The submission prints an array job ID and records it in `logs/submissions.tsv`:

```bash
squeue -u "$USER"
# Replace JOB_ID with the ID printed by submission:
sacct -j JOB_ID --format=JobID,State,ExitCode,Elapsed,MaxRSS
ls logs
```

Logs use `logs/evaluation-ARRAYID_TASKID.out` and `.err`. Results live under
`/scratch/$USER/agent-dashboard-evaluation/EXECUTION_ID/MODEL_KEY/`; get the ID with
`cat EXECUTION_ID`. Scratch retention follows UVA policy; export completed runs.

## What the runner enforces

- Both models see the same ordered IDs and frozen prompted interface, with each
  publisher's official chat template. Gold is absent during generation.
- The Hub revision, configuration, tokenizer hashes, template, token IDs, actual
  parameter count, BF16 dtype and A6000 GPU are checked. Weight files are loaded
  only from safetensors at the pinned commit, then hashed and recorded.
- Greedy generation uses batch size one, seed 42 per item, 512 new tokens, eager
  attention and native EOS IDs. No generated function is executed. There is no
  parser repair, answer-guided prompting or retry of incorrect outputs.
- Each item has a 120-second decoding deadline checked between generation
  iterations. This can overrun an iteration and cannot preempt a stalled CUDA
  kernel. A hard-killed in-flight item is recorded as an infrastructure interruption
  on resume. The job also reserves time to checkpoint before its wall limit.
- Atomic, checksummed journals save each outcome immediately. An exclusive writer
  lock prevents simultaneous jobs from updating the same model. Captured outputs,
  including malformed JSON, truncations and timeouts, are never regenerated.
- Infrastructure failures abort the worker. Resubmission permits at most three
  attempts per item across all jobs (two additional retries). Exhausted items
  require investigation. A different runtime binding cannot mix into an old run.
- A finished model exits 0. A deliberate wall-budget/signal pause exits 3 and is
  resumable, even though Slurm labels it failed. Other failures also preserve
  prior cases. Inspect the logs before resubmitting.

After the prior array has stopped, rerun the same submission command to resume.
Completed models return without loading weights. To resume only one model:

```bash
bash scripts/hpc/submit_evaluation.sh granite33
```

Timings exclude queue wait, model loading, weight verification and tokenization.
The first generation of every worker is flagged; there is no separate warmup.
Shared-cluster timing and BF16 hardware effects limit performance comparisons.
Greedy settings and seeds do not promise bitwise reproducibility across software
or hardware changes.

## Export and score locally

When both tasks have stopped, run on UVA:

```bash
bash scripts/hpc/export_evaluation.sh
```

Download the printed results archive and checksum through Open OnDemand. On the
Mac, verify the archive with `shasum -a 256` against the supplied digest, then
extract into the ignored `data/raw/evaluation_results/` directory. Also extract
the original upload archive locally so the scorer can verify its execution:

```bash
mkdir -p data/raw/evaluation_results data/processed/evaluation/upload
# Replace RESULTS.tar.gz with your downloaded results archive:
tar -xzf RESULTS.tar.gz -C data/raw/evaluation_results
tar -xzf data/processed/evaluation/scored-pilot-upload.tar.gz \
  -C data/processed/evaluation/upload
.venv/bin/python -m src.evaluation.score_results \
  --frozen data/processed/evaluation/f729a1acbda4c568b53bf805450a3aeb06ac79c2f3077c944d1495f633caf69c \
  --execution-root data/processed/evaluation/upload/agent-scored-evaluation \
  --results data/raw/evaluation_results \
  --output data/processed/evaluation/scores
```

The scorer validates checksums, identities, prompt bindings and coverage before
using the frozen local gold. It uses the already validated pinned BFCL AST
matcher with the project's strict JSON/abstention rule. Timeout and truncation
outcomes count as failures. Infrastructure failures/unseen items keep coverage
incomplete; the overall accuracy is withheld until all 200 outcomes exist.
Per-category rates use the fixed denominator 50 and are withheld until that
category is complete. Wilson intervals are descriptive and assume independent
items; they do not account for contamination or shared templates. These are
project subset results, not official BFCL leaderboard scores.

The next stage, after real results pass these checks, is versioned database
ingestion and dashboard score/coverage views. Never substitute synthetic test
outputs or development smoke checks for these benchmark results.

References: [Transformers generation](https://huggingface.co/docs/transformers/main_classes/text_generation),
[Slurm arrays](https://slurm.schedmd.com/job_array.html).
