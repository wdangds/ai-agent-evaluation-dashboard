#!/bin/bash
#SBATCH --job-name=agent-eval
#SBATCH --account=uvads-graduate-orientation
#SBATCH --qos=class
#SBATCH --partition=gpu
#SBATCH --gres=gpu:a6000:1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=32G
#SBATCH --time=02:00:00
#SBATCH --output=evaluation-%A_%a.out
#SBATCH --error=evaluation-%A_%a.err

set -Eeuo pipefail
trap 'evaluation_status=$?; printf "Evaluation stopped at line %s (exit %s); saved cases remain resumable.\n" "$LINENO" "$evaluation_status" >&2; exit "$evaluation_status"' ERR
evaluation_models=("$@")
evaluation_index="${SLURM_ARRAY_TASK_ID:-0}"
if [[ ! "$evaluation_index" =~ ^[0-9]+$ ]] || (( evaluation_index >= $# )); then
    printf 'Missing model argument for array task. Use submit_evaluation.sh.\n' >&2
    exit 2
fi
evaluation_model="${evaluation_models[$evaluation_index]}"
evaluation_root="$SLURM_SUBMIT_DIR"
if [[ ! "$evaluation_model" =~ ^[a-z][a-z0-9_]{0,31}$ ]]; then exit 2; fi
if [[ -f "$evaluation_root/MODEL_KEYS" ]]; then
    if ! grep -Fxq -- "$evaluation_model" "$evaluation_root/MODEL_KEYS"; then exit 2; fi
else
    case "$evaluation_model" in smollm2|granite33|hermes2) ;; *) exit 2 ;; esac
fi
evaluation_preflight="/scratch/$USER/agent-dashboard-preflight"
evaluation_output="/scratch/$USER/agent-dashboard-evaluation"
module purge
module load apptainer/1.4.5
module load pytorch/2.11.0
evaluation_image="$CONTAINERDIR/pytorch-2.11.0.sif"
test -f "$evaluation_preflight/venv/pyvenv.cfg"
test -f "$evaluation_root/runtime_gate.json"
test -f "$evaluation_image"
mkdir -p "$evaluation_output" "$evaluation_preflight/hub" "$evaluation_preflight/hf-home"
export APPTAINERENV_HF_HOME="$evaluation_preflight/hf-home"
export APPTAINERENV_HF_HUB_DISABLE_IMPLICIT_TOKEN=1
export APPTAINERENV_TOKENIZERS_PARALLELISM=false
export APPTAINERENV_OMP_NUM_THREADS="$SLURM_CPUS_PER_TASK"
export APPTAINERENV_PYTHONUNBUFFERED=1
cd "$evaluation_root"
printf 'Running %s, job %s, execution %s\n' "$evaluation_model" "$SLURM_JOB_ID" "$(cat EXECUTION_ID)"
apptainer exec --nv \
    --bind "$evaluation_root,$evaluation_preflight,$evaluation_output,$evaluation_image:$evaluation_image:ro" \
    "$evaluation_image" "$evaluation_preflight/venv/bin/python" \
    -m src.evaluation.scored_runner --mode run --model-key "$evaluation_model" \
    --image "$evaluation_image" --cache "$evaluation_preflight/hub" --output "$evaluation_output"
