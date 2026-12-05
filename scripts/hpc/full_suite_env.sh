#!/bin/bash
# Source from a full-suite script; uses the existing validated container and scratch venv.
suite_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
suite_preflight="/scratch/$USER/agent-dashboard-preflight"
suite_output="/scratch/$USER/agent-dashboard-full-suite"
module purge
module load apptainer/1.4.5
module load pytorch/2.11.0
suite_image="$CONTAINERDIR/pytorch-2.11.0.sif"
test -f "$suite_preflight/venv/pyvenv.cfg"
mkdir -p "$suite_output" "$suite_preflight/hub" "$suite_preflight/hf-home"
export APPTAINERENV_HF_HOME="$suite_preflight/hf-home"
export APPTAINERENV_HF_HUB_DISABLE_IMPLICIT_TOKEN=1
export APPTAINERENV_TOKENIZERS_PARALLELISM=false
export APPTAINERENV_PYTHONUNBUFFERED=1
suite_exec=(apptainer exec --bind "$suite_root,$suite_preflight,$suite_output,$suite_image:$suite_image:ro"
    "$suite_image" "$suite_preflight/venv/bin/python")
cd "$suite_root"
