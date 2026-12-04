"""Compatibility entry point; prefer ``python -m src.models.discovery``."""

import sys
from pathlib import Path

# Support the original ``python src/find_new_HF_models.py`` command.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import src.models.discovery as implementation
from src.models.discovery import *  # noqa: F403

if __name__ == "__main__":
    implementation.main()
