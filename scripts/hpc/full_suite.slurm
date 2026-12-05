#!/bin/bash
#SBATCH --account=uvads-graduate-orientation
#SBATCH --qos=class
#SBATCH --partition=gpu
#SBATCH --gres=gpu:a6000:1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=32G
#SBATCH --time=02:00:00
set -Eeuo pipefail
trap 'suite_code=$?; printf "Worker stopped at line %s (exit %s). Journals remain resumable.\n" "$LINENO" "$suite_code" >&2; exit "$suite_code"' ERR
suite_plan="${1:?Frozen wave plan required}"
suite_index="${SLURM_ARRAY_TASK_ID:?Submit through a full-suite wrapper}"
[[ "$suite_index" =~ ^[0-9]+$ ]] || exit 2
source "$SLURM_SUBMIT_DIR/scripts/hpc/full_suite_env.sh"
export APPTAINERENV_OMP_NUM_THREADS="$SLURM_CPUS_PER_TASK"
apptainer exec --nv --bind "$suite_root,$suite_preflight,$suite_output,$suite_image:$suite_image:ro" \
    "$suite_image" "$suite_preflight/venv/bin/python" -m src.evaluation.full_suite_runner \
    --mode run --task-plan "$suite_plan" --task-index "$suite_index" --image "$suite_image" \
    --cache "$suite_preflight/hub" --output "$suite_output"
