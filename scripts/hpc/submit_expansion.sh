#!/bin/bash
# Submit one full frozen model scope, split into arrays, with its own GPU smoke dependency.
set -Eeuo pipefail
controls="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
action="${1:-status}"; shift || true
if [[ "$action" == worker ]]; then
    root="$(cd "${1:?frozen root required}" && pwd -P)"; shift
    plan="${1:?relative plan required}"
    [[ "$plan" == plans/* && "$plan" != *..* ]] || exit 2
    export SLURM_ARRAY_TASK_ID="${SLURM_ARRAY_TASK_ID:-0}"
    exec bash "$root/scripts/hpc/diversity.sh" worker "$root" "$plan"
fi
root="$(cd "${AGENT_EXPANSION_ROOT:-$controls/../agent-diversity-evaluation}" && pwd -P)"
case "$action" in
    setup|export) exec bash "$root/scripts/hpc/diversity.sh" "$action" ;;
    submit|status) ;;
    *) printf 'Usage: bash submit_expansion.sh setup|status|submit MODEL|all [--test-only]|export\n' >&2; exit 2 ;;
esac
module purge
module load apptainer/1.4.5
module load pytorch/2.11.0
image="$CONTAINERDIR/pytorch-2.11.0.sif"
preflight="/scratch/$USER/agent-dashboard-preflight"
output="/scratch/$USER/agent-dashboard-diversity"
mkdir -p "$output"
export APPTAINERENV_TOKENIZERS_PARALLELISM=false
export APPTAINERENV_PYTHONUNBUFFERED=1
runner=(apptainer exec --bind "$root:/agent-diversity,$controls:/evaluation-controls:ro,$preflight,$output" --pwd /agent-diversity
    "$image" "$preflight/venv/bin/python" /evaluation-controls/expansion_plan.py)
if [[ "$action" == status ]]; then
    exec "${runner[@]}" status --root /agent-diversity --output "$output"
fi
model="${1:?MODEL or all required}"; shift
test_only=false
if [[ "${1:-}" == --test-only ]]; then test_only=true; shift; fi
(( $# == 0 )) || exit 2
if [[ "$model" == all ]]; then
    model_text="$("${runner[@]}" models --root /agent-diversity --output "$output")"
    models=()
    while IFS= read -r line; do models+=("$line"); done <<< "$model_text"
    failures=0
    for candidate in "${models[@]}"; do
        if [[ "$test_only" == true ]]; then
            bash "$controls/submit_expansion.sh" submit "$candidate" --test-only || failures=$((failures+1))
        else
            bash "$controls/submit_expansion.sh" submit "$candidate" || failures=$((failures+1))
        fi
    done
    (( failures == 0 )); exit
fi
[[ "$model" =~ ^[a-z][a-z0-9_]*$ ]] || exit 2
test -f "$root/runtime_gate.json" || { printf 'Run setup first.\n' >&2; exit 2; }
suite_id="$(cat "$root/SUITE_ID")"
[[ "$suite_id" =~ ^[0-9a-f]{64}$ ]] || exit 2
prefix="ad-$model-${suite_id:0:6}"
lock="$root/plans/.submit-model-$model.lock"
mkdir -p "$root/plans"
mkdir "$lock" || { printf 'A model submission is already planning.\n' >&2; exit 2; }
trap 'rmdir "$lock"' EXIT
active="$(squeue -h -u "$USER" -o '%j' | awk -v prefix="$prefix-" 'index($0,prefix)==1 {print}')"
if [[ -n "$active" ]]; then printf '%s has active jobs; skipped.\n' "$model"; exit 0; fi
size=100
cluster_config="$(scontrol show config 2>/dev/null || true)"
max_array="$(awk '$1=="MaxArraySize" {print $3}' <<< "$cluster_config")"
if [[ "$max_array" =~ ^[1-9][0-9]*$ ]]; then
    size="$max_array"
    if (( size > 500 )); then size=500; fi
fi
max_tasks="$(sed -nE 's/.*max_array_tasks=([0-9]+).*/\1/p' <<< "$cluster_config" | head -1)"
if [[ "$max_tasks" =~ ^[1-9][0-9]*$ ]] && (( max_tasks < size )); then size="$max_tasks"; fi
container_plan="$("${runner[@]}" plan --root /agent-diversity --output "$output" --model "$model" --part-size "$size")"
[[ "$container_plan" == /agent-diversity/plans/* ]] || exit 2
host_plan="$root/${container_plan#/agent-diversity/}"
detail_text="$("${runner[@]}" describe --root /agent-diversity --output "$output" --plan "$container_plan")"
details=()
while IFS= read -r line; do details+=("$line"); done <<< "$detail_text"
(( ${#details[@]} >= 4 )) || exit 2
[[ "${details[2]}" =~ ^[0-9]+$ && "${details[3]}" =~ ^[0-9]+$ ]] || exit 2
printf '%s: %s pending chunks, %s exhausted chunks.\n' "$model" "${details[2]}" "${details[3]}"
if (( details[2] == 0 )); then
    if (( details[3] > 0 )); then printf 'Exhausted chunks require investigation; coverage is incomplete.\n' >&2; exit 3; fi
    printf 'All full-scope chunks for this model are complete.\n'
    exit 0
fi
mkdir -p "$root/logs/models/$model"
common=(--account=uvads-graduate-orientation --qos=class --partition=gpu --gres=gpu:a6000:1
    --ntasks=1 --cpus-per-task=4 --mem=32G --chdir="$root"
    --output="$root/logs/models/$model/%A_%a.out" --error="$root/logs/models/$model/%A_%a.err")
receipt="${host_plan%/*}/jobs.tsv"
printf 'kind\tjob_id\tplan\n' > "$receipt"
gate_dependency=""
previous=""
if [[ "${details[0]}" != true ]]; then
    if [[ "$test_only" == true ]]; then
        sbatch --test-only "${common[@]}" --time=00:20:00 --array=0-0%1 --job-name="$prefix-smoke" "$controls/submit_expansion.sh" worker "$root" "${details[1]}"
    else
        smoke="$(sbatch --parsable "${common[@]}" --time=00:20:00 --array=0-0%1 --job-name="$prefix-smoke" "$controls/submit_expansion.sh" worker "$root" "${details[1]}")"
        [[ "${smoke%%;*}" =~ ^[0-9]+$ ]] || exit 2
        gate_dependency="afterok:${smoke%%;*}"
        printf 'smoke\t%s\t%s\n' "$smoke" "${details[1]}" >> "$receipt"
    fi
fi
for (( i=4; i<${#details[@]}; i++ )); do
    IFS=$'\t' read -r part count <<< "${details[i]}"
    args=("${common[@]}" --time=02:00:00 --job-name="$prefix-$((i-4))" --array="0-$((count-1))%1")
    if [[ "$test_only" == true ]]; then
        sbatch --test-only "${args[@]}" "$controls/submit_expansion.sh" worker "$root" "$part"
    else
        condition="$gate_dependency"
        if [[ -n "$previous" ]]; then condition="${condition:+$condition,}afterany:$previous"; fi
        dependency=(--export=ALL)
        if [[ -n "$condition" ]]; then dependency=(--dependency="$condition" --kill-on-invalid-dep=yes); fi
        job="$(sbatch --parsable "${args[@]}" "${dependency[@]}" "$controls/submit_expansion.sh" worker "$root" "$part")"
        [[ "${job%%;*}" =~ ^[0-9]+$ ]] || exit 2
        printf 'scored\t%s\t%s\n' "$job" "$part" >> "$receipt"
        # Avoid simultaneous arrays for one model; a failed smoke cancels the chain.
        previous="${job%%;*}"
        printf 'Submitted %s: %s (%s full-scope chunks)\n' "$model" "$job" "$count"
    fi
done
printf 'Receipt: %s\n' "$receipt"
printf 'Rerun this command after jobs stop if status still shows pending chunks.\n'

(( details[3] == 0 ))
