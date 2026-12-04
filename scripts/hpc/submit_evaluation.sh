#!/bin/bash
# One array task per model, with one active GPU job by default. Safe to resume the same bundle.
set -euo pipefail
evaluation_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
evaluation_parallel=1
evaluation_test=false
while (( $# )); do
    case "$1" in
        --test-only) evaluation_test=true; shift ;;
        --max-parallel)
            if (( $# < 2 )) || [[ ! "$2" =~ ^[12]$ ]]; then
                printf '%s\n' '--max-parallel must be 1 or 2.' >&2; exit 2
            fi
            evaluation_parallel="$2"; shift 2 ;;
        --*) printf 'Unknown option: %s\n' "$1" >&2; exit 2 ;;
        *) break ;;
    esac
done
evaluation_allowed=" smollm2 granite33 "
if [[ -f "$evaluation_root/MODEL_KEYS" ]]; then
    evaluation_allowed=" $(tr '\n' ' ' < "$evaluation_root/MODEL_KEYS")"
fi
if (( $# == 0 )); then
    if [[ -f "$evaluation_root/MODEL_KEYS" ]]; then
        evaluation_defaults=()
        while IFS= read -r evaluation_key; do
            evaluation_defaults+=("$evaluation_key")
        done < "$evaluation_root/MODEL_KEYS"
        set -- "${evaluation_defaults[@]}"
    else
        set -- smollm2 granite33
    fi
fi
if (( $# == 0 )); then printf 'No frozen models available.\n' >&2; exit 2; fi
evaluation_seen=" "
for evaluation_model in "$@"; do
    case "$evaluation_model" in smollm2|granite33|hermes2) ;; *)
        printf 'Model not in this frozen pilot: %s\n' "$evaluation_model" >&2; exit 2 ;; esac
    if [[ "$evaluation_allowed" != *" $evaluation_model "* ]]; then
        printf 'Model not in this frozen pilot: %s\n' "$evaluation_model" >&2; exit 2
    fi
    if [[ "$evaluation_seen" == *" $evaluation_model "* ]]; then
        printf 'Duplicate model key.\n' >&2; exit 2
    fi
    evaluation_seen+="$evaluation_model "
done
test -f "$evaluation_root/runtime_gate.json"
test -f "$evaluation_root/EXECUTION_ID"
mkdir -p "$evaluation_root/logs"
evaluation_args=(
    --chdir="$evaluation_root" --array="0-$(($# - 1))%$evaluation_parallel"
    --output="$evaluation_root/logs/evaluation-%A_%a.out"
    --error="$evaluation_root/logs/evaluation-%A_%a.err"
    "$evaluation_root/scripts/hpc/evaluation.slurm" "$@"
)
if [[ "$evaluation_test" == true ]]; then
    exec sbatch --test-only "${evaluation_args[@]}"
fi
evaluation_job="$(sbatch --parsable "${evaluation_args[@]}")"
printf '%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "$evaluation_job" "$*" >> "$evaluation_root/logs/submissions.tsv"
printf 'Submitted evaluation array %s (%s). Monitor with: squeue -j %s\n' \
    "$evaluation_job" "$*" "${evaluation_job%%;*}"
