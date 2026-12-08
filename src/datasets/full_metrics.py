"""Disk-backed exact duplicate counts and streaming whole-manifest statistics."""

import json
import math
import sqlite3
from collections import Counter, defaultdict

from src.datasets.preview_io import PreviewLimit
from src.datasets.preview_metrics import initial_input
from src.datasets.profiling import fingerprint


def quantiles(histogram):
    n = sum(histogram.values())
    result = {"n": n, "p50": None, "p90": None, "p95": None, "max": None}
    if not n:
        return result
    values = sorted(histogram.items())

    def at(index):
        count = 0
        for value, frequency in values:
            count += frequency
            if index < count:
                return value

    for key, fraction in (("p50", 0.5), ("p90", 0.9), ("p95", 0.95)):
        index = (n - 1) * fraction
        low, high = math.floor(index), math.ceil(index)
        result[key] = at(low) + (at(high) - at(low)) * (index - low)
    result["max"] = values[-1][0]
    return result


class FullMetrics:
    def __init__(self, path, policy, tokenizer=None, *, adapter=None):
        self.db = sqlite3.connect(path)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS seen (kind TEXT, hash TEXT, PRIMARY KEY(kind, hash)) WITHOUT ROWID"
        )
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS checkpoint (id INTEGER PRIMARY KEY, payload TEXT)"
        )
        self.policy, self.tokenizer = policy, tokenizer
        self.adapter = adapter
        self.rows = self.objects = self.errors = self.duplicates = self.input_duplicates = 0
        self.recognized, self.chars, self.tokens = Counter(), Counter(), Counter()
        self.columns = defaultdict(lambda: {"present": 0, "nonmissing": 0, "types": Counter()})
        self.skipped = 0

    def duplicate(self, kind, value):
        return (
            self.db.execute(
                "INSERT OR IGNORE INTO seen VALUES (?, ?)", (kind, fingerprint(value))
            ).rowcount
            == 0
        )

    def add(self, value):
        self.rows += 1
        if not isinstance(value, dict):
            return
        safe = json.loads(json.dumps(value, default=str, ensure_ascii=False))
        if len(json.dumps(safe, ensure_ascii=False).encode()) > self.policy["max_record_bytes"]:
            raise PreviewLimit("record_size_limit")
        self.objects += 1
        for key, item in safe.items():
            if key not in self.columns and len(self.columns) >= self.policy["max_columns"]:
                raise PreviewLimit("column_limit")
            column = self.columns[key]
            column["present"] += 1
            column["nonmissing"] += item is not None and item != ""
            if item is not None:
                column["types"][type(item).__name__] += 1
        self.duplicates += self.duplicate("record", safe)
        value, shape = initial_input(safe, self.adapter)
        if value is not None:
            self.recognized[shape] += 1
            self.input_duplicates += self.duplicate("input", value)
            text = json.dumps(value, sort_keys=True, ensure_ascii=False)
            self.chars[len(text)] += 1
            if self.tokenizer is not None and len(text) <= 100_000:
                self.tokens[len(self.tokenizer.encode(text, add_special_tokens=False).ids)] += 1
            else:
                self.skipped += 1

    def state(self):
        return {
            "rows": self.rows,
            "objects": self.objects,
            "errors": self.errors,
            "duplicates": self.duplicates,
            "input_duplicates": self.input_duplicates,
            "recognized": self.recognized,
            "chars": self.chars,
            "tokens": self.tokens,
            "columns": dict(self.columns),
            "skipped": self.skipped,
        }

    def load_state(self, state):
        for key in ("rows", "objects", "errors", "duplicates", "input_duplicates", "skipped"):
            setattr(self, key, state.get(key, 0))
        self.recognized = Counter(state.get("recognized", {}))
        self.chars = Counter({int(k): v for k, v in state.get("chars", {}).items()})
        self.tokens = Counter({int(k): v for k, v in state.get("tokens", {}).items()})
        self.columns.clear()
        for name, column in state.get("columns", {}).items():
            self.columns[name] = {**column, "types": Counter(column["types"])}

    def resume(self, manifest_sha256):
        stored = self.db.execute("SELECT payload FROM checkpoint WHERE id = 1").fetchone()
        if stored:
            payload = json.loads(stored[0])
            if payload["manifest_sha256"] != manifest_sha256:
                raise ValueError("Checkpoint manifest differs from pinned source")
            self.load_state(payload["state"])
            return payload["files"]
        return []

    def checkpoint(self, manifest_sha256, files):
        # Hash inserts, aggregate state and completed-file evidence commit atomically.
        self.db.execute(
            "INSERT OR REPLACE INTO checkpoint VALUES (1, ?)",
            (
                json.dumps(
                    {"manifest_sha256": manifest_sha256, "files": files, "state": self.state()}
                ),
            ),
        )
        self.db.commit()

    def rollback(self, manifest_sha256):
        self.db.rollback()
        self.load_state({})
        self.resume(manifest_sha256)

    def result(self):
        return {
            "rows_scanned": self.rows,
            "object_rows": self.objects,
            "non_object_rows": self.rows - self.objects,
            "parse_errors": self.errors,
            "duplicate_record_rows": self.duplicates,
            "recognized_input_rows": sum(self.recognized.values()),
            "duplicate_initial_input_rows": self.input_duplicates if self.recognized else None,
            "recognized_input_shapes": dict(self.recognized),
            "columns": [
                {
                    "name": name,
                    "observed_rows": self.objects,
                    "missing_rows": self.objects - column["nonmissing"],
                    "types": dict(column["types"]),
                }
                for name, column in sorted(self.columns.items())
            ],
            "initial_input_characters": quantiles(self.chars),
            "initial_input_tokens": quantiles(self.tokens),
            "token_measurement_skipped_rows": self.skipped,
            "reference_semantics": "Not verified; full scanning does not verify answers or task suitability.",
            "statistics_method": "Exact normalized duplicate counts across all manifest files using disk-backed hashes; exact interpolated quantiles from integer-length frequency tables.",
        }

    def close(self):
        self.db.close()
