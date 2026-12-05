#!/bin/bash
# One bounded wave per dataset; run again after it stops to resume/fill the next wave.
set -Eeuo pipefail
suite_dataset="${1:?Dataset key required}"
shift
[[ "$suite_dataset" =~ ^[a-z][a-z0-9_]*$ ]] || exit 2
suite_parallel=1
suite_limit=100
suite_test=false
while (( $# )); do
    case "$1" in
        --test-only) suite_test=true; shift ;;
        --max-parallel)
            if (( $# < 2 )) || [[ ! "$2" =~ ^[12]$ ]]; then
                printf '%s\n' '--max-parallel must be 1 or 2.' >&2; exit 2
            fi
            suite_parallel="$2"; shift 2 ;;
        --limit-tasks)
            if (( $# < 2 )) || [[ ! "$2" =~ ^[1-9][0-9]{0,2}$ ]] || (( 10#$2 > 500 )); then
                printf '%s\n' '--limit-tasks must be between 1 and 500.' >&2; exit 2
            fi
            suite_limit="$2"; shift 2 ;;
        *) printf 'Unknown option: %s\n' "$1" >&2; exit 2 ;;
    esac
done
source "$(dirname "${BASH_SOURCE[0]}")/full_suite_env.sh"
test -f "$suite_root/datasets/$suite_dataset/coverage.json"
suite_id="$(cat "$suite_root/SUITE_ID")"
[[ "$suite_id" =~ ^[0-9a-f]{64}$ ]] || exit 2
suite_name="af-$suite_dataset-${suite_id:0:6}"
mkdir -p "$suite_root/plans"
suite_lock="$suite_root/plans/.submit-$suite_dataset.lock"
if ! mkdir "$suite_lock"; then
    printf 'Another submission is planning this dataset.\n' >&2; exit 2
fi
trap 'rmdir "$suite_lock"' EXIT
suite_active="$(squeue -h -u "$USER" -n "$suite_name" -o '%A')"
if [[ -n "$suite_active" ]]; then
    printf '%s already has active tasks. Wait for this wave to stop.\n' "$suite_dataset" >&2; exit 2
fi
suite_plan="$("${suite_exec[@]}" -m src.evaluation.full_suite_control plan --dataset "$suite_dataset" --limit-tasks "$suite_limit")"
suite_count="$(wc -l < "$suite_plan")"
suite_count="${suite_count//[[:space:]]/}"
cat "${suite_plan%.tsv}.json"
if (( suite_count == 0 )); then
    printf 'No runnable tasks: all complete, or retry limits need investigation.\n'
    exit 0
fi
mkdir -p "$suite_root/logs/$suite_dataset"
suite_args=(--chdir="$suite_root" --job-name="$suite_name" --array="0-$((suite_count-1))%$suite_parallel"
    --output="$suite_root/logs/$suite_dataset/%A_%a.out"
    --error="$suite_root/logs/$suite_dataset/%A_%a.err"
    "$suite_root/scripts/hpc/full_suite.slurm" "$suite_plan")
if [[ "$suite_test" == true ]]; then
    sbatch --test-only "${suite_args[@]}"
else
    suite_job="$(sbatch --parsable "${suite_args[@]}")"
    printf '%s\t%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "$suite_dataset" "$suite_job" "$suite_plan" >> "$suite_root/logs/full-submissions.tsv"
    printf 'Submitted %s: %s tasks, array %s. Monitor: squeue -j %s\n' "$suite_dataset" "$suite_count" "$suite_job" "${suite_job%%;*}"
fi
