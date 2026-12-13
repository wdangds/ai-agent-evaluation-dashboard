#!/bin/bash
# Standard-library exporter: no GPU, worker locks, submission or database access.
set -Eeuo pipefail
controls="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
module purge
module load apptainer/1.4.5
module load pytorch/2.11.0
apptainer exec --bind "$HOME,/scratch/$USER,$controls" \
    "$CONTAINERDIR/pytorch-2.11.0.sif" python "$controls/export_progress.py" export \
    --home "$HOME" --scratch "/scratch/$USER" --targets "$controls/targets.json" "$@"
