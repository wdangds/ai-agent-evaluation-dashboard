"""Resumable CPU audit over immutable profile manifests; aggregate outputs only."""

import argparse
import csv
import gzip
import heapq
import importlib.metadata
import inspect
import io
import json
import sqlite3
import tempfile
import time
from collections import Counter, defaultdict, deque
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import unquote, urlparse

import ijson
from requests import HTTPError

from src.config import PROJECT_ROOT
from src.datasets.full_io import DownloadGate, LimitedReader, download, scan_file
from src.datasets.preview_io import Budget, PreviewLimit, file_extension
from src.datasets.profiling import adapter_definitions, fingerprint
from src.datasets.quality_checks import SPLITS, file_split, inspect_row, shingles, split_label
from src.datasets.sources import DatasetSource
from src.evaluation.checkpoints import atomic_json, exclusive
from src.evaluation.execution_bundle import digest, sha256

CONFIG = PROJECT_ROOT / "config/dataset_quality.json"
OUTPUT = PROJECT_ROOT / "data/processed/dataset_quality"


def document(path):
    path = Path(path)
    raw = path.read_bytes()
    return json.loads(gzip.decompress(raw) if path.suffix == ".gz" else raw)


def sections(snapshot):
    if "sections" not in snapshot:
        return snapshot, {}
    values = {k: v.get("value", v) for k, v in snapshot["sections"].items()}
    return values["catalog"], values.get("snapshot", {})


def signature(policy):
    return digest(
        {
            "formats": digest(adapter_definitions()),
            # Capacity changes must not discard completed immutable file transactions.
            "policy": {
                key: value
                for key, value in policy.items()
                if key
                not in {
                    "max_bytes_per_file",
                    "max_bytes_per_run",
                    "max_seconds_per_run",
                    "max_seconds_per_file",
                    "max_seconds_per_dataset",
                    "max_index_bytes",
                }
            },
            "versions": {
                name: importlib.metadata.version(name)
                for name in ("jsonschema", "ijson", "pyarrow")
            },
            "code": {
                name: sha256(Path(__file__).with_name(name))
                for name in (
                    "quality_checks.py",
                    "full_io.py",
                    "profiling.py",
                    "preview_metrics.py",
                )
            },
            # Report rendering/query changes cannot invalidate completed scans.
            "scanner": {
                name: digest(inspect.getsource(globals()[name]))
                for name in (
                    "QualityIndex",
                    "QualityMetrics",
                    "json_records",
                    "scan_quality_file",
                    "analysis_key",
                )
            },
        }
    )


def analysis_key(file):
    extension = file_extension(file["path"])
    return digest({"sha256": file["sha256"], "format": extension}) if file.get("sha256") else None


class QualityIndex:
    """Hashes and per-content transactions survive reruns; raw requests are never stored."""

    def __init__(self, path, policy):
        self.path, self.policy = Path(path), policy
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            PRAGMA cache_size=-32768;
            CREATE TABLE IF NOT EXISTS contents (hash TEXT PRIMARY KEY, result TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS records (
                content TEXT, hash TEXT, PRIMARY KEY(content,hash)) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS requests (hash TEXT PRIMARY KEY, shingles BLOB);
            CREATE TABLE IF NOT EXISTS features (feature BLOB, hash TEXT, PRIMARY KEY(feature,hash)) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS inputs (
                content TEXT, request TEXT, context TEXT, split TEXT,
                PRIMARY KEY(content,request,context,split)) WITHOUT ROWID;
            CREATE INDEX IF NOT EXISTS inputs_request ON inputs(request);
            CREATE TABLE IF NOT EXISTS near_pairs (a TEXT, b TEXT, similarity REAL, PRIMARY KEY(a,b)) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS audit_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        """)
        expected = signature(policy)
        old = self.db.execute("SELECT value FROM audit_meta WHERE key='signature'").fetchone()
        if old and old[0] != expected:
            self.db.close()
            raise ValueError(
                "Quality index belongs to another policy/code version; use a new workspace"
            )
        self.db.execute("INSERT OR IGNORE INTO audit_meta VALUES ('signature',?)", (expected,))
        self.db.commit()
        self.near_count = self.db.execute("SELECT count(*) FROM near_pairs").fetchone()[0]

    def cached(self, content):
        found = self.db.execute("SELECT result FROM contents WHERE hash=?", (content,)).fetchone()
        return json.loads(found[0]) if found else None

    def add_request(self, initial, counts):
        request = fingerprint(initial)
        if self.db.execute("SELECT 1 FROM requests WHERE hash=?", (request,)).fetchone():
            return request
        values, unavailable = shingles(
            initial, self.policy["near_shingle_words"], self.policy["max_shingles_per_request"]
        )
        if unavailable:
            counts["near_" + unavailable + "_requests"] += 1
        self.db.execute(
            "INSERT INTO requests VALUES (?,?)",
            (request, b"".join(sorted(values)) if values else None),
        )
        if not values:
            return request
        features = heapq.nsmallest(self.policy["near_signature_features"], values)
        candidates = self.db.execute(
            "SELECT DISTINCT hash FROM features WHERE feature IN ("
            + ",".join("?" for _ in features)
            + ") ORDER BY hash LIMIT ?",
            [*features, self.policy["max_near_candidates_per_request"] + 1],
        ).fetchall()
        if len(candidates) > self.policy["max_near_candidates_per_request"]:
            counts["near_candidate_limited_requests"] += 1
        selected = [r[0] for r in candidates[: self.policy["max_near_candidates_per_request"]]]
        other_requests = (
            self.db.execute(
                "SELECT hash,shingles FROM requests WHERE hash IN ("
                + ",".join("?" for _ in selected)
                + ") ORDER BY hash",
                selected,
            )
            if selected
            else []
        )
        for candidate, raw in other_requests:
            if self.near_count >= self.policy["max_near_pairs"]:
                counts["near_pair_limited_requests"] += 1
                break
            other = {raw[i : i + 8] for i in range(0, len(raw), 8)}
            overlap = len(values & other) / len(values | other)
            if overlap >= self.policy["near_jaccard_threshold"]:
                a, b = sorted([request, candidate])
                self.db.execute("INSERT OR IGNORE INTO near_pairs VALUES (?,?,?)", (a, b, overlap))
                self.near_count += 1
        self.db.executemany(
            "INSERT INTO features VALUES (?,?)", [(feature, request) for feature in features]
        )
        return request

    def scan(self, path, source_path, content, policy, deadline):
        cached = self.cached(content)
        if cached:
            return cached
        metrics = QualityMetrics(self, content, policy["max_record_bytes"])
        try:
            self.db.execute("BEGIN")
            extra = scan_quality_file(path, source_path, metrics, policy, deadline)
            result = {
                "counts": dict(metrics.counts),
                "issues": dict(metrics.issues),
                "parse_errors": metrics.errors,
                "rows_scanned": metrics.rows,
                **extra,
            }
            self.db.execute("INSERT INTO contents VALUES (?,?)", (content, json.dumps(result)))
            self.db.commit()
            return result
        except BaseException:
            self.db.rollback()
            self.near_count = self.db.execute("SELECT count(*) FROM near_pairs").fetchone()[0]
            raise

    def close(self):
        self.db.close()


class QualityMetrics:
    def __init__(self, index, content, max_record_bytes):
        self.index, self.content = index, content
        self.max_record_bytes = max_record_bytes
        self.rows = self.errors = 0
        # Explicit zeroes distinguish supported checks with no findings from old/unmeasured evidence.
        self.counts = Counter(
            dict.fromkeys(
                (
                    "rows",
                    "unique_record_rows",
                    "duplicate_record_rows",
                    "non_object_rows",
                    "conversation_present_rows",
                    "conversation_inspected_rows",
                    "conversation_findings_rows",
                    "conversation_unavailable_rows",
                    "tool_definition_present_rows",
                    "tool_schema_checked_rows",
                    "tool_schema_unavailable_rows",
                    "tool_schema_findings_rows",
                    "call_reference_present_rows",
                    "call_reference_fully_checked_rows",
                    "reference_with_structural_findings_rows",
                ),
                0,
            )
        )
        self.issues = Counter()
        self.split = ""

    def add(self, row):
        self.rows += 1
        if self.rows % 1000 == 0:
            used = (
                self.index.db.execute("PRAGMA page_count").fetchone()[0]
                * self.index.db.execute("PRAGMA page_size").fetchone()[0]
            )
            if used > self.index.policy["max_index_bytes"]:
                raise PreviewLimit("quality_index_size_limit")
        # Match the full profiler's passive JSON conversion for Parquet dates/bytes/decimals.
        encoded = json.dumps(row, default=str, ensure_ascii=False)
        if len(encoded.encode()) > self.max_record_bytes:
            raise PreviewLimit("record_size_limit")
        row = json.loads(encoded)
        # Whole-record equality is independent of whether an agent request can be recognized.
        inserted = self.index.db.execute(
            "INSERT OR IGNORE INTO records VALUES (?,?)", (self.content, fingerprint(row))
        ).rowcount
        self.counts["unique_record_rows" if inserted else "duplicate_record_rows"] += 1
        initial, context, counts, issues = inspect_row(row)
        self.counts.update(counts)
        self.issues.update(issues)
        if initial is not None:
            request = self.index.add_request(initial, self.counts)
            split = split_label(row.get("split")) if isinstance(row, dict) else None
            self.index.db.execute(
                "INSERT OR IGNORE INTO inputs VALUES (?,?,?,?)",
                (self.content, request, context, split or self.split),
            )


def json_records(stream, metrics, policy):
    """Preserve intrinsic split arrays rather than flatten train/test boundaries."""
    builder = target = root = None
    size = 0
    found = False
    containers = {"data", "rows", "examples", *SPLITS}
    for prefix, event, value in ijson.parse(stream, use_float=True):
        if isinstance(value, str) and len(value.encode()) > policy["max_record_bytes"]:
            raise PreviewLimit("record_size_limit")
        if prefix == "" and event == "start_map":
            root = ijson.ObjectBuilder()
        if (prefix == "" or prefix in containers) and event == "start_array":
            found, root = True, None
        if root is not None:
            size += len(str(value).encode()) if value is not None else 4
            if size > policy["max_record_bytes"]:
                raise PreviewLimit("record_size_limit")
            root.event(event, value)
        if builder is not None:
            size += len(str(value).encode()) if value is not None else 4
            if size > policy["max_record_bytes"]:
                raise PreviewLimit("record_size_limit")
            builder.event(event, value)
            if prefix == target and event in {"end_map", "end_array"}:
                metrics.split = split_label(target[:-5]) or ""
                metrics.add(builder.value)
                builder = target = None
            continue
        if prefix == "item" or (prefix.endswith(".item") and prefix[:-5] in containers):
            found = True
            if event in {"start_map", "start_array"}:
                builder, target, size = ijson.ObjectBuilder(), prefix, 0
                builder.event(event, value)
            elif event not in {"end_map", "end_array", "map_key"}:
                metrics.split = split_label(prefix[:-5]) or ""
                metrics.add(value)
    if not found:
        if root is None:
            raise PreviewLimit("unsupported_json_container")
        metrics.add(root.value)


def scan_quality_file(path, source_path, metrics, policy, deadline):
    extension = file_extension(source_path)
    if extension not in {".json", ".json.gz"}:
        return scan_file(path, source_path, metrics, policy, deadline)
    with Path(path).open("rb") as raw:
        compressed = gzip.GzipFile(fileobj=raw) if extension.endswith(".gz") else raw
        limited = LimitedReader(compressed, policy["max_decompressed_bytes_per_file"], deadline)
        with io.BufferedReader(limited) as stream:
            first = stream.peek(65536).split(b"\n", 1)[0]
            try:
                value = json.loads(first)
                line_json = isinstance(value, dict) and not any(
                    isinstance(value.get(k), list) for k in ("data", "rows", "examples", *SPLITS)
                )
            except ValueError:
                line_json = False
            if line_json:
                while line := stream.readline(policy["max_record_bytes"] + 1):
                    if len(line) > policy["max_record_bytes"]:
                        raise PreviewLimit("record_size_limit")
                    if not line.strip():
                        continue
                    try:
                        row = json.loads(line)
                    except ValueError:
                        metrics.errors += 1
                    else:
                        metrics.add(row)
            else:
                json_records(stream, metrics, policy)
    return {"entire_file_scanned": True, "decompressed_bytes": limited.used}


class QualityAudit:
    def __init__(self, snapshot, profiles, policy, output=OUTPUT):
        from src.datasets.preview_store import validate

        validate(profiles)
        self.catalog, self.bundle = sections(snapshot)
        if not self.bundle:
            # The seed's immutable selected-file units join only to exact matching
            # catalog revisions below; fresh discovered records still own inventory.
            _, self.bundle = sections(
                document(PROJECT_ROOT / "data/sample/dashboard_snapshot.json.gz")
            )
        if self.catalog.get("state") != "ready":
            raise ValueError("A complete retained quality catalog is required")
        self.policy, self.output = policy, Path(output)
        self.output.mkdir(parents=True, exist_ok=True)
        self.rows = sorted(
            [r for r in self.catalog["records"] if r["kind"] == "dataset"],
            key=lambda r: r["entry_id"],
        )
        if len({r["entry_id"] for r in self.rows}) != len(self.rows):
            raise ValueError("Duplicate quality catalog identity")
        for row in self.rows:
            if row["entry_id"] != digest({k: row[k] for k in ("kind", "repository", "revision")}):
                raise ValueError("Invalid quality catalog identity")
        self.reviews = {
            r["entry_id"]: r
            for r in document(PROJECT_ROOT / "config/dataset_reviews.json")["records"]
        }
        self.profile_input_hash = digest(profiles)
        self.profiles = {r["entry_id"]: r for r in profiles.get("records", [])}
        self.files = []
        for row in self.rows:
            profile = self.profiles.get(row["entry_id"], {})
            outcomes = {f["path"]: f for f in profile.get("files", [])}
            for spec in profile.get("manifest", []):
                split, evidence = file_split(spec["path"], row.get("splits_reported") or [])
                outcome = outcomes.get(spec["path"], {})
                self.files.append(
                    {
                        "entry_id": row["entry_id"],
                        **spec,
                        "split": split,
                        "split_evidence": evidence,
                        "sha256": outcome.get("sha256"),
                        "url": outcome.get("url")
                        or DatasetSource.for_record(row).file_url(row["revision"], spec["path"]),
                        "scope": "supported_file_manifest",
                        "inventory_complete": profile.get("tree_complete") is True,
                    }
                )
        # Reuse all reviewed selected-file units through the same file-audit interface.
        for unit in self.bundle.get("units", []):
            spec = unit["spec"]
            row = next(
                (
                    r
                    for r in self.rows
                    if r.get("canonical_id") == unit["canonical_id"]
                    and r["revision"] == spec["revision"]
                ),
                None,
            )
            if row is None or not unit.get("input_sha256"):
                continue
            path = unquote(urlparse(spec["url"]).path).rsplit("/", 1)[-1]
            if any(
                f["entry_id"] == row["entry_id"] and f.get("sha256") == unit["input_sha256"]
                for f in self.files
            ):
                continue
            self.files.append(
                {
                    "entry_id": row["entry_id"],
                    "path": path,
                    "size_bytes": None,
                    "sha256": unit["input_sha256"],
                    "url": spec["url"],
                    "split": "unknown",
                    "split_evidence": "selected_category_not_split",
                    "scope": "reviewed_selected_files",
                    "inventory_complete": False,
                }
            )
        checkpoint = self.output / "checkpoints" / signature(policy)
        checkpoint.mkdir(parents=True, exist_ok=True)
        self.index = QualityIndex(checkpoint / "index.sqlite", policy)
        self.receipt_path = checkpoint / "file_receipts.json"
        self.last_attempted = {}
        if self.receipt_path.exists():
            receipt = document(self.receipt_path)
            if receipt.get("signature") != signature(policy) or receipt.get("sha256") != digest(
                {k: v for k, v in receipt.items() if k != "sha256"}
            ):
                self.index.close()
                raise ValueError("Quality file-receipt identity mismatch")
            previous = {(f["entry_id"], f["path"]): f for f in receipt["files"]}
            self.last_attempted = receipt.get("last_attempted", {})
            for file in self.files:
                old = previous.get((file["entry_id"], file["path"]))
                if old and old["url"] == file["url"] and old["size_bytes"] == file["size_bytes"]:
                    if file.get("sha256") and file["sha256"] != old["sha256"]:
                        self.index.close()
                        raise ValueError("Pinned profile differs from prior quality file receipt")
                    file["sha256"] = old["sha256"]

    def local_files(self, directories):
        wanted = {f["sha256"] for f in self.files if f.get("sha256")}
        sizes = {
            f["size_bytes"]
            for f in self.files
            if f.get("sha256") and f.get("size_bytes") is not None
        }
        found = {}
        for directory in directories:
            for path in Path(directory).rglob("*"):
                if (
                    not path.is_file()
                    or path.is_symlink()
                    or path.stat().st_size > self.policy["max_bytes_per_file"]
                ):
                    continue
                if path.suffix in {".safetensors", ".sqlite", ".gz"}:
                    continue
                if path.stat().st_size not in sizes and path.suffix != ".bin":
                    continue
                content = sha256(path)
                if content in wanted:
                    found[content] = path
        return found

    def pending_files(self, available):
        """One pending file per dataset per round; older/unvisited datasets go first."""
        pending = defaultdict(list)
        for file in self.files:
            if file.get("sha256") and self.index.cached(analysis_key(file)):
                file["audit_status"] = "complete"
            else:
                pending[file["entry_id"]].append(file)
        queues = []
        for entry in sorted(
            pending, key=lambda key: (self.last_attempted.get(key, 0), len(pending[key]), key)
        ):
            files = sorted(
                pending[entry],
                key=lambda f: (
                    f.get("sha256") not in available,
                    f.get("size_bytes") is None,
                    f.get("size_bytes") or 0,
                    f["path"],
                ),
            )
            queues.append(deque(files))
        active = deque(queues)
        while active:
            queue = active.popleft()
            yield queue.popleft()
            if queue:
                active.append(queue)

    def run(self, *, local=(), offline=False):
        started = time.monotonic()
        deadline = started + self.policy["max_seconds_per_run"]
        parser_policy = {
            **document(PROJECT_ROOT / "config/dataset_full_profiles.json"),
            **self.policy,
        }
        budget, gate = Budget(self.policy["max_bytes_per_run"]), DownloadGate()
        available = self.local_files(local)
        by_entry = {r["entry_id"]: r for r in self.rows}
        attempted = {}
        spent = Counter()
        dataset_seconds = self.policy.get("max_seconds_per_dataset", 120)
        # The scheduler changes work order, never a file's checks or full-file requirement.
        for file in self.pending_files(available):
            row = by_entry[file["entry_id"]]
            decision = self.reviews.get(file["entry_id"], {}).get("decision", "needs_documentation")
            content = file.get("sha256")
            if content and self.index.cached(analysis_key(file)):
                file["audit_status"] = "complete"
                continue
            reason = None
            # Basic data checks are useful even when a source is outside evaluation scope.
            # Access review and source access constraints remain independent of task suitability.
            if (
                decision == "access_deferred"
                or row.get("access") in {"gated", "private"}
                or row.get("private") is True
                or row.get("gated") not in (False, None)
            ):
                reason = "access_restriction"
            elif time.monotonic() >= deadline:
                reason = "run_time_limit"
            elif spent[file["entry_id"]] >= dataset_seconds:
                reason = "dataset_time_limit"
            elif (file.get("size_bytes") or 0) > self.policy["max_bytes_per_file"]:
                reason = "file_size_limit"
            elif content and content in attempted:
                reason = attempted[content]
            if reason:
                file.update(audit_status="deferred", audit_reason=reason)
                continue
            file_started = time.monotonic()
            self.last_attempted[file["entry_id"]] = time.time_ns()
            try:
                # The dataset allowance is checked between files. A large file
                # keeps its established limit so it can eventually finish in full.
                file_deadline = min(
                    deadline,
                    file_started + self.policy["max_seconds_per_file"],
                )
                with tempfile.TemporaryDirectory(prefix="dataset-quality-") as temporary:
                    path = available.get(content)
                    if path is None:
                        if offline:
                            raise PreviewLimit("content_not_cached")
                        if file["size_bytes"] is None:
                            raise PreviewLimit("content_size_not_established")
                        path = Path(temporary) / "content"
                        fetched = download(
                            file["url"], file["size_bytes"], path, budget, file_deadline, gate=gate
                        )
                        if content and fetched["sha256"] != content:
                            raise ValueError("Pinned file checksum differs from recorded profile")
                        content = fetched["sha256"]
                        file["sha256"] = content
                    self.index.scan(
                        path, file["path"], analysis_key(file), parser_policy, file_deadline
                    )
                file["audit_status"] = "complete"
                print(f"Quality: {row['repository']} / {file['path']}: complete", flush=True)
            except (Exception, KeyboardInterrupt) as error:
                if isinstance(error, KeyboardInterrupt):
                    raise
                if isinstance(error, PreviewLimit):
                    reason = str(error)
                elif isinstance(error, HTTPError):
                    status = error.response.status_code if error.response is not None else None
                    reason = (
                        "access_restriction"
                        if status in (401, 403)
                        else "source_unavailable"
                        if status == 404
                        else "source_http_error"
                    )
                else:
                    reason = type(error).__name__
                file.update(audit_status="deferred", audit_reason=reason)
                if content:
                    attempted[content] = reason
                print(f"Quality: {row['repository']} / {file['path']}: {reason}", flush=True)
            finally:
                spent[file["entry_id"]] += time.monotonic() - file_started
        # Propagate content-addressed results to every byte-identical file/version.
        for file in self.files:
            if file.get("sha256") and self.index.cached(analysis_key(file)):
                file.update(audit_status="complete")
                file.pop("audit_reason", None)
        receipts = {
            "signature": signature(self.policy),
            "last_attempted": self.last_attempted,
            "files": [
                {k: f[k] for k in ("entry_id", "path", "url", "size_bytes", "sha256")}
                for f in self.files
                if f.get("sha256")
            ],
        }
        atomic_json(self.receipt_path, {**receipts, "sha256": digest(receipts)})
        # Bound aggregate SQL too, and let pending interrupts reach Python promptly.
        report_deadline = time.monotonic() + 600
        self.index.db.set_progress_handler(lambda: int(time.monotonic() > report_deadline), 10000)
        try:
            report = self.report()
        finally:
            self.index.db.set_progress_handler(None, 0)
        report.update(
            requested_content_bytes=budget.used,
            wall_seconds=round(time.monotonic() - started, 2),
            offline=offline,
        )
        return self.write(report)

    def report(self):
        db = self.index.db
        db.executescript("""
            DROP TABLE IF EXISTS temp.audit_files;
            CREATE TEMP TABLE audit_files(entry TEXT,path TEXT,hash TEXT,split TEXT);
        """)
        db.executemany(
            "INSERT INTO audit_files VALUES (?,?,?,?)",
            [(f["entry_id"], f["path"], analysis_key(f), f["split"]) for f in self.files],
        )
        db.executescript("""
            CREATE INDEX temp.audit_hash ON audit_files(hash);
            DROP VIEW IF EXISTS temp.scope_inputs;
            CREATE TEMP VIEW scope_inputs AS
              SELECT DISTINCT f.entry,CASE WHEN i.split='' THEN f.split ELSE i.split END AS split,i.request,i.context
              FROM audit_files f JOIN inputs i ON i.content=f.hash;
        """)
        exact = [
            dict(row)
            for row in db.execute("""
            WITH sets AS (SELECT DISTINCT entry,request FROM scope_inputs)
            SELECT a.entry AS left_entry_id,b.entry AS right_entry_id,count(*) AS shared_unique_requests
            FROM sets a JOIN sets b ON a.request=b.request AND a.entry<b.entry GROUP BY a.entry,b.entry
        """)
        ]
        contexts = {
            (r[0], r[1]): r[2]
            for r in db.execute("""
            WITH sets AS (SELECT DISTINCT entry,context FROM scope_inputs)
            SELECT a.entry,b.entry,count(*) FROM sets a JOIN sets b ON a.context=b.context AND a.entry<b.entry GROUP BY a.entry,b.entry
        """)
        }
        by_entry = {r["entry_id"]: r for r in self.rows}
        for pair in exact:
            pair["shared_unique_request_tool_contexts"] = contexts.get(
                (pair["left_entry_id"], pair["right_entry_id"]), 0
            )
            pair["same_repository_history"] = (
                by_entry[pair["left_entry_id"]]["repository"]
                == by_entry[pair["right_entry_id"]]["repository"]
            )
        split = [
            dict(row)
            for row in db.execute("""
            WITH sets AS (SELECT DISTINCT entry,split,request FROM scope_inputs WHERE split!='unknown')
            SELECT a.entry AS entry_id,a.split AS left_split,b.split AS right_split,count(*) AS shared_unique_requests
            FROM sets a JOIN sets b ON a.entry=b.entry AND a.request=b.request AND a.split<b.split GROUP BY a.entry,a.split,b.split
        """)
        ]
        near = [
            dict(row)
            for row in db.execute("""
            WITH sets AS (SELECT DISTINCT entry,request FROM scope_inputs), matches AS (
              SELECT DISTINCT min(a.entry,b.entry) AS left_entry_id,max(a.entry,b.entry) AS right_entry_id,n.a,n.b,n.similarity
              FROM near_pairs n JOIN sets a ON a.request=n.a JOIN sets b ON b.request=n.b WHERE a.entry!=b.entry)
            SELECT left_entry_id,right_entry_id,count(*) AS verified_near_request_pairs,
                   min(similarity) AS min_jaccard,max(similarity) AS max_jaccard
            FROM matches GROUP BY left_entry_id,right_entry_id
        """)
        ]
        near_split = [
            dict(row)
            for row in db.execute("""
            WITH sets AS (SELECT DISTINCT entry,split,request FROM scope_inputs WHERE split!='unknown'), matches AS (
              SELECT DISTINCT a.entry,min(a.split,b.split) AS left_split,max(a.split,b.split) AS right_split,n.a,n.b,n.similarity
              FROM near_pairs n CROSS JOIN sets a CROSS JOIN sets b
              WHERE a.request=n.a AND b.request=n.b AND a.entry=b.entry AND a.split!=b.split)
            SELECT entry AS entry_id,left_split,right_split,count(*) AS verified_near_request_pairs,
                   min(similarity) AS min_jaccard,max(similarity) AS max_jaccard
            FROM matches GROUP BY entry,left_split,right_split
        """)
        ]
        for pair in near:
            pair["same_repository_history"] = (
                by_entry[pair["left_entry_id"]]["repository"]
                == by_entry[pair["right_entry_id"]]["repository"]
            )
        mirrors = defaultdict(list)
        for file in self.files:
            if file.get("sha256"):
                mirrors[file["sha256"]].append(
                    {k: file[k] for k in ("entry_id", "path", "split", "split_evidence")}
                )
        mirrors = [
            {"content_sha256": h, "members": members}
            for h, members in sorted(mirrors.items())
            if len({by_entry[m["entry_id"]]["repository"] for m in members}) > 1
        ]
        datasets = []
        for row in self.rows:
            files = [f for f in self.files if f["entry_id"] == row["entry_id"]]
            counts, issues = Counter(), Counter()
            complete = 0
            for file in files:
                result = self.index.cached(analysis_key(file)) if file.get("sha256") else None
                if result:
                    complete += 1
                    counts.update(result["counts"])
                    issues.update(result["issues"])
                    counts["parse_errors"] += result["parse_errors"]
            profile = self.profiles.get(row["entry_id"], {})
            decision = self.reviews.get(row["entry_id"], {}).get("decision", "needs_documentation")
            status = (
                "complete"
                if files and complete == len(files)
                else "partial"
                if complete
                else "not_measured"
            )
            datasets.append(
                {
                    "entry_id": row["entry_id"],
                    "repository": row["repository"],
                    "revision": row["revision"],
                    "review_decision": decision,
                    "audit_status": status,
                    "manifest_files": len(files),
                    "audited_files": complete,
                    "complete_supported_manifest_audit": status == "complete"
                    and profile.get("tree_complete") is True
                    and all(f["scope"] == "supported_file_manifest" for f in files),
                    "counts": dict(counts),
                    "issues": dict(issues),
                    "split_label_evidence": dict(Counter(f["split_evidence"] for f in files)),
                    "unavailable_reasons": dict(
                        Counter(
                            f.get("audit_reason", "not_attempted")
                            for f in files
                            if f.get("audit_status") != "complete"
                        )
                    )
                    if files
                    else {profile.get("reason") or "profile_manifest_unavailable": 1},
                }
            )
        from src.datasets.measurements import audit_checks

        for dataset in datasets:
            dataset["checks"] = audit_checks(dataset)
        return {
            "schema": "agent-dataset-quality-v1",
            "run_id": datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ"),
            "observed_at": datetime.now(UTC).isoformat(),
            "catalog_run_id": self.catalog.get("run_id"),
            "input_sha256": digest(
                {
                    "catalog": self.rows,
                    "profiles": self.profile_input_hash,
                    "reviews": sha256(PROJECT_ROOT / "config/dataset_reviews.json"),
                }
            ),
            "audit_code_sha256": sha256(__file__),
            "review_sha256": sha256(PROJECT_ROOT / "config/dataset_reviews.json"),
            "signature": signature(self.policy),
            "versions": {
                name: importlib.metadata.version(name)
                for name in ("jsonschema", "ijson", "pyarrow")
            },
            "policy": self.policy,
            "datasets": datasets,
            "files": self.files,
            "byte_mirrors": mirrors,
            "exact_overlaps": exact,
            "split_overlaps": split,
            "near_overlaps": near,
            "near_split_overlaps": near_split,
            "summary": {
                "dataset_versions": len(datasets),
                "inventoried_files": len(self.files),
                "files_with_sha256": sum(bool(f.get("sha256")) for f in self.files),
                "audited_files": sum(d["audited_files"] for d in datasets),
                "dataset_statuses": dict(Counter(d["audit_status"] for d in datasets)),
                "byte_mirror_groups": len(mirrors),
                "cross_repository_exact_pairs": sum(
                    not p["same_repository_history"] for p in exact
                ),
                "same_repository_history_pairs": sum(p["same_repository_history"] for p in exact),
                "split_overlap_pairs": len(split),
                "near_dataset_pairs": len(near),
                "near_split_pairs": len(near_split),
                "unique_request_hashes": db.execute(
                    "SELECT count(DISTINCT request) FROM scope_inputs"
                ).fetchone()[0],
            },
            "limitations": [
                self.policy["scope"],
                "Schema/reference checks validate supported representations and argument structure, never factual answer correctness or tool execution.",
                "Missing overlap pairs are unmeasured or have no observed matches in the audited scope, never proof of independence. Full dataset coverage requires all manifest files and recognized request shapes.",
                "Split labels retain their evidence: embedded JSON/row labels are observed; filenames are inferred; a lone publisher split is a declaration. Configuration mixtures are not independently validated.",
                "Near candidates use bottom-k hashed word shingles and exact Jaccard verification. Candidate retrieval is approximate; short/oversized inputs and capped candidates remain explicit. Paraphrases, translations and semantic duplication are not measured.",
                "Mirror groups prove identical recorded file bytes, not common authorship, equivalent licenses, or identical complete repositories. Same-repository version history is separate from cross-repository overlap.",
                "Audit completion describes file coverage, not a quality pass. Basic checks do not require model-evaluation eligibility; tool checks apply only to recognized tool representations. Record duplicate counts use normalized whole-row equality within each file and are not pooled across alternate exports.",
                "Only full-file transactions enter overlap sets. Interrupted files roll back; completed immutable contents are reused. No raw prompts, references or tool arguments are published.",
            ],
        }

    def write(self, report):
        directory = self.output / report["run_id"]
        directory.mkdir(parents=True, exist_ok=False)
        report["report_sha256"] = digest(report)
        atomic_json(directory / "report.json", report)
        for name in (
            "datasets",
            "exact_overlaps",
            "split_overlaps",
            "near_overlaps",
            "near_split_overlaps",
        ):
            rows = report[name]
            with (directory / (name + ".csv")).open("w", newline="") as stream:
                if rows:
                    writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
                    writer.writeheader()
                    writer.writerows(
                        {
                            k: json.dumps(v) if isinstance(v, (dict, list)) else v
                            for k, v in row.items()
                        }
                        for row in rows
                    )
        names = {r["entry_id"]: r["repository"] for r in report["datasets"]}
        lines = [
            "# Dataset quality audit",
            "",
            f"Observed: {report['observed_at']}",
            "",
            json.dumps(report["summary"], indent=2),
            "",
            "## Measured findings",
            "",
        ]
        for pair in sorted(report["exact_overlaps"], key=lambda p: -p["shared_unique_requests"])[
            :30
        ]:
            if not pair["same_repository_history"]:
                lines.append(
                    f"- {names[pair['left_entry_id']]} ↔ {names[pair['right_entry_id']]}: {pair['shared_unique_requests']:,} shared distinct requests; {pair['shared_unique_request_tool_contexts']:,} matching request/tool contexts."
                )
        for pair in report["split_overlaps"][:30]:
            lines.append(
                f"- {names[pair['entry_id']]}: {pair['left_split']} / {pair['right_split']}: {pair['shared_unique_requests']:,} shared requests. Inspect split-label evidence before interpreting this as leakage."
            )
        lines += ["", "## Limitations", "", *["- " + line for line in report["limitations"]], ""]
        (directory / "DATASET_QUALITY_REPORT.md").write_text("\n".join(lines))
        atomic_json(
            self.output / "latest_complete.json",
            {"run_id": report["run_id"], "report_path": str((directory / "report.json").resolve())},
        )
        return directory / "report.json"


def run(snapshot, profiles, *, policy_path=CONFIG, output=OUTPUT, local=(), offline=False):
    policy = document(policy_path)
    policy.setdefault("max_seconds_per_dataset", 120)
    for key in (
        "max_bytes_per_file",
        "max_bytes_per_run",
        "max_seconds_per_run",
        "max_seconds_per_file",
        "max_seconds_per_dataset",
        "max_index_bytes",
        "near_shingle_words",
        "near_signature_features",
        "max_shingles_per_request",
        "max_near_candidates_per_request",
        "max_near_pairs",
    ):
        if type(policy.get(key)) is not int or policy[key] < 1:
            raise ValueError("Invalid quality policy: " + key)
    if not 0 < policy["near_jaccard_threshold"] <= 1:
        raise ValueError("Invalid near-duplicate threshold")
    Path(output).mkdir(parents=True, exist_ok=True)
    with exclusive(output):
        audit = QualityAudit(snapshot, profiles, policy, output)
        try:
            return audit.run(local=local, offline=offline)
        finally:
            audit.index.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profiles", type=Path, required=True, help="Sealed full-profile report")
    parser.add_argument(
        "--snapshot",
        type=Path,
        help="Catalog/dashboard snapshot; otherwise use the profile run's input.json",
    )
    parser.add_argument("--policy", type=Path, default=CONFIG)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--local-cache", type=Path, action="append")
    args = parser.parse_args()
    if args.snapshot:
        snapshot = document(args.snapshot)
    else:
        source = document(args.profiles.parent / "input.json")
        snapshot = {
            "state": "ready",
            "run_id": source["catalog_run_id"],
            "records": source["datasets"],
        }
    path = run(
        snapshot,
        document(args.profiles),
        policy_path=args.policy,
        output=args.output,
        offline=args.offline,
        local=args.local_cache
        or [
            PROJECT_ROOT / "data/raw/dataset_profiles/cache",
            PROJECT_ROOT / "data/raw/evaluation_suite_sources",
            PROJECT_ROOT / "data/raw/evaluation_sources",
        ],
    )
    print(json.dumps({"report": str(path), "summary": document(path)["summary"]}, indent=2))


if __name__ == "__main__":
    main()
