#!/bin/bash
# Run only after both jobs have stopped; transfer private results back for CPU scoring.
set -euo pipefail
evaluation_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
evaluation_id="$(cat "$evaluation_root/EXECUTION_ID")"
if [[ ! "$evaluation_id" =~ ^[0-9a-f]{64}$ ]]; then exit 2; fi
evaluation_results="/scratch/$USER/agent-dashboard-evaluation"
test -d "$evaluation_results/$evaluation_id"
evaluation_archive="$HOME/agent-evaluation-results-$evaluation_id.tar.gz"
tar -czf "$evaluation_archive" -C "$evaluation_results" "$evaluation_id"
sha256sum "$evaluation_archive" > "$evaluation_archive.sha256"
printf 'Download these two private files through Open OnDemand:\n%s\n%s.sha256\n' \
    "$evaluation_archive" "$evaluation_archive"
