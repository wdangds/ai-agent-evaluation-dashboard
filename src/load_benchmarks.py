"""Compatibility entry point; prefer ``python -m src.datasets.load``."""

import sys
from pathlib import Path

# Support the original ``python src/load_benchmarks.py`` command.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import src.datasets.load as implementation
from src.datasets.load import *  # noqa: F403

if __name__ == "__main__":
    implementation.load_database()
