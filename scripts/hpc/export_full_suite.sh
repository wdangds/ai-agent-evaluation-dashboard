#!/bin/bash
# Export only after all full-suite waves stop; partial coverage is allowed and reported.
set -Eeuo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/full_suite_env.sh"
suite_id="$(cat "$suite_root/SUITE_ID")"
[[ "$suite_id" =~ ^[0-9a-f]{64}$ ]] || exit 2
for suite_dataset in bfcl glaive toolace apigen when2call; do
    suite_active="$(squeue -h -u "$USER" -n "af-$suite_dataset-${suite_id:0:6}" -o '%A')"
    if [[ -n "$suite_active" ]]; then
        printf '%s has active tasks; wait before exporting.\n' "$suite_dataset" >&2; exit 2
    fi
done
suite_return="$HOME/full-dataset-results-${suite_id:0:12}"
mkdir -p "$suite_return"
apptainer exec --bind "$suite_root,$suite_preflight,$suite_output,$suite_return" \
    "$suite_image" "$suite_preflight/venv/bin/python" -m src.evaluation.full_suite_control \
    export --destination "$suite_return"
printf 'Download this folder, including every checksum:\n%s\n' "$suite_return"
