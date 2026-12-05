"""Complete immutable-file downloads and passive streaming parsers, without row sampling."""

import csv
import gzip
import hashlib
import io
import json
import re
import threading
import time

import ijson
import requests

from src.datasets.preview_io import PreviewLimit, file_extension


class DownloadGate:
    """One shared resolver clock, including server-requested cooldowns."""

    def __init__(self, per_minute=180, clock=time.monotonic, sleep=time.sleep):
        self.interval, self.clock, self.sleep = 60 / per_minute, clock, sleep
        self.next = 0
        self.lock = threading.Lock()

    def defer(self, seconds):
        with self.lock:
            self.next = max(self.next, self.clock() + seconds)

    def wait(self, deadline):
        while True:
            with self.lock:
                now = self.clock()
                if now >= deadline:
                    raise PreviewLimit("dataset_time_limit")
                delay = self.next - now
                if delay <= 0:
                    self.next = now + self.interval
                    return
            self.sleep(min(delay, 1, deadline - now))


def download(url, size, path, budget, deadline, *, get=requests.get, gate=None):
    gate = gate or DownloadGate()
    budget.claim(size)
    for attempt in range(5):
        gate.wait(deadline)
        response = get(url, headers={"Accept-Encoding": "identity"}, stream=True, timeout=(10, 60))
        if response.status_code not in {429, 502, 503, 504} or attempt == 4:
            break
        cooldown = re.search(r"(?:^|;)t=(\d+)", response.headers.get("RateLimit", ""))
        seconds = int(cooldown[1]) + 1 if cooldown else min(60, 5 * 2**attempt)
        response.close()
        gate.defer(seconds)
    checksum, received = hashlib.sha256(), 0
    with response:
        response.raise_for_status()
        with path.open("wb") as output:
            for chunk in response.iter_content(1024 * 1024):
                received += len(chunk)
                if received > size:
                    raise PreviewLimit("response_byte_limit")
                if time.monotonic() > deadline:
                    raise PreviewLimit("dataset_time_limit")
                checksum.update(chunk)
                output.write(chunk)
    if received != size:
        raise ValueError("Incomplete immutable file download")
    return {"downloaded_bytes": received, "sha256": checksum.hexdigest()}


class LimitedReader(io.RawIOBase):
    def __init__(self, source, limit, deadline):
        self.source, self.limit, self.deadline, self.used = source, limit, deadline, 0

    def readable(self):
        return True

    def readinto(self, buffer):
        if time.monotonic() > self.deadline:
            raise PreviewLimit("dataset_time_limit")
        chunk = self.source.read(min(len(buffer), max(1, self.limit - self.used + 1)))
        self.used += len(chunk)
        if self.used > self.limit:
            raise PreviewLimit("decompressed_size_limit")
        buffer[: len(chunk)] = chunk
        return len(chunk)


def json_values(stream, policy):
    """Consume the entire JSON grammar; stream root arrays or all standard split arrays."""
    builder = None
    target = None
    item_bytes = 0
    found = False
    root = None
    root_bytes = 0
    split_names = {"data", "rows", "examples", "train", "test", "validation", "dev"}
    for prefix, event, value in ijson.parse(stream, use_float=True):
        if isinstance(value, str) and len(value.encode()) > policy["max_record_bytes"]:
            raise PreviewLimit("record_size_limit")
        if prefix == "" and event == "start_map":
            root = ijson.ObjectBuilder()
        if (prefix == "" or prefix in split_names) and event == "start_array":
            found, root = True, None
        if root is not None:
            root_bytes += len(str(value).encode()) if value is not None else 4
            if root_bytes > policy["max_record_bytes"]:
                raise PreviewLimit("record_size_limit")
            root.event(event, value)
        if builder is not None:
            item_bytes += len(str(value).encode()) if value is not None else 4
            if item_bytes > policy["max_record_bytes"]:
                raise PreviewLimit("record_size_limit")
            builder.event(event, value)
            if prefix == target and event in {"end_map", "end_array"}:
                yield builder.value
                builder = target = None
            continue
        if prefix == "item" or (prefix.endswith(".item") and prefix[:-5] in split_names):
            found = True
            if event in {"start_map", "start_array"}:
                builder, target = ijson.ObjectBuilder(), prefix
                item_bytes = 0
                builder.event(event, value)
            elif event not in {"end_map", "end_array", "map_key"}:
                yield value
    if not found:
        if root is None:
            raise PreviewLimit("unsupported_json_container")
        yield root.value


def scan_file(path, source_path, metrics, policy, deadline):
    extension = file_extension(source_path)
    before, errors = metrics.rows, metrics.errors
    extra = {}
    if extension == ".parquet":
        import pyarrow.parquet as pq

        source = pq.ParquetFile(
            path, thrift_string_size_limit=2_000_000, thrift_container_size_limit=100_000
        )
        extra = {
            "file_rows_from_footer": source.metadata.num_rows,
            "row_groups": source.metadata.num_row_groups,
            "columns": source.schema_arrow.names[: policy["max_columns"]],
        }
        if any(
            source.metadata.row_group(i).total_byte_size
            > policy["max_uncompressed_row_group_bytes"]
            for i in range(source.metadata.num_row_groups)
        ):
            raise PreviewLimit("parquet_row_group_memory_limit")
        for batch in source.iter_batches(batch_size=policy["batch_rows"], use_threads=False):
            if time.monotonic() > deadline:
                raise PreviewLimit("dataset_time_limit")
            for value in batch.to_pylist():
                metrics.add(value)
        if metrics.rows - before != source.metadata.num_rows:
            raise ValueError("Parquet row coverage differs from footer")
    else:
        with path.open("rb") as raw:
            compressed = gzip.GzipFile(fileobj=raw) if extension.endswith(".gz") else raw
            base = extension[:-3] if extension.endswith(".gz") else extension
            limited = LimitedReader(compressed, policy["max_decompressed_bytes_per_file"], deadline)
            with io.BufferedReader(limited) as stream:
                if base == ".json":
                    first_line = stream.peek(65536).split(b"\n", 1)[0]
                    try:
                        first_value = json.loads(first_line)
                        line_object = isinstance(first_value, dict) and not any(
                            isinstance(first_value.get(key), list)
                            for key in (
                                "data",
                                "rows",
                                "examples",
                                "train",
                                "test",
                                "validation",
                                "dev",
                            )
                        )
                    except ValueError:
                        line_object = False
                    # Some Hub .json files are actually JSONL. A single object is one record.
                    if line_object:
                        base = ".jsonl"
                if base in {".jsonl", ".ndjson"}:
                    while line := stream.readline(policy["max_record_bytes"] + 1):
                        if len(line) > policy["max_record_bytes"]:
                            raise PreviewLimit("record_size_limit")
                        if not line.strip():
                            continue
                        try:
                            value = json.loads(line)
                        except ValueError:
                            metrics.errors += 1
                        else:
                            metrics.add(value)
                elif base in {".csv", ".tsv"}:
                    csv.field_size_limit(policy["max_record_bytes"])
                    text = io.TextIOWrapper(stream, encoding="utf-8-sig", newline="")
                    for value in csv.DictReader(
                        text, delimiter="\t" if base == ".tsv" else ",", strict=True
                    ):
                        metrics.add(value)
                elif base == ".json":
                    for value in json_values(stream, policy):
                        metrics.add(value)
                else:
                    raise ValueError("Unsupported passive format")
            extra["decompressed_bytes"] = limited.used
    return {
        **extra,
        "rows_scanned": metrics.rows - before,
        "parse_errors": metrics.errors - errors,
        "entire_file_scanned": True,
    }
