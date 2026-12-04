#!/bin/bash
# Collect both completed development reports. No GPU job is submitted.
set -euo pipefail
model_reports="/scratch/$USER/agent-dashboard-preflight/reports"
model_archive="$HOME/agent-preflight-results.tar.gz"
model_files=()
for model_key in smollm2 granite33; do
    model_found=0
    for model_file in "$model_reports/"*-gpu-"$model_key".json; do
        [[ -f "$model_file" ]] || continue
        model_files+=("${model_file##*/}")
        model_found=1
    done
    if (( model_found == 0 )); then
        printf 'No original GPU report found for %s; archive not created.\n' "$model_key" >&2
        exit 1
    fi
done
COPYFILE_DISABLE=1 tar -czf "$model_archive" -C "$model_reports" "${model_files[@]}"
printf 'Collected %s reports: %s\n' "${#model_files[@]}" "$model_archive"
