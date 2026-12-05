#!/bin/bash
# Generic submission: bash scripts/hpc/submit_suite.sh DATASET_KEY [options].
set -euo pipefail
suite_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
suite_dataset="${1:?Dataset key required}"
shift
[[ "$suite_dataset" =~ ^[a-z][a-z0-9_]*$ ]] || exit 2
test -f "$suite_root/datasets/$suite_dataset/manifest.json"
suite_parallel=1
suite_test=false
while (( $# )); do
    case "$1" in
        --test-only) suite_test=true; shift ;;
        --max-parallel)
            if (( $# < 2 )) || [[ ! "$2" =~ ^[12]$ ]]; then
                printf '%s\n' '--max-parallel must be 1 or 2.' >&2; exit 2
            fi
            suite_parallel="$2"; shift 2 ;;
        *) printf 'Unknown option: %s\n' "$1" >&2; exit 2 ;;
    esac
done
test -f "$suite_root/gates/$suite_dataset.json"
suite_id="$(cat "$suite_root/SUITE_ID")"
[[ "$suite_id" =~ ^[0-9a-f]{64}$ ]] || exit 2
suite_name="ae-$suite_dataset-${suite_id:0:6}"
suite_active="$(squeue -h -u "$USER" -n "$suite_name" -o '%A')"
if [[ -n "$suite_active" ]]; then
    printf 'This dataset already has queued/running tasks. Monitor them instead of resubmitting.\n' >&2
    exit 2
fi
mkdir -p "$suite_root/logs/$suite_dataset"
cd "$suite_root"
suite_models=()
while IFS= read -r suite_model; do
    suite_models+=("$suite_model")
done < "$suite_root/MODEL_KEYS"
suite_count="${#suite_models[@]}"
(( suite_count > 0 )) || exit 2
suite_args=(--chdir="$suite_root" --job-name="$suite_name" --array="0-$((suite_count-1))%$suite_parallel"
    --output="$suite_root/logs/$suite_dataset/%A_%a.out"
    --error="$suite_root/logs/$suite_dataset/%A_%a.err"
    "$suite_root/scripts/hpc/suite.slurm" "$suite_dataset")
if [[ "$suite_test" == true ]]; then
    exec sbatch --test-only "${suite_args[@]}"
fi
suite_job="$(sbatch --parsable "${suite_args[@]}")"
printf '%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "$suite_dataset" "$suite_job" >> "$suite_root/logs/submissions.tsv"
printf 'Submitted %s: array %s, %s models. Monitor: squeue -j %s\n' "$suite_dataset" "$suite_job" "$suite_count" "${suite_job%%;*}"
