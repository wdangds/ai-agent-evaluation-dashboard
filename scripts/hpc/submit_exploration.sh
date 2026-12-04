#!/bin/bash
# One independent GPU task per candidate. Default: only candidates without prior smoke evidence.
set -euo pipefail
explore_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
explore_test=false
explore_parallel=1
explore_list=PENDING_KEYS
explore_dependency=""
while (( $# )); do
    case "$1" in
        --test-only) explore_test=true; shift ;;
        --include-known) explore_list=MODEL_KEYS; shift ;;
        --max-parallel)
            if (( $# < 2 )) || [[ ! "$2" =~ ^[12]$ ]]; then
                printf '%s\n' '--max-parallel must be 1 or 2.' >&2; exit 2
            fi
            explore_parallel="$2"; shift 2 ;;
        --after-jobs)
            if (( $# < 2 )) || [[ ! "$2" =~ ^[0-9]+(,[0-9]+)*$ ]]; then
                printf '%s\n' '--after-jobs requires comma-separated numeric job IDs.' >&2; exit 2
            fi
            explore_dependency="afterany:${2//,/:}"; shift 2 ;;
        --*) printf 'Unknown option: %s\n' "$1" >&2; exit 2 ;;
        *) break ;;
    esac
done
test -f "$explore_root/runtime_gate.json"
test -f "$explore_root/EXPLORATION_ID"
if (( $# == 0 )); then
    explore_defaults=()
    while IFS= read -r explore_key; do
        [[ -z "$explore_key" ]] || explore_defaults+=("$explore_key")
    done < "$explore_root/$explore_list"
    set -- "${explore_defaults[@]}"
fi
if (( $# == 0 )); then printf 'No new models need exploration.\n'; exit 0; fi
if (( $# > 10 )); then printf 'At most 10 model tasks are allowed.\n' >&2; exit 2; fi
explore_allowed=" $(tr '\n' ' ' < "$explore_root/MODEL_KEYS")"
explore_seen=" "
for explore_key in "$@"; do
    if [[ ! "$explore_key" =~ ^[a-z0-9_]+$ ]] || [[ "$explore_allowed" != *" $explore_key "* ]]; then
        printf 'Unknown exploration model: %s\n' "$explore_key" >&2; exit 2
    fi
    if [[ "$explore_seen" == *" $explore_key "* ]]; then printf 'Duplicate model key.\n' >&2; exit 2; fi
    explore_seen+="$explore_key "
done
mkdir -p "$explore_root/logs"
explore_args=(--chdir="$explore_root" --array="0-$(($# - 1))%$explore_parallel"
    --output="$explore_root/logs/exploration-%A_%a.out"
    --error="$explore_root/logs/exploration-%A_%a.err")
if [[ -n "$explore_dependency" ]]; then explore_args+=(--dependency="$explore_dependency"); fi
explore_args+=("$explore_root/scripts/hpc/exploration.slurm" "$@")
if [[ "$explore_test" == true ]]; then exec sbatch --test-only "${explore_args[@]}"; fi
explore_job="$(sbatch --parsable "${explore_args[@]}")"
printf '%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "$explore_job" "$*" >> "$explore_root/logs/submissions.tsv"
printf 'Submitted exploration array %s (%s). Monitor: squeue -j %s\n' "$explore_job" "$*" "${explore_job%%;*}"
