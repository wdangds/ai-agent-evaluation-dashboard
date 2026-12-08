#!/bin/bash
# Full datasets in bounded resumable waves, isolated from the existing af-* jobs.
set -Eeuo pipefail
action="${1:-}"
shift || true
if [[ "$action" == worker ]]; then
    diversity_root="$(cd "${1:?root required}" && pwd -P)"
    shift
else
    diversity_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)"
fi
diversity_scratch="/scratch/$USER/agent-dashboard-diversity"
diversity_preflight="/scratch/$USER/agent-dashboard-preflight"
module purge
module load apptainer/1.4.5
module load pytorch/2.11.0
diversity_image="$CONTAINERDIR/pytorch-2.11.0.sif"
test -f "$diversity_image"
test -f "$diversity_preflight/venv/pyvenv.cfg"
mkdir -p "$diversity_scratch" "$diversity_preflight/hub" "$diversity_preflight/hf-home"
export APPTAINERENV_HF_HOME="$diversity_preflight/hf-home"
export APPTAINERENV_HF_HUB_DISABLE_IMPLICIT_TOKEN=1
export APPTAINERENV_TOKENIZERS_PARALLELISM=false
export APPTAINERENV_PYTHONUNBUFFERED=1
export APPTAINERENV_OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK:-4}"
diversity_exec=(apptainer exec --bind "$diversity_root:/agent-diversity,$diversity_preflight,$diversity_scratch,$diversity_image:$diversity_image:ro" --pwd /agent-diversity)
if [[ "$action" == worker ]]; then diversity_exec+=(--nv); fi
diversity_exec+=("$diversity_image" "$diversity_preflight/venv/bin/python" -m src.evaluation.diversity)
diversity_id="$(cat "$diversity_root/SUITE_ID")"
[[ "$diversity_id" =~ ^[0-9a-f]{64}$ ]] || exit 2
case "$action" in
    setup)
        "${diversity_exec[@]}" validate --root /agent-diversity --image "$diversity_image"
        ;;
    worker)
        diversity_plan="${1:?relative plan required}"
        [[ "$diversity_plan" == plans/* && "$diversity_plan" != *..* ]] || exit 2
        "${diversity_exec[@]}" worker --root /agent-diversity --image "$diversity_image" \
            --plan "/agent-diversity/$diversity_plan" --task-index "${SLURM_ARRAY_TASK_ID:?}"
        ;;
    submit)
        diversity_track="${1:?track or smoke required}"
        shift
        diversity_limit=100
        diversity_parallel=1
        diversity_test=false
        while (( $# )); do
            case "$1" in
                --limit-tasks) [[ "${2:-}" =~ ^[1-9][0-9]{0,2}$ ]] && (( 10#$2 <= 500 )) || exit 2; diversity_limit="$2"; shift 2 ;;
                --max-parallel) [[ "${2:-}" =~ ^[12]$ ]] || exit 2; diversity_parallel="$2"; shift 2 ;;
                --test-only) diversity_test=true; shift ;;
                *) printf 'Unknown option: %s\n' "$1" >&2; exit 2 ;;
            esac
        done
        [[ "$diversity_track" =~ ^[a-z][a-z0-9_]*$ ]] || exit 2
        diversity_name="ad-$diversity_track-${diversity_id:0:6}"
        mkdir -p "$diversity_root/plans" "$diversity_root/logs/$diversity_track"
        diversity_lock="$diversity_root/plans/.submit-$diversity_track.lock"
        mkdir "$diversity_lock" || { printf 'Another submission is planning this track.\n' >&2; exit 2; }
        trap 'rmdir "$diversity_lock"' EXIT
        diversity_active="$(squeue -h -u "$USER" -n "$diversity_name" -o '%A')"
        if [[ -n "$diversity_active" ]]; then
            printf '%s already has running/queued tasks. Wait for that wave to stop.\n' "$diversity_track" >&2
            exit 2
        fi
        diversity_container_plan="$("${diversity_exec[@]}" plan --root /agent-diversity --track "$diversity_track" --limit-tasks "$diversity_limit")"
        [[ "$diversity_container_plan" == /agent-diversity/plans/* ]] || exit 2
        diversity_plan="${diversity_container_plan#/agent-diversity/}"
        diversity_host_plan="$diversity_root/$diversity_plan"
        cat "${diversity_host_plan%.tsv}.json"
        diversity_count="$(wc -l < "$diversity_host_plan")"
        diversity_count="${diversity_count//[[:space:]]/}"
        if (( diversity_count == 0 )); then
            printf 'No runnable tasks. Require pending_tasks=0 and exhausted_tasks=0 before claiming complete coverage.\n'
            exit 0
        fi
        diversity_time=02:00:00
        if [[ "$diversity_track" == smoke ]]; then diversity_time=00:20:00; fi
        diversity_args=(--account=uvads-graduate-orientation --qos=class --partition=gpu
            --gres=gpu:a6000:1 --ntasks=1 --cpus-per-task=4 --mem=32G --time="$diversity_time"
            --job-name="$diversity_name" --chdir="$diversity_root"
            --array="0-$((diversity_count-1))%$diversity_parallel"
            --output="$diversity_root/logs/$diversity_track/%A_%a.out"
            --error="$diversity_root/logs/$diversity_track/%A_%a.err"
            "$diversity_root/scripts/hpc/diversity.slurm" "$diversity_root" "$diversity_plan")
        if [[ "$diversity_test" == true ]]; then
            sbatch --test-only "${diversity_args[@]}"
        else
            diversity_job="$(sbatch --parsable "${diversity_args[@]}")"
            printf '%s\t%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "$diversity_track" "$diversity_job" "$diversity_plan" >> "$diversity_root/logs/submissions.tsv"
            printf 'Submitted %s: %s (%s tasks). Monitor: squeue -j %s\n' "$diversity_track" "$diversity_job" "$diversity_count" "${diversity_job%%;*}"
        fi
        ;;
    export)
        diversity_active="$(squeue -h -u "$USER" -o '%j' | awk -v suffix="-${diversity_id:0:6}" '/^ad-/ && index($0,suffix) {print}')"
        if [[ -n "$diversity_active" ]]; then
            printf 'This diversity bundle has active tasks. Export after its waves stop.\n' >&2
            exit 2
        fi
        diversity_return="$HOME/diversity-results-${diversity_id:0:12}"
        mkdir -p "$diversity_return"
        # Add the host destination to the existing stable container command.
        apptainer exec --bind "$diversity_root:/agent-diversity,$diversity_scratch,$diversity_preflight,$diversity_return" \
            --pwd /agent-diversity "$diversity_image" "$diversity_preflight/venv/bin/python" \
            -m src.evaluation.diversity export --root /agent-diversity --destination "$diversity_return"
        ;;
    *) printf 'Usage: bash scripts/hpc/diversity.sh setup | submit TRACK [--test-only] [--limit-tasks N] [--max-parallel 1|2] | export\n' >&2; exit 2 ;;
esac
