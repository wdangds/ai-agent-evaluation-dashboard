#!/bin/bash
# A small total job budget across existing frozen experiments; no new inference protocol.
set -Eeuo pipefail
control_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
action="${1:-submit}"
budget="${EVALUATION_JOB_BUDGET:-100}"
[[ "$action" == submit || "$action" == check ]] || {
    printf 'Usage: bash %s submit|check\n' "$0" >&2; exit 2;
}
[[ "$budget" =~ ^[1-9][0-9]{0,2}$ ]] && (( 10#$budget <= 500 )) || exit 2
plan="$control_dir/batch.tsv"
test -f "$plan"
planned=0
while IFS=$'\t' read -r engine track quota suite_id; do
    [[ "$engine" == engine || -z "$engine" ]] && continue
    [[ "$engine" == full || "$engine" == diversity || "$engine" == recovery ]] || exit 2
    [[ "$track" =~ ^[a-z][a-z0-9_]*$ && "$suite_id" =~ ^[0-9a-f]{64}$ ]] || exit 2
    [[ "$quota" =~ ^[1-9][0-9]{0,2}$ ]] && (( 10#$quota <= 500 )) || exit 2
    planned=$((planned+quota))
done < "$plan"
(( planned <= budget )) || { printf 'Plan exceeds total budget (%s > %s).\n' "$planned" "$budget" >&2; exit 2; }
run_dir="$(mktemp -d "$control_dir/submission-XXXXXX")"
printf 'engine\ttrack\tselected_tasks\tstatus\n' > "$run_dir/receipt.tsv"
total=0
arrays=0
failures=0
while IFS=$'\t' read -r engine track quota suite_id; do
    [[ "$engine" == engine || -z "$engine" ]] && continue
    if [[ "$engine" == full ]]; then
        upload="${AGENT_FULL_SUITE_ROOT:-$HOME/agent-full-evaluation-upload/agent-full-dataset-evaluation}"
        job_name="af-$track-${suite_id:0:6}"
        command=(env AGENT_FULL_SUITE_ROOT="$upload" bash "$control_dir/path_recovery.sh" submit "$track")
    else
        upload="${AGENT_DIVERSITY_ROOT:-$HOME/agent-diversity-upload/agent-diversity-evaluation}"
        job_name="ad-$track-${suite_id:0:6}"
        if [[ "$engine" == recovery ]]; then
            [[ "$track" == taskbench ]] || exit 2
            command=(env AGENT_DIVERSITY_ROOT="$upload" bash "$control_dir/taskbench/recover_taskbench.sh" submit)
        else
            command=(bash "$upload/scripts/hpc/diversity.sh" submit "$track")
        fi
    fi
    [[ "$(cat "$upload/SUITE_ID")" == "$suite_id" ]] || {
        printf 'Wrong frozen upload for %s.\n' "$track" >&2; exit 2;
    }
    if [[ -n "$(squeue -h -u "$USER" -n "$job_name" -o '%A')" ]]; then
        printf 'Skipping %s: an existing wave is running or queued.\n' "$track"
        printf '%s\t%s\t0\tactive_wave\n' "$engine" "$track" >> "$run_dir/receipt.tsv"
        continue
    fi
    command+=(--limit-tasks "$quota")
    if [[ "$action" == check ]]; then command+=(--test-only); fi
    log="$run_dir/$engine-$track.log"
    printf '\n%s: requesting up to %s pending tasks\n' "$track" "$quota"
    if "${command[@]}" > "$log" 2>&1; then
        cat "$log"
        selected="$(sed -nE 's/^[[:space:]]*"selected_tasks":[[:space:]]*([0-9]+),?[[:space:]]*$/\1/p' "$log" | tail -1)"
        [[ "$selected" =~ ^[0-9]+$ ]] && (( selected <= quota )) || {
            printf 'Unexpected planner output; inspect %s before retrying.\n' "$log" >&2; exit 2;
        }
        total=$((total+selected))
        if (( selected )); then arrays=$((arrays+1)); fi
        printf '%s\t%s\t%s\t%s\n' "$engine" "$track" "$selected" "$action" >> "$run_dir/receipt.tsv"
    else
        cat "$log"
        failures=$((failures+1))
        printf '%s\t%s\t0\terror\n' "$engine" "$track" >> "$run_dir/receipt.tsv"
    fi
done < "$plan"
printf '\n%s: %s GPU tasks across %s arrays (total budget %s).\n' "$action" "$total" "$arrays" "$budget"
printf 'Submission receipt: %s/receipt.tsv\n' "$run_dir"
printf 'Fewer tasks means some tracks are complete, active, or could not be submitted.\n'
(( failures == 0 ))
