# UVA HPC allocation and project sizing

Public-source review: December 3, 2026. Account/module details below come from terminal output supplied by the user; no remote connection was made by this agent.

## Confirmed environment and next action

The user selected **`uvads-graduate-orientation`**, the exact account name returned by `sacctmgr`, with **`class` QoS**. Other listed accounts are not selected. The GPU partition advertises A6000, A100, V100, RTX Pro 6000, A40 and B200 resources. This inventory does not establish allocation expiry, available hours, queue limits or permission to run a specific request.

`python` is absent in the initial login environment. `module spider` confirms `pytorch/2.9.0`, `2.11.0`, `2.13.0` and `apptainer/1.4.5`, `1.5.0`. The user successfully loaded **Apptainer 1.4.5 and the module named `pytorch/2.11.0`**; prepared scripts use those module names. This follows the [UVA Data Science container example](https://uvads.github.io/hpc-basics/docs/batch-jobs/). The module reported an NGC 26.04 container and `CONTAINERDIR=/share/resources/containers/apptainer`.

The user's successful container probe reports **Python 3.12.3**, **PyTorch `2.12.0a0+0291f960b6.nv26.04.48445190`**, and **CUDA build 13.2**. Record these actual runtime versions rather than inferring them from the module/image name. The subsequent successful SmolLM2 GPU smoke job establishes working GPU execution for this tested setup; the CUDA build version alone would not establish driver compatibility.

The user has run the scratch-environment setup successfully, with Transformers 5.25.1 and `template_pass` for all three pinned models. Pip reported inherited `datasets`/`spin` dependency conflicts, documented in [PREFLIGHT.md](PREFLIGHT.md); the current smoke runner does not use these packages. After correcting the likely host-side Python-symlink check defect in the first failed job (23875893), replacement **job 23876228 completed with exit 0:0 and `smollm2: gpu_smoke_pass`** in `gpu-a6000`. Its user-supplied report/accounting has been reviewed: 3.24 GiB peak CUDA allocation, 3.45 GiB reservation, approximately 5.04 GiB host MaxRSS and 43 seconds job execution for short synthetic inputs. Full-context and scored benchmark validation remain pending.

The user's Granite report also confirms `gpu_smoke_pass` on RTX A6000 in BF16, with 4.75 GiB peak CUDA allocation and 22.32 seconds loading. The user identified its accounting as job **23877201**, **COMPLETED 0:0**, 46 seconds elapsed and approximately 6.67 GiB host MaxRSS. Next run Hermes/Mistral 7B; detailed output observations are recorded in [PREFLIGHT.md](PREFLIGHT.md). A locally tested job-array helper is now available for future multi-model submissions, defaulting to one GPU task at a time; UVA array validation remains pending.

Follow [PREFLIGHT.md](PREFLIGHT.md) in order. The tested job requests **one A6000, 4 CPUs, 32 GB RAM, 20 minutes**, under the selected account and QoS. Retain this initial resource request for the 7B checkpoint smoke check; use its measured requirements to size subsequent jobs rather than extrapolating from smaller checkpoints' short inputs.

## What the public policies establish

UVA's current pricing table lists **Standard: no fixed SU limit, no cost, standard priority** and **Instructional: 1,000,000 SUs, no cost**. It lists a 12-month standard expiration and an instructional expiration two weeks after the final training session. The onboarding page describes renewal on July 1 of the following year, so verify the actual expiration in the project/account rather than assuming either date applies universally. [RC pricing](https://rc.virginia.edu/services/pricing), [access onboarding](https://rc.virginia.edu/getting-started/get-access-high-performance-computing-resources/aftonrivanna)

The School of Data Science access guide directs students to a faculty PI/course allocation through Grouper. I found no separate publicly stated per-student quota specifically for Data Science PhD students. Public policy cannot establish which allocation you belong to or its permissions. [UVA Data Science access guide](https://uvads.github.io/hpc-basics/docs/getting-access/)

UVA publishes A100 GPUs with **40/80 GB** VRAM and A40/A6000 GPUs with **48 GB**. Slurm's `gpu` partition lists a **3-day job limit** and up to **32 GPUs/job**; `interactive` lists **12 hours** and an aggregate **2 GPUs/user**. These are cluster ceilings, not reservations or promised availability for this project. [Current cluster hardware and partitions](https://rc.virginia.edu/services/compute-and-storage/aftonrivanna)

## Practical implications for this project

Start with a **0.5–8B total-parameter cohort**, one GPU per job, modest context and batch size, and a short measured pilot. This range is an engineering recommendation for breadth and turnaround, not an allocation restriction. Larger models may be feasible but would reduce how many model/dataset combinations can be repeated within the project's time budget.

A rough weights-only estimate for dense FP16/BF16 inference is 2 bytes per parameter: an 8B model needs about **16 GB decimal** just for weights. KV cache, context length, batch size, runtime workspace, and other tensors need additional memory. Use measured peak VRAM before selecting a GPU. Quantized models require a separately recorded protocol; their results and speed should not be silently mixed with full-precision runs. Full fine-tuning needs substantially more memory than inference; pilot LoRA separately if training is included.

Budget the matrix explicitly:

```text
weekly GPU hours ≈ sum(measured runtime of new/changed approved combinations)
initial backfill ≈ models × benchmark splits × protocol/seed variants × time per run
```

Do not request the maximum published wall time for every task. Use a smoke run to estimate runtime, then bound each job and cap concurrent evaluations. Queue delays and fair-share scheduling can matter even when the standard allocation has no published fixed SU cap.

## Account-specific checks before implementation

- [x] Identify the selected account and Slurm association: `uvads-graduate-orientation`, QoS `class` (user-supplied output).
- [ ] Check allocation status/expiry, permitted GPU resources/QoS, and current queue/job limits through UVA's current portal/cluster tools.
- [ ] Confirm storage location, available quota, cleanup/retention policies, and where model/cache/artifact files may live.
- [ ] Run one small GPU inference job; record peak VRAM, throughput and runtime.
- [ ] Confirm an RC-approved method for weekly unattended submission/collection, including network and MFA requirements.
- [ ] Record the chosen account, partition, GPU request, software environment, runtime limits and storage policy in an HPC runbook. Keep credentials out of the repository.

No UVA resources have been requested or jobs submitted by this cleanup.
