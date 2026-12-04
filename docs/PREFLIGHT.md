# Development preflight on UVA

This is the next engineering step after candidate/family review. It verifies templates, loading and generation before implementing scored benchmark adapters. It is **not** a model ranking, eligibility approval, or the 200-example BFCL pilot. The three synthetic tasks must never enter the held-out evaluation.

## Prepared inputs

`config/pilot_preflight.json` pins complete revisions for SmolLM2 1.7B Instruct, Granite 3.3 2B Instruct (approximately 2.53B actual reported parameters), and Hermes 2 Pro Mistral 7B. These cover three family groups and a useful memory range. They are development candidates; model/upstream terms review remains recorded as pending.

All use the same prompted tool-selection instruction and official chat template. Granite explicitly disables thinking. Template mode downloads tokenizer metadata only. GPU mode loads safetensors without custom repository code and runs one checkpoint per invocation. Generated tool calls are saved as text and never executed.

## 1. Check the site-managed container

Use Open OnDemand → Clusters → HPC Shell Access (a login shell). Run:

```bash
module purge
module load apptainer/1.4.5
module load pytorch/2.11.0
printf 'Container directory: %s\n' "$CONTAINERDIR"
apptainer exec "$CONTAINERDIR/pytorch-2.11.0.sif" python -c 'import sys, torch; print("Python:", sys.version); print("PyTorch:", torch.__version__); print("CUDA build:", torch.version.cuda)'
```

Stop at a module/container error and inspect it. This check does not need a GPU; it does not test GPU availability. Python is inside the container, so `python` need not become available directly in the host shell. This follows [UVA's container pattern](https://uvads.github.io/hpc-basics/docs/batch-jobs/).

## 2. Transfer the prepared source and create an isolated environment

The container check has succeeded. Changes in this local workspace are not automatically present in a remote Git clone. A source-only archive is available locally at `data/processed/preflight/agent-dashboard-preflight-source.tar.gz`. It contains the runner, its configuration and synthetic fixtures, requirements, setup/job scripts and this guide, under one `agent-dashboard-preflight/` directory. No credentials, environments, weights or raw data are included.

Upload that archive to your UVA home directory through Open OnDemand Files. In the login shell, extract it into a new folder; choose a different destination if the following folder already contains work:

```bash
mkdir "$HOME/agent-preflight-upload"
tar -xzf "$HOME/agent-dashboard-preflight-source.tar.gz" -C "$HOME/agent-preflight-upload"
cd "$HOME/agent-preflight-upload/agent-dashboard-preflight"
module load apptainer/1.4.5
module load pytorch/2.11.0
bash scripts/hpc/setup_preflight.sh
```

The setup script creates an isolated environment in scratch, installs the pinned inference packages and checks all three tokenizer templates. It does not download weights or submit a job. Stop at an error and inspect it. Its underlying environment creation commands, for reference, are:

```bash
preflight_scratch="/scratch/$USER/agent-dashboard-preflight"
mkdir -p "$preflight_scratch"
apptainer exec --bind "$PWD,$preflight_scratch" \
  "$CONTAINERDIR/pytorch-2.11.0.sif" \
  python -m venv --system-site-packages "$preflight_scratch/venv"
apptainer exec --bind "$PWD,$preflight_scratch" \
  "$CONTAINERDIR/pytorch-2.11.0.sif" \
  "$preflight_scratch/venv/bin/python" -m pip install -r requirements-preflight.txt
```

The venv inherits PyTorch/CUDA from this exact container and is used **inside that container**. Do not install the dashboard requirements into it or replace PyTorch via pip. Top-level inference packages are pinned separately; each report records installed core versions. This is not yet a complete transitive lock or a hashed container image. Record site image identity before scored evaluation. Confirm scratch quota/retention before retaining checkpoints or reports long term.

Check all tokenizer templates without weights:

```bash
apptainer exec --bind "$PWD,$preflight_scratch" \
  "$CONTAINERDIR/pytorch-2.11.0.sif" \
  "$preflight_scratch/venv/bin/python" -m src.evaluation.preflight \
  --mode templates --cache-dir "$preflight_scratch/hub" \
  --output-dir "$preflight_scratch/reports"
```

## 3. Validate the Slurm request, then run the smallest checkpoint

From the transferred project root in the login shell:

```bash
sbatch --test-only scripts/hpc/preflight.slurm
```

A successful dry run validates the scheduler request at that moment, not the application or allocation lifetime. If accepted, submit:

```bash
sbatch scripts/hpc/preflight.slurm smollm2
squeue -u "$USER"
```

The first job downloads the pinned SmolLM2 weights into scratch and records loading time, raw outputs, generation time, GPU peak allocation/reservation, parameter count, templates and package versions. It does not train a model. Keep the job ID. After completion, inspect `preflight-JOBID.out`, `preflight-JOBID.err`, `sacct -j JOBID` and the JSON report under `/scratch/$USER/agent-dashboard-preflight/reports/`.

After reviewing the small run, repeat for `granite33`, then `hermes2`; do not submit the whole cohort yet. The 32 GB host-memory request is a starting point; adjust from actual Slurm memory evidence if the 7B run requires it. Use `scancel JOBID` to cancel a mistaken submission.

## Bundle several models in one submission

Single-model submissions were used to debug initial setup and inspect failures. Future groups can use a [Slurm job array](https://slurm.schedmd.com/job_array.html): one task per model, independent exit status and logs, with bounded concurrency. It still queues and allocates each task separately; an array does not reserve a GPU for the entire group or bypass account/QoS limits. All tasks initially use the same resource request, so group models with similar needs for the later full study.

The local `data/processed/preflight/preflight-batch-update.tar.gz` archive contains the updated job, new submission helper and this guide. Upload it to your UVA home directory and extract it from the existing project root:

```bash
tar -xzf "$HOME/preflight-batch-update.tar.gz"
bash scripts/hpc/submit_preflight.sh --test-only smollm2 granite33 hermes2
```

For a future run of all three (this repeats completed smoke tests), submit:

```bash
bash scripts/hpc/submit_preflight.sh smollm2 granite33 hermes2
```

This uses `--array=0-2%1`: at most one task/GPU runs at once, but task order is not guaranteed. `--max-parallel 2` allows up to two concurrent tasks when resources and account limits permit; start with the default one. This helper works with the pinned keys in the current preflight manifest. Adding the larger reviewed cohort requires a new approved/pinned manifest and the scored evaluator; it is not implemented by this helper.

The returned submission ID identifies the whole array. Replace `ARRAY_JOB_ID` below with that number to inspect all model tasks in one accounting command:

```bash
squeue -r -j ARRAY_JOB_ID
sacct -j ARRAY_JOB_ID --format=JobID,State,ExitCode,Elapsed,MaxRSS
```

Logs are named `preflight-ARRAY_JOB_ID_0.out/.err`, `_1.out/.err`, `_2.out/.err`, corresponding to model keys in the submitted argument order. JSON reports retain model-key filenames under scratch. Retry selected models by submitting only those keys. After scheduler completion, inspect the individual task states: a successful model does not establish success for the entire group. Array submission/selection is locally tested with site-tool stubs; scheduler-side array acceptance remains to be checked on UVA.

For the current initial preflight, SmolLM2 and Granite have already passed. Finish the remaining Hermes run using its existing individual submission; use arrays for future batches.

## Completion criteria and next work

- All three official templates render with pinned tokenizers; template support alone says nothing about model quality.
- Each selected checkpoint loads on the requested GPU in BF16 and completes all synthetic tasks, with a saved report and successful Slurm exit.
- Poor or malformed answers remain model outputs. JSON parseability is diagnostic only, not tool-call correctness.
- The 128-token output cap is solely for smoke testing. The scored pilot retains the protocol's 512-token cap and needs a separate full-context memory check; short smoke inputs do not prove 8192-token feasibility.
- Then finish model/upstream terms checks, implement a pinned BFCL adapter/scorer, freeze the shared 200-example pilot manifest, and run those scored jobs before database/dashboard result ingestion.

This command-line runner does not yet ingest reports into PostgreSQL, refresh the dashboard, schedule weekly jobs or implement statistical scoring.

## Verification status (December 3, 2026)

Local and UVA tokenizer-only checks passed for all three pinned revisions, including Granite's non-thinking rendering. The UVA setup log confirms Transformers 5.25.1 and ends with `Environment and template checks passed. No GPU job was submitted.` Its report is `/scratch/nma5rn/agent-dashboard-preflight/reports/20261204T012357188543Z-templates-all.json` (UTC filename). Local reports are generated under the ignored `data/processed/preflight/` directory. The project's 35 offline tests pass; Python source lint/format checks and Slurm shell syntax pass.

The user successfully loaded Apptainer 1.4.5 and the `pytorch/2.11.0` module; its NGC 26.04 container starts successfully and reports Python 3.12.3, PyTorch `2.12.0a0+0291f960b6.nv26.04.48445190`, CUDA build 13.2. Actual runtime versions differ from the module name and must be preserved in reports. No local GPU inference was performed.

The scheduler dry run was accepted (test reference 23875882); the user submitted the real SmolLM2 job **23875893**. It received four allocated CPUs in `gpu-a6000`, then **FAILED with exit 1:0**. Stdout was empty and stderr contained only the module's container instructions, so there is no evidence that the Python model runner started. The earlier January 2 dry-run estimate did not describe the eventual scheduling outcome.

The likely startup defect was the job's host-side `test -x` of a Python symlink created inside the container. A local reproduction using a container-only symlink target confirms the old check exits 1 before launching Apptainer. The corrected job checks `venv/pyvenv.cfg` on the host and launches Python inside the container; it also prints startup/launch messages and reports the failing line/exit status. The setup script uses the same marker for environment reuse. Local regression checks confirmed the corrected script reaches container launch and reports a missing marker explicitly.

After transferring the two-script correction, the user submitted **job 23876228**. Slurm reports **COMPLETED, exit 0:0** for the job and its steps. Stdout reports **`smollm2: gpu_smoke_pass`** with report `/scratch/nma5rn/agent-dashboard-preflight/reports/20261204T014528345942Z-gpu-smollm2.json` (UTC filename). Stderr shows module instructions, the unauthenticated-Hub warning and completed weight-loading progress, with no reported failure. The user supplied the report content and accounting; the runner, fixture and manifest SHA-256 values match the current workspace. A manually transcribed observation record, distinguished from the original remote report, is saved in `data/manifests/preflight_observations_2026-12-03.json`.

Measured on NVIDIA RTX A6000 in BF16: 1,711,376,384 parameters; 9.73 seconds loading; 43 seconds total Slurm execution; 3.24 GiB peak CUDA allocation and 3.45 GiB peak CUDA reservation. Slurm batch `MaxRSS=5283412K` is approximately 5.04 GiB of host memory, a separate resource. The three generation times were 3.42, 1.34 and 0.81 seconds; warmup and the tiny sample prevent treating these as a controlled throughput benchmark. Inputs were only 139–181 tokens, and no output reached the 128-token cap.

All three SmolLM2 outputs were parseable JSON. Manual inspection found the addition call correct, the weather answer contained an unnecessary addition call, and the no-tool request incorrectly invoked addition. These are useful development observations, not a benchmark score or a reason to remove a weak-performing model. Keep the same fixtures/prompt/settings for the remaining smoke checks.

The user's Granite report now also records `gpu_smoke_pass`, with matching manifest/fixture/runner hashes and `thinking=false`: 2,533,539,840 parameters, BF16 on RTX A6000, 22.32 seconds loading, 4.75 GiB peak CUDA allocation and 4.76 GiB reservation. Its addition response uses the correct tool/arguments but returns a valid JSON array instead of the required `{"calls": [...]}` object. Weather and no-tool responses use the required envelope and appropriate calls. `json_object_parseable=false` on the first response means the parsed value was not an object, not that the JSON syntax was invalid. The eventual evaluator must separately measure JSON validity, required schema and tool-call correctness; preserve these raw outputs and do not change the frozen smoke prompt to accommodate an observed model. The user identified **job 23877201** as Granite's run: **COMPLETED, exit 0:0**, 46 seconds elapsed, batch `MaxRSS=6998624K` (approximately 6.67 GiB host memory). The original report filename remains unknown. Next run `sbatch scripts/hpc/preflight.slurm hermes2` if it has not already been submitted. Hermes GPU validation remains pending. These infrastructure passes do not establish scored benchmark accuracy or full-context feasibility.

The UVA pip log also reports conflicts with inherited packages: `datasets 4.8.5` requires `huggingface-hub<2.0`, while this preflight installs 2.5.0; `spin 0.18` requires `click<8.4`, while 8.5.1 was installed. Installation/import/template checks succeeded, but this is not a dependency-consistent general-purpose environment. The current runner does not use either `datasets` or `spin`; proceed with the narrow synthetic GPU smoke check, and resolve/isolate these dependencies before adding dataset ingestion or claiming a reproducible scored-evaluation environment. Do not use this venv for the dashboard pipeline.
