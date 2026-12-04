#!/bin/bash
#SBATCH --job-name=model-explore
#SBATCH --account=uvads-graduate-orientation
#SBATCH --qos=class
#SBATCH --partition=gpu
#SBATCH --gres=gpu:a6000:1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=32G
#SBATCH --time=00:20:00
#SBATCH --output=exploration-%A_%a.out
#SBATCH --error=exploration-%A_%a.err
set -Eeuo pipefail
trap 'explore_status=$?; printf "Exploration stopped at line %s (exit %s); inspect logs and attempt report.\n" "$LINENO" "$explore_status" >&2; exit "$explore_status"' ERR
explore_models=("$@")
explore_index="${SLURM_ARRAY_TASK_ID:-0}"
if [[ ! "$explore_index" =~ ^[0-9]+$ ]] || (( explore_index >= $# )); then exit 2; fi
explore_model="${explore_models[$explore_index]}"
explore_root="$SLURM_SUBMIT_DIR"
explore_preflight="/scratch/$USER/agent-dashboard-preflight"
explore_reports="/scratch/$USER/agent-dashboard-model-exploration"
module purge
module load apptainer/1.4.5
module load pytorch/2.11.0
explore_image="$CONTAINERDIR/pytorch-2.11.0.sif"
test -f "$explore_preflight/venv/pyvenv.cfg"
test -f "$explore_root/runtime_gate.json"
mkdir -p "$explore_reports" "$explore_preflight/hub" "$explore_preflight/hf-home"
export APPTAINERENV_HF_HOME="$explore_preflight/hf-home"
export APPTAINERENV_HF_HUB_DISABLE_IMPLICIT_TOKEN=1
export APPTAINERENV_TOKENIZERS_PARALLELISM=false
export APPTAINERENV_PYTHONUNBUFFERED=1
export APPTAINERENV_OMP_NUM_THREADS="$SLURM_CPUS_PER_TASK"
cd "$explore_root"
printf 'Exploring %s in job %s\n' "$explore_model" "$SLURM_JOB_ID"
apptainer exec --nv \
    --bind "$explore_root,$explore_preflight,$explore_reports,$explore_image:$explore_image:ro" \
    "$explore_image" "$explore_preflight/venv/bin/python" \
    -m src.evaluation.exploration --mode gpu --model-key "$explore_model" \
    --image "$explore_image" --cache "$explore_preflight/hub" --reports "$explore_reports"
