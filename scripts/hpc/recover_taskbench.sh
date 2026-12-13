#!/bin/bash
# Keep this helper and its resource folder outside the unchanged frozen upload.
set -Eeuo pipefail
action="${1:-}"
shift || true
recovery_root="${AGENT_DIVERSITY_ROOT:-$HOME/agent-diversity-upload/agent-diversity-evaluation}"
recovery_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
limit=100
test_only=false
case "$action" in
    check) (( $# == 0 )) || exit 2 ;;
    submit)
        while (( $# )); do
            case "$1" in
                --limit-tasks) [[ "${2:-}" =~ ^[1-9][0-9]{0,2}$ ]] && (( 10#$2 <= 500 )) || exit 2; limit="$2"; shift 2 ;;
                --test-only) test_only=true; shift ;;
                *) printf 'Unknown option: %s\n' "$1" >&2; exit 2 ;;
            esac
        done ;;
    worker)
        (( $# == 3 )) || exit 2
        recovery_root="$1"
        recovery_plan="$2"
        recovery_dir="$(cd "$3" && pwd -P)"
        [[ "$recovery_plan" == plans/taskbench/* && "$recovery_plan" != *..* ]] || exit 2
        [[ "${SLURM_ARRAY_TASK_ID:-}" =~ ^[0-9]+$ ]] || exit 2 ;;
    *) printf 'Usage: bash %s check | submit [--limit-tasks N] [--test-only]\n' "$0" >&2; exit 2 ;;
esac
recovery_root="$(cd "$recovery_root" && pwd -P)"
module purge
module load apptainer/1.4.5
module load pytorch/2.11.0
image="$CONTAINERDIR/pytorch-2.11.0.sif"
preflight="/scratch/$USER/agent-dashboard-preflight"
output="/scratch/$USER/agent-dashboard-diversity"
test -f "$preflight/venv/pyvenv.cfg"
test -f "$image"
mkdir -p "$output" "$preflight/hub" "$preflight/hf-home"
export APPTAINERENV_HF_HOME="$preflight/hf-home"
export APPTAINERENV_HF_HUB_DISABLE_IMPLICIT_TOKEN=1
export APPTAINERENV_TOKENIZERS_PARALLELISM=false
export APPTAINERENV_PYTHONUNBUFFERED=1
export APPTAINERENV_OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK:-4}"
runner=(apptainer exec --bind "$recovery_root:/agent-diversity,$recovery_dir:/taskbench-recovery:ro,$preflight,$output,$image:$image:ro" --pwd /agent-diversity)
if [[ "$action" == worker ]]; then runner+=(--nv); fi
runner+=("$image" "$preflight/venv/bin/python")
helper=(/taskbench-recovery/taskbench_recovery.py)
suite_id="$(cat "$recovery_root/SUITE_ID")"
[[ "$suite_id" =~ ^[0-9a-f]{64}$ ]] || exit 2
if [[ "$action" == check ]]; then
    "${runner[@]}" "${helper[@]}" check --root /agent-diversity
elif [[ "$action" == worker ]]; then
    "${runner[@]}" "${helper[@]}" worker --root /agent-diversity \
        --plan "/agent-diversity/$recovery_plan" --task-index "$SLURM_ARRAY_TASK_ID" \
        --image "$image" --output "$output" --cache "$preflight/hub"
else
    name="ad-taskbench-${suite_id:0:6}"
    mkdir -p "$recovery_root/plans" "$recovery_root/logs/taskbench"
    lock="$recovery_root/plans/.submit-taskbench.lock"
    mkdir "$lock" || { printf 'Another submission is planning TaskBench.\n' >&2; exit 2; }
    trap 'rmdir "$lock"' EXIT
    if [[ -n "$(squeue -h -u "$USER" -n "$name" -o '%A')" ]]; then
        printf 'TaskBench still has running/queued tasks. Wait for that wave to stop.\n' >&2
        exit 2
    fi
    # Cheap CPU validation precedes every new wave; no weights are loaded.
    "${runner[@]}" "${helper[@]}" check --root /agent-diversity
    container_plan="$("${runner[@]}" -m src.evaluation.diversity plan \
        --root /agent-diversity --track taskbench --limit-tasks "$limit" --output "$output")"
    [[ "$container_plan" == /agent-diversity/plans/taskbench/* ]] || exit 2
    relative_plan="${container_plan#/agent-diversity/}"
    host_plan="$recovery_root/$relative_plan"
    cat "${host_plan%.tsv}.json"
    count="$(wc -l < "$host_plan")"
    count="${count//[[:space:]]/}"
    if (( count == 0 )); then
        printf 'No runnable tasks; inspect pending_tasks and exhausted_tasks above.\n'
        exit 0
    fi
    arguments=(--account=uvads-graduate-orientation --qos=class --partition=gpu
        --gres=gpu:a6000:1 --ntasks=1 --cpus-per-task=4 --mem=32G --time=02:00:00
        --chdir="$recovery_root" --job-name="$name" --array="0-$((count-1))%1"
        --output="$recovery_root/logs/taskbench/%A_%a.out"
        --error="$recovery_root/logs/taskbench/%A_%a.err"
        "$recovery_dir/recover_taskbench.sh" worker "$recovery_root" "$relative_plan" "$recovery_dir")
    if [[ "$test_only" == true ]]; then
        sbatch --test-only "${arguments[@]}"
    else
        job="$(sbatch --parsable "${arguments[@]}")"
        printf '%s\ttaskbench\t%s\t%s\n' "$(date -u +%FT%TZ)" "$job" "$relative_plan" >> "$recovery_root/logs/submissions.tsv"
        printf 'Submitted recovered TaskBench wave: %s (%s tasks). Monitor: squeue -j %s\n' "$job" "$count" "${job%%;*}"
    fi
fi
