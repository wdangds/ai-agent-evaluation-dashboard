#!/bin/bash
#SBATCH --job-name=agent-smoke
#SBATCH --account=uvads-graduate-orientation
#SBATCH --qos=class
#SBATCH --partition=gpu
#SBATCH --gres=gpu:a6000:1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=32G
#SBATCH --time=00:20:00
#SBATCH --output=preflight-%j.out
#SBATCH --error=preflight-%j.err

# Submit from the transferred project root in a LOGIN shell, not an OOD compute app.
# First validate the scheduler request: sbatch --test-only scripts/hpc/preflight.slurm
# Single job: pass one model key. For an array, pass all keys and select by task ID.
set -Eeuo pipefail
trap 'preflight_status=$?; printf "Preflight failed at %s:%s (exit %s)\n" "${BASH_SOURCE[0]}" "$LINENO" "$preflight_status" >&2; exit "$preflight_status"' ERR
printf 'Starting preflight job %s\n' "${SLURM_JOB_ID:-unknown}"
module purge
module load apptainer/1.4.5
module load pytorch/2.11.0

preflight_root="$SLURM_SUBMIT_DIR"
preflight_scratch="/scratch/$USER/agent-dashboard-preflight"
preflight_python="$preflight_scratch/venv/bin/python"
preflight_image="$CONTAINERDIR/pytorch-2.11.0.sif"
if [[ -n "${SLURM_ARRAY_TASK_ID:-}" ]]; then
    preflight_index="$SLURM_ARRAY_TASK_ID"
    if [[ ! "$preflight_index" =~ ^[0-9]+$ ]] || \
       (( preflight_index >= $# )); then
        printf 'Array task index has no corresponding model argument: %s\n' "$preflight_index" >&2
        exit 2
    fi
    preflight_models=("$@")
    preflight_model="${preflight_models[$preflight_index]}"
else
    if (( $# > 1 )); then
        printf 'Multiple model keys require an array; use submit_preflight.sh.\n' >&2
        exit 2
    fi
    preflight_model="${1:-smollm2}"
fi

test -f "$preflight_root/config/pilot_preflight.json"
# Container-created Python symlinks may not resolve on the host. Validate the
# environment marker here; Python itself is launched inside Apptainer below.
test -f "$preflight_scratch/venv/pyvenv.cfg"
test -f "$preflight_image"
mkdir -p "$preflight_scratch/hf-home" "$preflight_scratch/hub"
export APPTAINERENV_HF_HOME="$preflight_scratch/hf-home"
export APPTAINERENV_HF_HUB_DISABLE_IMPLICIT_TOKEN=1
export APPTAINERENV_TOKENIZERS_PARALLELISM=false
export APPTAINERENV_OMP_NUM_THREADS="$SLURM_CPUS_PER_TASK"
cd "$preflight_root"
printf 'Launching %s inside %s\n' "$preflight_model" "$preflight_image"

apptainer exec --nv --bind "$preflight_root,$preflight_scratch" "$preflight_image" \
    "$preflight_python" -m src.evaluation.preflight \
    --mode gpu --model-key "$preflight_model" \
    --cache-dir "$preflight_scratch/hub" \
    --output-dir "$preflight_scratch/reports"
