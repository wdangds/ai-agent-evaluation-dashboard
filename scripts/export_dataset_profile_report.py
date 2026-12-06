"""Compatibility entry point for the shared database-wide dataset report generator."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.datasets.reporting import main  # noqa: E402

if __name__ == "__main__":
    main()
