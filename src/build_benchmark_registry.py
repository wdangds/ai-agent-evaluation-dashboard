"""Compatibility entry point; prefer ``python -m src.datasets.registry``."""

import sys
from pathlib import Path

# Support the original ``python src/build_benchmark_registry.py`` command.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import src.datasets.registry as implementation
from src.datasets.registry import *  # noqa: F403

if __name__ == "__main__":
    implementation.cli()
