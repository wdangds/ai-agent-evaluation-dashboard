#!/bin/bash
# Run after the exploration array stops; download reports without model weights.
set -euo pipefail
explore_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
explore_id="$(cat "$explore_root/EXPLORATION_ID")"
if [[ ! "$explore_id" =~ ^[0-9a-f]{64}$ ]]; then exit 2; fi
explore_reports="/scratch/$USER/agent-dashboard-model-exploration"
test -d "$explore_reports/$explore_id"
explore_archive="$HOME/model-exploration-results-$explore_id.tar.gz"
tar -czf "$explore_archive" -C "$explore_reports" "$explore_id"
sha256sum "$explore_archive" > "$explore_archive.sha256"
printf 'Download through Open OnDemand:\n%s\n%s.sha256\n' "$explore_archive" "$explore_archive"
