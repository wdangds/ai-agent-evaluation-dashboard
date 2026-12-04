"""Compatibility entry point; prefer ``python -m src.datasets.transform``."""

import sys
from pathlib import Path

# Support the original ``python src/process_benchmarks.py`` command.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import src.datasets.transform as implementation
from src.datasets.transform import *  # noqa: F403

if __name__ == "__main__":
    implementation.process_benchmarks()
