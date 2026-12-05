#!/bin/bash
# Verify transfer and runtime, without downloading weights or allocating a GPU.
set -Eeuo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/full_suite_env.sh"
"${suite_exec[@]}" -m src.evaluation.full_suite_runner --mode validate --image "$suite_image"
