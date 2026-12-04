#!/bin/bash
# Validate the new bundle using the existing environment; do not change queued jobs' packages.
set -Eeuo pipefail
explore_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
explore_preflight="/scratch/$USER/agent-dashboard-preflight"
module purge
module load apptainer/1.4.5
module load pytorch/2.11.0
explore_image="$CONTAINERDIR/pytorch-2.11.0.sif"
test -f "$explore_preflight/venv/pyvenv.cfg"
test -f "$explore_image"
export APPTAINERENV_HF_HUB_DISABLE_IMPLICIT_TOKEN=1
export APPTAINERENV_TOKENIZERS_PARALLELISM=false
cd "$explore_root"
apptainer exec --bind "$explore_root,$explore_preflight,$explore_image:$explore_image:ro" \
    "$explore_image" "$explore_preflight/venv/bin/python" \
    -m src.evaluation.exploration --mode validate --image "$explore_image"
