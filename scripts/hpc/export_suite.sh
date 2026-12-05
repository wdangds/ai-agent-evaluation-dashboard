#!/bin/bash
# Export stopped datasets together; never copy weights, tokenizers or gold.
set -euo pipefail
suite_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
suite_id="$(cat "$suite_root/SUITE_ID")"
[[ "$suite_id" =~ ^[0-9a-f]{64}$ ]] || exit 2
suite_datasets=()
while IFS= read -r suite_dataset; do
    suite_datasets+=("$suite_dataset")
done < "$suite_root/DATASET_KEYS"
(( ${#suite_datasets[@]} > 0 )) || exit 2
suite_return="$HOME/evaluation-results-${suite_id:0:12}"
for suite_dataset in "${suite_datasets[@]}"; do
    suite_name="ae-$suite_dataset-${suite_id:0:6}"
    suite_active="$(squeue -h -u "$USER" -n "$suite_name" -o '%A')"
    if [[ -n "$suite_active" ]]; then
        printf '%s still has queued/running tasks; export after it stops.\n' "$suite_dataset" >&2; exit 2
    fi
    test -d "/scratch/$USER/agent-dashboard-suite/$suite_id/$suite_dataset"
done
mkdir -p "$suite_return"
cd "$suite_return"
for suite_dataset in "${suite_datasets[@]}"; do
    suite_archive="suite-$suite_dataset-$suite_id.tar.gz"
    tar -czf "$suite_archive" -C "/scratch/$USER/agent-dashboard-suite/$suite_id" "$suite_dataset"
    sha256sum "$suite_archive" > "$suite_archive.sha256"
done
printf 'Download archives and checksums from this Open OnDemand folder:\n%s\n' "$suite_return"
