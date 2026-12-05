# Five datasets × ten checkpoints on UVA

The private upload is prepared at
`data/processed/evaluation/five-dataset-suite/five-dataset-upload.tar.gz`, with
an adjacent `.sha256` file. It contains five frozen 500-item samples, the same ten
checkpoints that completed the previous scored collection, tokenizers and runner
code. No model weights, database credentials or answer keys are uploaded.

## Dataset meaning

| Script | Source / scope | Metric |
|---|---|---|
| `submit_bfcl.sh` | [BFCL V4 Python categories](https://github.com/ShishirPatil/gorilla/tree/f7cf7359b7ac615a0b294831c5ba2bc95ee4a000/berkeley-function-call-leaderboard); previous 200 inputs excluded | Existing pinned Python AST checker with strict JSON abstention |
| `submit_glaive.sh` | [Glaive v2](https://huggingface.co/datasets/glaiveai/glaive-function-calling-v2); training-origin first assistant call | Exact reference call multiset |
| `submit_toolace.sh` | [ToolACE](https://huggingface.co/datasets/Team-ACE/ToolACE); training-origin first assistant call | Exact reference call multiset |
| `submit_apigen.sh` | [APIGen-MT-5k](https://huggingface.co/datasets/Salesforce/APIGen-MT-5k); first tool action, with preceding conversation and domain policy | Exact reference call multiset |
| `submit_when2call.sh` | [When2Call test/mcq](https://huggingface.co/datasets/nvidia/When2Call); four response choices | Generated-choice accuracy through a strict JSON `select_response` call |

Glaive, ToolACE and APIGen results are **training-reference diagnostics**, not
held-out benchmark scores. APIGen is restricted to this noncommercial academic
use under CC BY-NC 4.0; When2Call is CC BY 4.0; Glaive and ToolACE are Apache 2.0.
Retain attribution and original licenses. Source cards, immutable revisions and
content hashes are recorded in each manifest. Source references are decoded only
in reviewed formats, never executed. Strict model-output parsing has no repairs.

When2Call is a decision benchmark, not an argument-correctness or environment
success score. Options are deterministically rotated without using the correct
answer. Some When2Call questions derive from BFCL; five source datasets do not
establish five independent task populations. APIGen is a teacher-forced first-tool
action diagnostic, not autonomous multi-turn evaluation. No global pooled score is
calculated. Exact JSON values retain types, duplicate calls and list argument order;
call order is ignored for the reference-call multiset metric.

## Upload once

Use Open OnDemand **Files → Home directory** to upload the archive and checksum.
Run on UVA:

```bash
cd "$HOME"
sha256sum -c five-dataset-upload.tar.gz.sha256
mkdir -p "$HOME/agent-five-dataset-upload"
tar -xzf five-dataset-upload.tar.gz -C "$HOME/agent-five-dataset-upload"
cd "$HOME/agent-five-dataset-upload/agent-five-dataset-evaluation"
bash scripts/hpc/setup_suite.sh
```

Require `suite_runtime_validated`. This reuses the existing scratch virtual
environment, modules and exact container. It checks file integrity, container hash
and software versions without GPUs or weight downloads. Each GPU worker replays
all of its prepared prompt tokenizations **before** loading weights. There is no
new package installation.

## Submit five arrays

The following are five submissions, **50 model tasks**, not five GPUs loading ten
models simultaneously. Each task requests the proven account
`uvads-graduate-orientation`, `class` QoS, one A6000, 4 CPUs, 32 GB host memory and
a two-hour walltime. Each array defaults to one active task; Slurm additionally
enforces your actual account/QoS limits across all five arrays. Submitting five
arrays does not guarantee five GPUs run concurrently. [UVA compute documentation](https://rc.virginia.edu/services/compute-and-storage/aftonrivanna).

Optionally check each submission first:

```bash
for dataset in bfcl glaive toolace apigen when2call; do
    bash "scripts/hpc/submit_${dataset}.sh" --test-only || break
done
```

Submit:

```bash
bash scripts/hpc/submit_bfcl.sh
bash scripts/hpc/submit_glaive.sh
bash scripts/hpc/submit_toolace.sh
bash scripts/hpc/submit_apigen.sh
bash scripts/hpc/submit_when2call.sh
squeue -u "$USER"
```

Each script prints an array ID. The model order is in `MODEL_KEYS`; task 0 is the
first model, task 9 the tenth. Logs are in `logs/<dataset>/`; submission receipts
are in `logs/submissions.tsv`. Use `sacct -j ARRAY_ID --format=JobID,State,ExitCode,Elapsed`
after a job leaves the queue. Pending jobs are normal. `--max-parallel 2` may be
passed to a wrapper if desired; it does not override cluster limits.

## Resume and return

The scripts reject a duplicate submission while the same dataset is queued or
running. If tasks reach their walltime before all 500 items are captured, the
runner exits 3 and preserves per-item journals. After that array stops, submit the
**same wrapper** again: completed items and completed models are skipped. Wrong,
malformed, truncated and timed-out outputs are final outcomes, never quality
retries. Only infrastructure interruptions may resume, up to three attempts per
item. A completed Slurm command alone is not scored correctness.

After all five arrays stop, export:

```bash
bash scripts/hpc/export_suite.sh
```

Download all five archives and their five checksums from the printed folder into
the Mac project's ignored `data/raw/suite_returns/`. Keep the prepared local answer
keys. Score the five datasets using one command from the Mac project root:

```bash
.venv/bin/python -m src.evaluation.suite_collect --returns data/raw/suite_returns
```

The collector verifies transport hashes, bounded extraction, source/code bindings,
ordered sample IDs, prompts, weights, runtime compatibility, journals and fixed
per-category denominators. It saves one existing-format `bundle.json` per dataset
under `data/processed/scored_results/<collection_id>/`. All 5,000 outcomes per dataset
must be captured before comparable accuracy is published. Infrastructure gaps
withhold accuracy; failures to parse or match references stay in the denominator.

Publish a verified complete dataset bundle through the existing Prefect pipeline:

```bash
.venv/bin/python -m src.orchestration.evaluation_flow \
  --saved-bundle data/processed/scored_results/COLLECTION_ID/bundle.json --target hosted
```

Repeat that publication for each of the five verified bundles. The existing tables
and dashboard cache are reused; no schema migration or dataset-profiling run is
required. Reference-match diagnostics and the MCQ scorer have separate protocol
identities from previous BFCL results.

## Preparation and checks

`config/evaluation_suite.json` freezes the source/task decisions.
`src/evaluation/suite_prepare.py` uses the already verified model metadata and local
pinned tokenizers, exact-input deduplication and common 7,680-input-token checks.
It chooses the first 500 eligible inputs in seeded hash order, before generation.
BFCL's original 200 input fingerprints are excluded. All ten models see exactly
the same examples within a dataset. Maximum output length remains 512 tokens,
BF16, eager attention, batch one, deterministic generation and seed 42.

To prepare from the existing private project artifacts, use the pinned CPU
`.venv-evaluation` environment and a new output directory. A public clone alone
cannot reproduce the already private source caches and tokenizer evidence. Do not
edit a prepared upload after submission. No local GPU tests, model weight downloads,
new training, cluster submissions or dataset-profiling workflow changes are part of
preparation. Focused adapter/storage checks and shell syntax checks cover the new
interfaces; the established inference backend and checkpoint journal are reused.
