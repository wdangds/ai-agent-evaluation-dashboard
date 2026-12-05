# Explore up to 10 small models before expanding scored evaluation

This script prepares a **total of up to 10 checkpoints**, using a default reported
size range of **0.5–4B** and at most two checkpoints per broad family. Two existing
small checkpoints (SmolLM2 and Granite 3.3) count toward the ten and reuse their
user-supplied smoke evidence. The default submission therefore requests **eight
new GPU checks**. Hermes remains a separate 7B reference in the existing scored
pilot. Limits and candidate revisions are explicit in `config/model_exploration.json`.

The curated candidates come from the prior 758-candidate source/family review.
This is a purposive engineering shortlist, not random sampling or a statistical
validity guarantee. Related checkpoints are not counted as independent families.
Family mappings follow publisher anchors and declared ancestry, not architecture
names. Exact historical training-parent revisions remain unverified.

| Key | Checkpoint | Broad family | Existing smoke evidence |
|---|---|---|---|
| smollm2 | HuggingFaceTB/SmolLM2-1.7B-Instruct | SmolLM | User-supplied job 23876228 |
| granite33 | ibm-granite/granite-3.3-2b-instruct | Granite | User-supplied job 23877201 |
| qwen25_15b | Qwen/Qwen2.5-1.5B-Instruct | Qwen | New check |
| qwen3_06b | Qwen/Qwen3-0.6B | Qwen | New check |
| phi35_mini | microsoft/Phi-3.5-mini-instruct | Phi | New check |
| smollm3 | HuggingFaceTB/SmolLM3-3B | SmolLM | New check |
| granite41 | ibm-granite/granite-4.1-3b | Granite | New check |
| danube_18b | h2oai/h2o-danube-1.8b-chat | Danube | New check |
| nanbeige41 | Nanbeige/Nanbeige4.1-3B | Nanbeige | New check |
| minicpm5_1b | openbmb/MiniCPM5-1B | MiniCPM | New check |

The initial Danube3-500M candidate is explicitly deferred: its official template
rejects the common system-message format. MiniCPM is a metadata/template-based
replacement chosen before benchmark outputs, with non-thinking mode explicit.
The final ten span seven broad groups. No prompt roles were silently rewritten.

Reported tensor totals, not rounded repository names, determine the size screen.
For example, the Nanbeige candidate has about 3.93B reported parameters. Actual
loaded counts are recorded on UVA and may differ, especially with tied weights.
A difference is retained for review; it is not silently relabeled. A loaded
model outside the declared bounds stops before synthetic generation.

## Prepare locally: metadata/tokenizers only

From the Mac project root, using the existing isolated CPU environment:

```bash
.venv-evaluation/bin/python -m src.models.exploration --online --limit 10
```

This downloads pinned public configs, cards/license files and tokenizer assets,
not weights. It checks access, full safetensors inventory, standard license
declarations, dense text architectures, context of at least 8,192 tokens, native
configuration support and official chat templates. Declared custom mappings are
recorded; `trust_remote_code=False` is always enforced. Phi's old custom mapping
does not enable repository code: its native installed configuration must load.
Reasoning-capable candidates require explicit non-thinking template settings.
This is research smoke preparation; full evaluation terms/interface review is
still separate from license-tag checks.

Use offline replay after caching:

```bash
.venv-evaluation/bin/python -m src.models.exploration --limit 10
# Optional smaller subset/cap:
.venv-evaluation/bin/python -m src.models.exploration --limit 6 --max-parameters 2000000000
```

Only configured candidates are considered. This does not claim to discover every
eligible Hub model. Add reviewed pinned candidates to a versioned configuration
to extend the pool; broad discovery remains `python -m src.models.discovery`.
Preparation reports failures/shortfalls instead of silently relaxing bounds.
The generated archive binds the actual prepared cohort, code and tokenizer files
under an exploration ID. A different subset/configuration produces a new ID.
No held-out questions/gold, scored outputs, credentials or model weights enter it.

## Upload and validate on UVA

Upload `data/processed/model_exploration/small-model-exploration-upload.tar.gz`
and its `.sha256` file to the UVA home directory through Open OnDemand. Extract
into a separate folder so pending scored jobs keep their original files:

```bash
cd "$HOME"
sha256sum -c small-model-exploration-upload.tar.gz.sha256
mkdir -p "$HOME/agent-model-exploration-upload"
tar -xzf small-model-exploration-upload.tar.gz -C "$HOME/agent-model-exploration-upload"
cd "$HOME/agent-model-exploration-upload/agent-model-exploration"
bash scripts/hpc/setup_exploration.sh
```

Setup must print `cpu_runtime_validated`. It hashes the actual site image,
checks the observed software versions and replays all synthetic templates. It
reuses `/scratch/$USER/agent-dashboard-preflight/venv` without pip installation,
so the environment used by pending scored jobs is not modified. No GPU or weight
download is requested in this step.

## Submit one bundled Slurm array

```bash
bash scripts/hpc/submit_exploration.sh --test-only
bash scripts/hpc/submit_exploration.sh
```

By default this submits only keys in `PENDING_KEYS`: eight new checks for the
complete default cohort. Each task requests one A6000, four CPUs, 32 GB RAM and
20 minutes using `uvads-graduate-orientation` / class QoS. One task runs at a time
within the array; other existing arrays have their own limits.

Optionally wait until the current two scored arrays stop before these checks:

```bash
bash scripts/hpc/submit_exploration.sh --test-only --after-jobs 23918736,23919346
bash scripts/hpc/submit_exploration.sh --after-jobs 23918736,23919346
```

Use one submission approach. `afterany` waits for those arrays regardless of
success/failure; it is scheduling coordination, not scored-result approval. Use
currently known job IDs; Slurm can reject dependencies on expired job records.

You may pass specific keys to submit a subset, or `--include-known` to explicitly
rerun all prepared candidates. `--max-parallel 2` requests two active tasks within
the array, subject to allocation limits; the default remains one.

Weights are downloaded only inside GPU jobs, using immutable Hub revisions and
the existing scratch cache. Only safetensors are loaded, BF16/eager attention are
explicit, and actual parameters, weight hashes, runtime, memory and synthetic
outputs are recorded. The per-item 120-second generation limit is checked at
decoding boundaries and cannot preempt a stalled CUDA kernel; Slurm provides the
job's hard wall limit. Cache storage/download volume depends on actual weight
files; rounded parameter names are not storage estimates.

Completed model reports are reused on resubmission after integrity checks. A
writer lock prevents duplicate writers; failed/interrupted attempts count toward
a three-attempt limit per model. Poor JSON/tool selection is retained as observed
development output and does not trigger a quality retry or remove a model.

## Collect the exploration evidence

Monitor `squeue -u "$USER"` and `logs/exploration-ARRAY_TASK.out/.err`. Reports are
under `/scratch/$USER/agent-dashboard-model-exploration/EXPLORATION_ID/MODEL_KEY/`.
After tasks stop:

```bash
bash scripts/hpc/export_exploration.sh
```

Download the printed reports archive and checksum. Review load failures,
parameter discrepancies, template behavior and measured memory before approving
new scored jobs. These three synthetic fixtures never become benchmark accuracy
or dashboard rankings. The original 600-case scored pilot and weekly pipelines
remain separate. Expanding the scored cohort requires a new explicit cohort/run
binding and common-context checks; this exploration does not silently add models
to the existing frozen experiment.

References: [Hub pinned downloads](https://huggingface.co/docs/huggingface_hub/en/guides/download),
[Slurm arrays](https://slurm.schedmd.com/job_array.html).

## Scored expansion after returned reports

All eight new original GPU smoke reports were returned and checked. The next main-protocol scored bundle admits seven; Nanbeige remains deferred because a documented compatible non-thinking mode was not established in its pinned card/template. This is an interface-policy decision, independent of answer correctness. See [SMALL_MODEL_EVALUATION.md](SMALL_MODEL_EVALUATION.md) for the exact seven-model cohort, original-sample reuse and bundled UVA commands. The exploration manifest and original reports remain unchanged.
