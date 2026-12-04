#!/bin/bash
# Submit from a UVA login shell; no container or Python is needed for submission.
# One array task per model; one GPU at a time by default. Task order is not fixed.
set -euo pipefail

preflight_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
preflight_parallel=1
preflight_submit_command=(sbatch)
while (( $# )); do
    case "$1" in
        --test-only)
            preflight_submit_command+=(--test-only)
            shift
            ;;
        --max-parallel)
            if (( $# < 2 )) || [[ ! "$2" =~ ^[1-9][0-9]*$ ]]; then
                printf '%s\n' '--max-parallel requires a positive integer.' >&2
                exit 2
            fi
            preflight_parallel="$2"
            shift 2
            ;;
        --*)
            printf 'Unknown option: %s\n' "$1" >&2
            exit 2
            ;;
        *) break ;;
    esac
done
if (( $# == 0 )); then
    printf 'Usage: bash %s [--test-only] [--max-parallel N] MODEL_KEY ...\n' "$0" >&2
    exit 2
fi
# The pinned manifest in the runner remains authoritative for valid model keys.
for preflight_key in "$@"; do
    if [[ ! "$preflight_key" =~ ^[a-zA-Z0-9_-]+$ ]]; then
        printf 'Invalid model-key syntax: %s\n' "$preflight_key" >&2
        exit 2
    fi
done
preflight_last_index=$(( $# - 1 ))
exec "${preflight_submit_command[@]}" \
    --chdir="$preflight_root" \
    --array="0-$preflight_last_index%$preflight_parallel" \
    --output="$preflight_root/preflight-%A_%a.out" \
    --error="$preflight_root/preflight-%A_%a.err" \
    "$preflight_root/scripts/hpc/preflight.slurm" "$@"
