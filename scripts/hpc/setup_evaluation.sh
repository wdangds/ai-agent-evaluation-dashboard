#!/bin/bash
# Run once on a UVA LOGIN shell after extracting the private evaluation archive.
# This reuses the working container venv and checks metadata/templates, without GPUs/weights.
set -Eeuo pipefail
evaluation_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
evaluation_preflight="/scratch/$USER/agent-dashboard-preflight"
module purge
module load apptainer/1.4.5
module load pytorch/2.11.0
evaluation_image="$CONTAINERDIR/pytorch-2.11.0.sif"
if [[ ! -f "$evaluation_preflight/venv/pyvenv.cfg" ]]; then
    printf 'The working preflight venv is missing. Restore it with the original setup_preflight.sh first.\n' >&2
    exit 2
fi
test -f "$evaluation_image"
export APPTAINERENV_HF_HUB_DISABLE_IMPLICIT_TOKEN=1
export APPTAINERENV_TOKENIZERS_PARALLELISM=false
cd "$evaluation_root"
apptainer exec --bind "$evaluation_root,$evaluation_preflight,$evaluation_image:$evaluation_image:ro" \
    "$evaluation_image" "$evaluation_preflight/venv/bin/python" \
    -m src.evaluation.scored_runner --mode validate --image "$evaluation_image"
