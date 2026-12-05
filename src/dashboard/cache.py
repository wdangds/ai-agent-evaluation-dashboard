"""Shared, single-flight website snapshots with a last-successful disk fallback."""

import gzip
import hashlib
import json
import logging
import os
import tempfile
import threading
import time
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

LOGGER = logging.getLogger(__name__)
SCHEMA = "dashboard-display-cache-v1"
SECTIONS = ("snapshot", "catalog")


class SnapshotCache:
    """One cache per web worker, shared by all browser sessions and refresh clicks.

    Render uses one worker/two threads. The lock prevents concurrent cache misses
    from multiplying reads. Failed reads retain real evidence, with a visible warning;
    no synthetic data is substituted. No background polling happens without visitors.
    """

    def __init__(
        self,
        loader,
        *,
        version_loader=None,
        ttl=3600,
        retry=300,
        path=None,
        seed=None,
        clock=time.time,
    ):
        self.loader = loader
        self.version_loader = version_loader
        self.ttl = max(60, ttl)
        self.retry = max(60, retry)
        self.path = Path(path) if path else None
        self.clock = clock
        self.lock = threading.Lock()
        self.next_check = 0
        self.record = {"schema": SCHEMA, "sections": {}}
        self.failed = False
        for candidate in (self.path, Path(seed) if seed else None):
            if candidate and candidate.is_file():
                try:
                    opener = gzip.open if candidate.suffix == ".gz" else open
                    with opener(candidate, "rt") as stream:
                        saved = json.load(stream)
                    if saved.get("schema") == SCHEMA and isinstance(saved.get("sections"), dict):
                        # Older seeds included smoke evidence, which the website no longer uses.
                        saved["sections"] = {
                            k: v for k, v in saved["sections"].items() if k in SECTIONS
                        }
                        self.record = saved
                        break
                except (OSError, ValueError):
                    LOGGER.warning("Could not read dashboard cache; private details omitted")
        self.revision = self._revision()

    def _revision(self):
        content = {k: v["value"] for k, v in self.record["sections"].items()}
        return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()

    def _persist(self):
        if self.path is None:
            return
        temporary = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w", dir=self.path.parent, delete=False
            ) as stream:
                temporary = Path(stream.name)
                json.dump(self.record, stream, separators=(",", ":"), allow_nan=False)
            os.replace(temporary, self.path)
        except (OSError, ValueError):
            LOGGER.warning("Dashboard cache persistence failed; private details omitted")
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)

    def get(self):
        with self.lock:
            now = self.clock()
            if now >= self.next_check:
                self.failed = False
                try:
                    version = self.version_loader() if self.version_loader else None
                    unchanged = version is not None and version == self.record.get("version")
                    values = {} if unchanged else self.loader()
                except Exception:
                    values, version, unchanged = {}, None, False
                for name in () if unchanged else SECTIONS:
                    value = values.get(name, {"state": "unavailable"})
                    degraded = name == "catalog" and (
                        value.get("dataset_previews", {}).get("state") == "unavailable"
                        or value.get("evaluation_evidence_state") == "unavailable"
                    )
                    if value.get("state") in {"ready", "empty"} and not degraded:
                        self.record["sections"][name] = {"fetched_at": now, "value": value}
                    else:
                        self.failed = True
                        if name not in self.record["sections"]:
                            self.record["sections"][name] = {"fetched_at": None, "value": value}
                if not self.failed:
                    self.record.update(version=version, checked_at=now)
                if not unchanged:
                    self.revision = self._revision()
                self.next_check = now + (self.retry if self.failed else self.ttl)
                self._persist()
                LOGGER.info("Dashboard snapshot refresh finished; complete=%s", not self.failed)
            values = {}
            timestamps = []
            for name, saved in self.record["sections"].items():
                values[name] = deepcopy(saved["value"])
                if saved["fetched_at"] is not None:
                    timestamps.append(saved["fetched_at"])
            oldest = min(timestamps) if timestamps else None
            stamp = (
                datetime.fromtimestamp(oldest, UTC).strftime("%d %b %Y · %H:%M UTC")
                if oldest
                else None
            )
            warning = (
                self.failed
                or oldest is None
                or now - self.record.get("checked_at", oldest) > self.ttl
            )
            return values, {
                "state": "stale" if warning else "ready",
                "fetched_at": oldest,
                "revision": self.revision,
                "message": (
                    f"Showing saved evidence from {stamp}. Live database refresh is unavailable; updates will retry automatically."
                    if warning and stamp
                    else "Live data is unavailable. Updates will retry automatically."
                    if warning
                    else f"Showing evidence retrieved {stamp}. New pipeline results appear within one hour."
                ),
            }
