#!/bin/bash
# Generated target inventory; native planners inspect current UVA journals.
set -Eeuo pipefail
controls="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
action="${1:-submit}"; shift || true
limit=500
args=()
case "$action" in check) args+=(--test-only) ;; submit) ;; *) exit 2 ;; esac
while (( $# )); do
    case "$1" in
        --limit-tasks) [[ "${2:-}" =~ ^[1-9][0-9]{0,2}$ ]] && (( 10#$2 <= 500 )) || exit 2; limit="$2"; shift 2 ;;
        *) exit 2 ;;
    esac
done
args+=(--limit-tasks "$limit")
full="${AGENT_FULL_SUITE_ROOT:-$HOME/agent-full-evaluation-upload/agent-full-dataset-evaluation}"
diversity="${AGENT_DIVERSITY_ROOT:-$HOME/agent-diversity-upload/agent-diversity-evaluation}"
receipt="$(mktemp "$controls/resume-receipt-XXXXXX.tsv")"
printf 'engine\ttrack\tstatus\n' > "$receipt"
failures=0
while IFS=$'\t' read -r engine track suite_id; do
    [[ "$engine" == engine || -z "$engine" ]] && continue
    [[ "$track" =~ ^[a-z][a-z0-9_]*$ && "$suite_id" =~ ^[0-9a-f]{64}$ ]] || exit 2
    if [[ "$engine" == full ]]; then root="$full"; name="af-$track-${suite_id:0:6}"
    elif [[ "$engine" == diversity || "$engine" == recovery ]]; then root="$diversity"; name="ad-$track-${suite_id:0:6}"
    else exit 2; fi
    [[ "$(cat "$root/SUITE_ID")" == "$suite_id" ]] || { printf 'Wrong frozen upload for %s.\n' "$track" >&2; exit 2; }
    if [[ -n "$(squeue -h -u "$USER" -n "$name" -o '%A')" ]]; then
        printf '%s: existing wave is active; skipped.\n' "$track"
        printf '%s\t%s\tactive\n' "$engine" "$track" >> "$receipt"; continue
    fi
    printf '\nResuming %s (%s)\n' "$track" "$engine"
    case "$engine" in
        full) command=(env AGENT_FULL_SUITE_ROOT="$root" bash "$controls/recovery/path_recovery.sh" submit "$track") ;;
        recovery) command=(env AGENT_DIVERSITY_ROOT="$root" bash "$controls/recovery/taskbench/recover_taskbench.sh" submit) ;;
        diversity) command=(bash "$root/scripts/hpc/diversity.sh" submit "$track") ;;
    esac
    if "${command[@]}" "${args[@]}"; then
        printf '%s\t%s\t%s\n' "$engine" "$track" "$action" >> "$receipt"
    else
        printf '%s\t%s\terror\n' "$engine" "$track" >> "$receipt"
        failures=$((failures+1))
    fi
done < "$controls/remaining.tsv"
printf '\nReceipt: %s\n' "$receipt"
printf 'After these waves stop, repeat this command until pending_tasks=0 and exhausted_tasks=0.\n'
(( failures == 0 ))
