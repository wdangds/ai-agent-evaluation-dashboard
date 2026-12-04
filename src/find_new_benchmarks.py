"""Compatibility entry point; prefer ``python -m src.datasets.discovery``."""

import sys
from pathlib import Path

# Support the original ``python src/find_new_benchmarks.py`` command.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import src.datasets.discovery as implementation
from src.datasets.discovery import *  # noqa: F403

if __name__ == "__main__":
    implementation.save_results(implementation.discover_benchmarks())
