# Hermes extension on the same frozen sample

The user supplied the completed Hermes GPU smoke report from job **23877634**:
Slurm completed with exit 0, 53 seconds elapsed and batch MaxRSS 16,294,484 KiB.
The pinned `NousResearch/Hermes-2-Pro-Mistral-7B` checkpoint loaded in BF16 on an
A6000 with 7,241,994,240 actual parameters. Peak allocated GPU memory was
14,539,415,552 bytes. This is development evidence, not benchmark accuracy.
The report was copied from the user's terminal paste; it was not retrieved
directly from UVA. The complete supplied JSON is retained privately.

`config/hermes_evaluation_extension.json` records the decision to admit the
previously queue-deferred model. No scored predictions were consulted. The
historical two-model plan, protocol, frozen directory, uploaded archive and any
existing jobs/checkpoints keep their original identities. Their dashboard
development view remains historical until a later evidence/results publication.

The extension uses every original selected ID in original order: the same 200
examples, 50 per category. Preparation downloads only pinned public metadata and
tokenizer files, verifies the model card/config/access, checks the smoke report
and chat-template hash, and renders the existing sample with the common adapter.
Any context failure aborts preparation; no filtering, replacement or resampling
is permitted. Generation settings, scoring, timeout accounting and retry limits
remain the parent's. The extension has its own content and execution IDs.

## Prepare on the Mac

```bash
.venv-evaluation/bin/python -m src.evaluation.hermes_extension \
  --frozen data/processed/evaluation/f729a1acbda4c568b53bf805450a3aeb06ac79c2f3077c944d1495f633caf69c \
  --smoke-report data/raw/model_reports/20261204T135908589690Z-gpu-hermes2.json \
  --online
```

Drop `--online` for an unchanged offline replay. The resulting private
`data/processed/evaluation/hermes-scored-upload.tar.gz` and checksum contain the
original verified inference artifacts and Hermes prompts/tokenizer, without gold,
credentials or weights. `MODEL_KEYS` permits **only Hermes** in this execution;
the original two models are not resubmitted. Extension-aware verification and
scoring also retain support for the original two-model archive.

## Upload and submit through Open OnDemand

Upload `hermes-scored-upload.tar.gz` and `hermes-scored-upload.tar.gz.sha256` into
the UVA home folder. Use a **separate** extraction directory:

```bash
cd "$HOME"
sha256sum -c hermes-scored-upload.tar.gz.sha256
mkdir -p "$HOME/agent-hermes-evaluation-upload"
tar -xzf hermes-scored-upload.tar.gz -C "$HOME/agent-hermes-evaluation-upload"
cd "$HOME/agent-hermes-evaluation-upload/agent-scored-evaluation"
bash scripts/hpc/setup_evaluation.sh
```

Stop if setup fails. It must print `cpu_runtime_validated`; it requires the same
actual container SHA-256 already validated for the original run. It reuses the
working preflight venv and model cache, so Hermes weights already cached on UVA
can be reused. Actual GPU loading at the scored budget still happens in the job.

Then test and submit this **one model**:

```bash
bash scripts/hpc/submit_evaluation.sh --test-only hermes2
bash scripts/hpc/submit_evaluation.sh hermes2
squeue -u "$USER"
```

The resources match the parent: one A6000, four CPUs, 32 GB RAM, two hours, account
`uvads-graduate-orientation`, class QoS. Default submission without a key also
selects Hermes only. The `%1` array limit applies within each submission; it does
not coordinate with a separately submitted two-model array. Both arrays can be
queued, and Slurm decides which allocations can run. If the allocation permits
only one active GPU job, another may remain pending. Do not submit duplicates.

Logs are in this directory's `logs/`; checkpoints are in the existing scratch
results root under the **new execution ID**, so the original two-model results
are preserved. After this job stops, the same command resumes pending cases
without regenerating saved outputs. See [SCORED_EVALUATION.md](SCORED_EVALUATION.md)
for the outcome/retry rules and export command.

## Return results and compare

Run `bash scripts/hpc/export_evaluation.sh` in the Hermes upload directory after
its job stops. Export the original two-model results separately from their own
upload directory. Keep both execution IDs and archives.

The local `src.evaluation.score_results` command accepts either execution bundle
and the same original frozen gold directory. A Hermes report contains one model,
with `execution_complete` indicating coverage; `comparison_ready` remains false
for a single-model report. Combine with the original two-model report only after
checking all three cover the same frozen IDs, generation/scoring settings and
compatible recorded runtimes. No real scored Hermes outputs exist at preparation
time, and smoke task responses are not included as benchmark cases.

Three checkpoints still provide a limited checkpoint comparison. Sample size,
shared task templates, family relationships and possible training contamination
limit broader conclusions.
