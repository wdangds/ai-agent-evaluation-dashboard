"""Compatibility entry point; prefer ``python -m src.models.download``."""

import sys
from pathlib import Path

# Support the original ``python src/pull_weights.py`` command.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import src.models.download as implementation
from src.models.download import *  # noqa: F403

if __name__ == "__main__":
    sys.exit(implementation.main())
