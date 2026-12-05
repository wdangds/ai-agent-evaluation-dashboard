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
trap 'suite_code=$?; printf "Worker stopped at line %s (exit %s). Captured outcomes remain resumable.\n" "$LINENO" "$suite_code" >&2; exit "$suite_code"' ERR
suite_root="$SLURM_SUBMIT_DIR"
suite_dataset="${1:?Dataset key required}"
suite_index="${SLURM_ARRAY_TASK_ID:?Use a submit_<dataset>.sh script}"
[[ "$suite_index" =~ ^[0-9]$ ]] || exit 2
case "$suite_dataset" in bfcl|glaive|toolace|apigen|when2call) ;; *) exit 2 ;; esac
mapfile -t suite_models < "$suite_root/MODEL_KEYS"
[[ "${#suite_models[@]}" == 10 ]] || exit 2
suite_model="${suite_models[$suite_index]}"
suite_preflight="/scratch/$USER/agent-dashboard-preflight"
suite_output="/scratch/$USER/agent-dashboard-suite"
module purge
module load apptainer/1.4.5
module load pytorch/2.11.0
suite_image="$CONTAINERDIR/pytorch-2.11.0.sif"
mkdir -p "$suite_output" "$suite_preflight/hub" "$suite_preflight/hf-home"
export APPTAINERENV_HF_HOME="$suite_preflight/hf-home"
export APPTAINERENV_HF_HUB_DISABLE_IMPLICIT_TOKEN=1
export APPTAINERENV_TOKENIZERS_PARALLELISM=false
export APPTAINERENV_OMP_NUM_THREADS="$SLURM_CPUS_PER_TASK"
export APPTAINERENV_PYTHONUNBUFFERED=1
cd "$suite_root"
printf 'Dataset %s; model %s; job %s\n' "$suite_dataset" "$suite_model" "$SLURM_JOB_ID"
apptainer exec --nv --bind "$suite_root,$suite_preflight,$suite_output,$suite_image:$suite_image:ro" \
    "$suite_image" "$suite_preflight/venv/bin/python" -m src.evaluation.suite_runner \
    --mode run --dataset "$suite_dataset" --model-key "$suite_model" --image "$suite_image" \
    --cache "$suite_preflight/hub" --output "$suite_output"
