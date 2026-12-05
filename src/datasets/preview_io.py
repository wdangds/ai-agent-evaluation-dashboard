"""Bounded revision-pinned HTTP reads and passive parsers; no dataset code execution."""

import codecs
import csv
import gzip
import io
import json
import re
import threading
import time
from pathlib import PurePosixPath

import requests


class PreviewLimit(Exception):
    pass


class Budget:
    def __init__(self, limit):
        self.limit, self.used = limit, 0
        self.lock = threading.Lock()

    def claim(self, size):
        with self.lock:
            if size < 0 or self.used + size > self.limit:
                raise PreviewLimit("run_byte_budget")
            self.used += size


class RangeFile(io.RawIOBase):
    """Seekable Parquet input. Bytes are capped before requesting and never silently over-read."""

    def __init__(self, url, size, budget, limit, *, get=None, deadline=None):
        self.url, self.size, self.budget, self.limit = url, size, budget, limit
        self.position, self.used = 0, 0
        self.get = get or requests.get
        self.deadline = deadline or time.monotonic() + 120
        self.observations = []
        self.metadata = {}

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, whence=0):
        target = offset + (0 if whence == 0 else self.position if whence == 1 else self.size)
        if whence not in (0, 1, 2) or target < 0:
            raise ValueError("Invalid seek")
        self.position = target
        return target

    def read(self, size=-1):
        if self.closed:
            raise ValueError("Closed preview file")
        size = min(self.size - self.position, size if size >= 0 else self.size)
        if size <= 0:
            return b""
        if time.monotonic() > self.deadline or self.used + size > self.limit:
            raise PreviewLimit("dataset_read_budget")
        self.budget.claim(size)
        self.used += size
        start = self.position
        with self.get(
            self.url,
            headers={"Range": f"bytes={start}-{start + size - 1}", "Accept-Encoding": "identity"},
            stream=True,
            timeout=(10, 30),
        ) as response:
            response.raise_for_status()
            if response.status_code == 206:
                match = re.fullmatch(
                    r"bytes (\d+)-(\d+)/(\d+)", response.headers.get("Content-Range", "")
                )
                if not match or tuple(map(int, match.groups())) != (
                    start,
                    start + size - 1,
                    self.size,
                ):
                    raise ValueError("Range response differs from requested immutable file")
            elif response.status_code != 200 or start != 0 or self.size > size:
                raise PreviewLimit("server_ignored_range")
            content = bytearray()
            for chunk in response.iter_content(min(65536, size + 1)):
                content.extend(chunk)
                if len(content) > size:
                    raise PreviewLimit("response_byte_limit")
            if len(content) != size:
                raise ValueError("Incomplete range response")
        from hashlib import sha256

        self.observations.append(
            {"offset": start, "bytes": size, "sha256": sha256(content).hexdigest()}
        )
        self.position += size
        return bytes(content)

    def readinto(self, buffer):
        data = self.read(len(buffer))
        buffer[: len(data)] = data
        return len(data)


def _json_line(line):
    try:
        return isinstance(json.loads(line), dict)
    except ValueError:
        return False


def text_rows(content, extension, row_limit, *, prefix_complete):
    """Return parsed prefix rows and parse errors without claiming full-file validity."""
    text = codecs.getincrementaldecoder("utf-8-sig")().decode(content, final=prefix_complete)
    if not prefix_complete and extension in {".jsonl", ".ndjson", ".csv", ".tsv"}:
        text = text.rsplit("\n", 1)[0] if "\n" in text else ""
    rows, errors = [], 0
    if extension in {".csv", ".tsv"}:
        reader = csv.DictReader(io.StringIO(text), delimiter="\t" if extension == ".tsv" else ",")
        for row in reader:
            rows.append(row)
            if len(rows) >= row_limit:
                break
    elif extension in {".jsonl", ".ndjson"}:
        for line in text.splitlines():
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except ValueError:
                errors += 1
            if len(rows) + errors >= row_limit:
                break
    elif extension == ".json":
        stripped = text.lstrip()
        decoder = json.JSONDecoder()
        if stripped.startswith("["):
            cursor = 1
            while len(rows) < row_limit:
                while cursor < len(stripped) and stripped[cursor].isspace():
                    cursor += 1
                if cursor >= len(stripped) or stripped[cursor] == "]":
                    break
                try:
                    value, cursor = decoder.raw_decode(stripped, cursor)
                except ValueError:
                    if prefix_complete:
                        errors += 1
                    break
                rows.append(value)
                while cursor < len(stripped) and stripped[cursor].isspace():
                    cursor += 1
                if cursor < len(stripped) and stripped[cursor] == ",":
                    cursor += 1
                elif cursor < len(stripped) and stripped[cursor] != "]":
                    errors += 1
                    break
        elif stripped.startswith("{") and "\n" in stripped and _json_line(stripped.splitlines()[0]):
            return text_rows(content, ".jsonl", row_limit, prefix_complete=prefix_complete)
        elif prefix_complete:
            value = json.loads(text)
            candidates = next(
                (
                    value[k]
                    for k in ("data", "rows", "examples", "train", "test")
                    if isinstance(value, dict) and isinstance(value.get(k), list)
                ),
                None,
            )
            rows = (candidates if candidates is not None else [value])[:row_limit]
        else:
            raise PreviewLimit("json_object_requires_complete_file")
    return rows, errors


def file_extension(path):
    name = str(path).lower()
    for extension in (".jsonl.gz", ".ndjson.gz", ".csv.gz", ".tsv.gz", ".json.gz"):
        if name.endswith(extension):
            return extension
    return PurePosixPath(name).suffix


def read_file(remote, path, row_limit, uncompressed_limit):
    extension = file_extension(path)
    if extension.endswith(".gz"):
        with gzip.GzipFile(fileobj=io.BufferedReader(remote, buffer_size=65536)) as compressed:
            content = compressed.read(1024 * 1024)
        complete = len(content) < 1024 * 1024
        rows, errors = text_rows(content, extension[:-3], row_limit, prefix_complete=complete)
        return (
            rows,
            errors,
            {
                "compression": "gzip",
                "decompressed_prefix_bytes": len(content),
                "entire_stream_decoded": complete,
            },
        )
    if extension == ".parquet":
        import pyarrow.parquet as pq

        source = pq.ParquetFile(
            remote,
            pre_buffer=False,
            thrift_string_size_limit=2_000_000,
            thrift_container_size_limit=100_000,
        )
        remote.metadata = {
            "file_rows_from_footer": source.metadata.num_rows,
            "columns": source.schema_arrow.names[:100],
        }
        if source.metadata.num_rows == 0:
            return [], 0, {"file_rows_from_footer": 0, "columns": source.schema_arrow.names[:100]}
        if source.metadata.row_group(0).total_byte_size > uncompressed_limit:
            raise PreviewLimit("parquet_row_group_memory_limit")
        rows = []
        for batch in source.iter_batches(
            batch_size=min(row_limit, 200), row_groups=[0], use_threads=False
        ):
            rows.extend(batch.to_pylist()[: row_limit - len(rows)])
            if len(rows) >= row_limit:
                break
        return (
            rows,
            0,
            {
                "file_rows_from_footer": source.metadata.num_rows,
                "columns": source.schema_arrow.names[:100],
            },
        )
    length = min(remote.size, remote.limit - remote.used, 1024 * 1024)
    content = remote.read(length)
    rows, errors = text_rows(content, extension, row_limit, prefix_complete=length == remote.size)
    return rows, errors, {"prefix_bytes": length, "entire_file_downloaded": length == remote.size}
