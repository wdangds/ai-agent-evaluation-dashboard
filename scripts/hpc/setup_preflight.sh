#!/bin/bash
# Run in the UVA login shell after loading apptainer/1.4.5 and pytorch/2.11.0.
# Installs tokenizer/inference libraries only; no model weights or GPU allocation.
set -euo pipefail

preflight_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
preflight_scratch="/scratch/$USER/agent-dashboard-preflight"
preflight_image="${CONTAINERDIR:?Load pytorch/2.11.0 first}/pytorch-2.11.0.sif"
preflight_python="$preflight_scratch/venv/bin/python"

command -v apptainer >/dev/null
test -f "$preflight_image"
mkdir -p "$preflight_scratch/hf-home" "$preflight_scratch/hub" "$preflight_scratch/pip-cache"
export APPTAINERENV_HF_HOME="$preflight_scratch/hf-home"
export APPTAINERENV_HF_HUB_DISABLE_IMPLICIT_TOKEN=1
export APPTAINERENV_TOKENIZERS_PARALLELISM=false
cd "$preflight_root"

# Python may be a symlink whose target exists only inside the container.
if [ ! -f "$preflight_scratch/venv/pyvenv.cfg" ]; then
    apptainer exec --bind "$preflight_root,$preflight_scratch" "$preflight_image" \
        python -m venv --system-site-packages "$preflight_scratch/venv"
fi
apptainer exec --bind "$preflight_root,$preflight_scratch" "$preflight_image" \
    "$preflight_python" -m pip install --cache-dir "$preflight_scratch/pip-cache" \
    -r requirements-preflight.txt

# Check imports inside the same environment the GPU job will use.
apptainer exec --bind "$preflight_root,$preflight_scratch" "$preflight_image" \
    "$preflight_python" -c \
    'import sys, torch, transformers; print("Python:", sys.version); print("PyTorch:", torch.__version__); print("CUDA build:", torch.version.cuda); print("Transformers:", transformers.__version__)'

apptainer exec --bind "$preflight_root,$preflight_scratch" "$preflight_image" \
    "$preflight_python" -m src.evaluation.preflight --mode templates \
    --cache-dir "$preflight_scratch/hub" --output-dir "$preflight_scratch/reports"

printf '\nEnvironment and template checks passed. No GPU job was submitted.\n'
