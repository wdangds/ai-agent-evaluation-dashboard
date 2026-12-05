#!/bin/bash
# Submit the ten frozen checkpoints on apigen as one resumable array.
set -euo pipefail
exec bash "$(dirname "${BASH_SOURCE[0]}")/submit_suite.sh" apigen "$@"
