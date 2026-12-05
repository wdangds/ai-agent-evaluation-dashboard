#!/bin/bash
# Validate the established container once. No weights or GPU allocation.
set -Eeuo pipefail
suite_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
suite_preflight="/scratch/$USER/agent-dashboard-preflight"
module purge
module load apptainer/1.4.5
module load pytorch/2.11.0
suite_image="$CONTAINERDIR/pytorch-2.11.0.sif"
test -f "$suite_preflight/venv/pyvenv.cfg"
export APPTAINERENV_HF_HUB_DISABLE_IMPLICIT_TOKEN=1
export APPTAINERENV_TOKENIZERS_PARALLELISM=false
cd "$suite_root"
apptainer exec --bind "$suite_root,$suite_preflight,$suite_image:$suite_image:ro" \
    "$suite_image" "$suite_preflight/venv/bin/python" \
    -m src.evaluation.suite_runner --mode validate --image "$suite_image"
