"""Compatibility entry point; prefer ``python -m src.datasets.enrich``."""

import sys
from pathlib import Path

# Support the original ``python src/enrich_benchmarks.py`` command.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import src.datasets.enrich as implementation
from src.datasets.enrich import *  # noqa: F403

if __name__ == "__main__":
    implementation.cli()
