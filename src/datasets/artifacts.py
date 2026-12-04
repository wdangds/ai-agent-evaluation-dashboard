"""Bounded anonymous downloads, retries and hash-verified offline replay."""

import hashlib
import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


def digest_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class ArtifactCache:
    def __init__(self, directory, offline=False):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.offline = offline
        self.session = requests.Session()
        retry = Retry(total=3, backoff_factor=0.5, status_forcelist=[429, 500, 502, 503, 504])
        self.session.mount("https://", HTTPAdapter(max_retries=retry))

    def get(self, url, *, expected=None, refresh=False, max_bytes=384 * 1024 * 1024):
        if not url.startswith("https://"):
            raise ValueError("Remote artifacts require HTTPS")
        key = hashlib.sha256(url.encode()).hexdigest()
        path = self.directory / f"{key}.bin"
        meta_path = self.directory / f"{key}.json"
        if path.exists() and meta_path.exists():
            metadata = json.loads(meta_path.read_text())
            actual = digest_file(path)
            if actual != metadata["sha256"] or (expected and actual != expected):
                raise ValueError(f"Cached artifact hash mismatch: {url}")
            if self.offline or not refresh:
                return path, metadata
        if self.offline:
            raise FileNotFoundError(f"Not cached for offline replay: {url}")
        temporary = None
        try:
            with self.session.get(url, stream=True, timeout=(15, 90)) as response:
                response.raise_for_status()
                if int(response.headers.get("Content-Length", 0)) > max_bytes:
                    raise ValueError(f"Artifact exceeds download limit: {url}")
                size = 0
                with tempfile.NamedTemporaryFile(dir=self.directory, delete=False) as stream:
                    temporary = Path(stream.name)
                    for chunk in response.iter_content(1024 * 1024):
                        size += len(chunk)
                        if size > max_bytes:
                            raise ValueError(f"Artifact exceeds download limit: {url}")
                        stream.write(chunk)
                actual = digest_file(temporary)
                if expected and actual != expected:
                    raise ValueError(f"Downloaded evidence hash mismatch: {url}")
                metadata = {
                    "url": url,
                    "sha256": actual,
                    "bytes": size,
                    "fetched_at": datetime.now(UTC).isoformat(),
                    "etag": response.headers.get("ETag"),
                    "status_code": response.status_code,
                }
                # Retain old metadata responses by content hash before refreshing the URL cache.
                if path.exists() and refresh:
                    prior = json.loads(meta_path.read_text())
                    history = self.directory / f"{prior['sha256']}.history.bin"
                    if not history.exists():
                        history.write_bytes(path.read_bytes())
                os.replace(temporary, path)
                meta_path.write_text(json.dumps(metadata, indent=2) + "\n")
                return path, metadata
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
