"""Atomic per-item journals, bounded infrastructure retries and exclusive writers."""

import fcntl
import json
import os
import tempfile
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from src.evaluation.execution_bundle import digest, read_json

OUTCOMES = {"completed", "truncated", "timeout"}
STATES = OUTCOMES | {"started", "infrastructure_failure"}


def now():
    return datetime.now(UTC).isoformat()


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(value, stream, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    os.replace(temporary, path)
    descriptor = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


@contextmanager
def exclusive(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".writer.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Another runner is writing this model checkpoint") from None
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def bind(path, payload):
    """Never mix requests or runtime identities within a resumable output directory."""
    value = {"binding": payload, "binding_sha256": digest(payload)}
    if Path(path).exists():
        if read_json(path) != value:
            raise ValueError(f"Checkpoint binding mismatch: {Path(path).name}")
    else:
        atomic_json(path, value)
    return value["binding_sha256"]


class Journal:
    def __init__(self, directory, request, ids, max_attempts=3):
        self.directory = Path(directory)
        self.ids = list(ids)
        self.max_attempts = max_attempts
        self.binding = bind(self.directory / "request.json", request)
        self.records = {}
        self.cases = self.directory / "cases"
        self.cases.mkdir(exist_ok=True)
        for path in self.cases.glob("*.json"):
            record = read_record(path, self.binding)
            if record["id"] not in self.ids or path.name != self.filename(record["id"]):
                raise ValueError("Unknown or duplicate checkpoint item")
            if len(record["attempts"]) > max_attempts:
                raise ValueError("Checkpoint exceeds infrastructure retry limit")
            self.records[record["id"]] = record

    @staticmethod
    def filename(item_id):
        return digest(item_id) + ".json"

    def save(self, record):
        record = {k: v for k, v in record.items() if k != "record_sha256"}
        record["record_sha256"] = digest(record)
        atomic_json(self.cases / self.filename(record["id"]), record)
        self.records[record["id"]] = record

    def recover(self):
        for record in list(self.records.values()):
            if record["attempts"][-1]["state"] == "started":
                record["attempts"][-1].update(
                    state="infrastructure_failure", ended_at=now(), error_type="interrupted_worker"
                )
                self.save(record)

    def pending(self):
        return [
            item_id
            for item_id in self.ids
            if item_id not in self.records
            or self.records[item_id]["attempts"][-1]["state"] not in OUTCOMES
        ]

    def start(self, item_id, runtime_sha256, job_id):
        if item_id not in self.pending():
            raise ValueError("Refusing to regenerate a captured model outcome")
        record = self.records.get(
            item_id, {"id": item_id, "request_sha256": self.binding, "attempts": []}
        )
        if len(record["attempts"]) >= self.max_attempts:
            raise ValueError("Infrastructure retry limit reached; manual investigation required")
        record["attempts"].append(
            {
                "state": "started",
                "started_at": now(),
                "runtime_sha256": runtime_sha256,
                "job_id": job_id,
            }
        )
        self.save(record)

    def finish(self, item_id, outcome):
        record = self.records[item_id]
        if record["attempts"][-1]["state"] != "started":
            raise ValueError("No active item attempt")
        if outcome["state"] not in STATES - {"started"}:
            raise ValueError("Invalid outcome state")
        if set(outcome) & {"started_at", "runtime_sha256", "job_id"}:
            raise ValueError("Outcome cannot replace attempt provenance")
        record["attempts"][-1].update(**outcome, ended_at=now())
        self.save(record)

    def summary(self):
        counts = {state: 0 for state in STATES}
        for record in self.records.values():
            counts[record["attempts"][-1]["state"]] += 1
        result = {
            "request_sha256": self.binding,
            "expected": len(self.ids),
            "captured_outcomes": sum(counts[state] for state in OUTCOMES),
            "unseen": len(self.ids) - len(self.records),
            "latest_states": counts,
            "status": "complete" if not self.pending() else "incomplete",
            "updated_at": now(),
        }
        atomic_json(self.directory / "summary.json", result)
        return result


def read_record(path, request_sha256):
    record = read_json(path)
    if (
        digest({k: v for k, v in record.items() if k != "record_sha256"}) != record["record_sha256"]
        or record["request_sha256"] != request_sha256
        or not record["attempts"]
    ):
        raise ValueError("Checkpoint checksum or request mismatch")
    for index, attempt in enumerate(record["attempts"]):
        if attempt["state"] not in STATES:
            raise ValueError("Invalid checkpoint state")
        if index < len(record["attempts"]) - 1 and attempt["state"] != "infrastructure_failure":
            raise ValueError("A captured model outcome was retried")
    return record
