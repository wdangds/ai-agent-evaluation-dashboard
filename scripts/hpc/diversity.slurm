#!/bin/bash
# Resources and immutable relative plan are supplied by diversity.sh.
set -Eeuo pipefail
diversity_root="${1:?project root required}"
diversity_plan="${2:?relative plan required}"
exec bash "$diversity_root/scripts/hpc/diversity.sh" worker "$diversity_root" "$diversity_plan"
