"""Export real public display aggregates for database-outage recovery; no DB writes.

Run with the private hosted URI already configured. Output is deliberately a display
snapshot, never an input to ingestion/scoring or a substitute for original reports.
"""

import gzip
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.config import PROJECT_ROOT  # noqa: E402
from src.dashboard.cache import SnapshotCache  # noqa: E402
from src.dashboard.data import load_model_snapshot, load_snapshot  # noqa: E402
from src.dashboard.repository import read_catalog, read_version  # noqa: E402
from src.datasets.hosted_database import hosted_engine  # noqa: E402


def export(engine, destination):
    def load():
        catalog = read_catalog(engine)
        return {
            "snapshot": load_snapshot(engine),
            "models": load_model_snapshot(engine, evidence=catalog.get("coverage")),
            "catalog": catalog,
        }

    cache = SnapshotCache(load, version_loader=lambda: read_version(engine))
    values, status = cache.get()
    if status["state"] != "ready" or any(v.get("state") != "ready" for v in values.values()):
        raise ValueError("All real display sections must be available before exporting")
    if read_version(engine) != cache.record["version"]:
        raise ValueError(
            "A pipeline published during export; retry to capture a consistent version"
        )
    raw = json.dumps(cache.record, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    # These paths must never appear in public display models or the release seed.
    if any(
        marker in raw
        for marker in ("/Users/", "/scratch/", "/sfs/", "postgresql://", "postgresql+psycopg://")
    ):
        raise ValueError("Public snapshot contains a private path or database URI")
    packed = gzip.compress(raw.encode(), mtime=0)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(packed)
    return {
        "snapshot_bytes": len(raw.encode()),
        "compressed_bytes": len(packed),
        "sha256": hashlib.sha256(packed).hexdigest(),
        "catalog_versions": len(values["catalog"]["records"]),
        "content_profile_counts": values["catalog"]["dataset_previews"].get("counts"),
        "scored_measurements": len(values["catalog"].get("coverage", [])),
    }


if __name__ == "__main__":
    engine = None
    try:
        engine = hosted_engine(read_only=True)
        print(
            json.dumps(
                export(engine, PROJECT_ROOT / "data/sample/dashboard_snapshot.json.gz"), indent=2
            )
        )
    except Exception as error:
        raise SystemExit(
            f"Display snapshot export failed ({type(error).__name__}); private details omitted."
        ) from None
    finally:
        if engine is not None:
            engine.dispose()
