"""Bounded passive preview IO, honest sample metrics, exact versions and atomic storage."""

import io
import json
from copy import deepcopy
from types import SimpleNamespace

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from huggingface_hub import RepoFile
from sqlalchemy import create_engine

from src.catalog.discovery import entry
from src.datasets import preview_store
from src.datasets.preview_io import Budget, PreviewLimit, RangeFile, read_file, text_rows
from src.datasets.preview_metrics import profile_rows
from src.datasets.previews import CONFIG, preview_dataset, source_rows, validate_policy
from src.evaluation.execution_bundle import digest

OLD, NEW = "a" * 40, "b" * 40


def row(**values):
    return {**entry("dataset", "test/data", OLD, origin="test"), **values}


class Response:
    def __init__(self, content, start, end, total, status=206):
        self.content, self.status_code = content, status
        self.headers = {"Content-Range": f"bytes {start}-{end}/{total}"}

    def raise_for_status(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def iter_content(self, size):
        for offset in range(0, len(self.content), size):
            yield self.content[offset : offset + size]


def remote_bytes(content, limit=10_000_000, status=206):
    calls = []

    def get(url, **options):
        start, end = map(int, options["headers"]["Range"].removeprefix("bytes=").split("-"))
        calls.append((start, end))
        return Response(content[start : end + 1], start, end, len(content), status)

    return RangeFile(
        "https://huggingface.co/file", len(content), Budget(limit), limit, get=get
    ), calls


def test_range_limits_are_checked_before_network_and_validate_response():
    remote, calls = remote_bytes(b"abcdefgh", limit=4)
    with pytest.raises(PreviewLimit):
        remote.read(5)
    assert not calls
    assert remote.read(4) == b"abcd"
    with pytest.raises(PreviewLimit):
        remote.read(1)
    remote, calls = remote_bytes(b"abcdefgh", status=200)
    remote.seek(2)
    with pytest.raises(PreviewLimit, match="ignored_range"):
        remote.read(2)


def test_real_parquet_batches_footer_schema_and_memory_deferral():
    buffer = io.BytesIO()
    pq.write_table(pa.table({"query": [f"q{i}" for i in range(30)], "tools": ["[]"] * 30}), buffer)
    content = buffer.getvalue()
    remote, _ = remote_bytes(content)
    rows, errors, metadata = read_file(remote, "train.parquet", 5, 1_000_000)
    assert len(rows) == 5 and errors == 0
    assert metadata["file_rows_from_footer"] == 30 and metadata["columns"] == ["query", "tools"]
    remote, _ = remote_bytes(content)
    with pytest.raises(PreviewLimit, match="memory_limit"):
        read_file(remote, "train.parquet", 5, 1)
    assert remote.metadata["columns"] == ["query", "tools"]


def test_text_prefix_formats_do_not_claim_full_validation_or_partial_utf8_failure():
    rows, errors = text_rows(
        b'{"x":1}\nBAD\n{"x":2}\npartial', ".jsonl", 200, prefix_complete=False
    )
    assert rows == [{"x": 1}, {"x": 2}] and errors == 1
    rows, errors = text_rows(b'[{"x":1},{"x":2},', ".json", 1, prefix_complete=False)
    assert rows == [{"x": 1}] and errors == 0
    rows, errors = text_rows(b'{"x":1}\n{"x":2}\n', ".json", 200, prefix_complete=True)
    assert len(rows) == 2
    rows, _ = text_rows('{"x":"你好"}\n尾'.encode()[:-1], ".jsonl", 200, prefix_complete=False)
    assert rows == [{"x": "你好"}]
    rows, _ = text_rows(b"query,answer\nhello,world\n", ".csv", 200, prefix_complete=True)
    assert rows == [{"query": "hello", "answer": "world"}]


def test_metrics_keep_sample_denominators_and_unknown_input_tokens():
    rows = [{"query": "x", "answer": None}, {"query": "x", "answer": None}, {"query": "y"}, 42]
    result = profile_rows(rows, parse_errors=2)
    assert (
        result["sample_rows"] == 4 and result["object_rows"] == 3 and result["non_object_rows"] == 1
    )
    assert result["duplicate_record_rows"] == 1 and result["duplicate_initial_input_rows"] == 1
    answer = next(c for c in result["columns"] if c["name"] == "answer")
    assert answer["missing_rows"] == 3 and answer["observed_rows"] == 3
    assert result["initial_input_tokens"]["p95"] is None
    assert profile_rows([{"unrecognized": 1}])["duplicate_initial_input_rows"] is None
    assert "Not verified" in result["reference_semantics"]


def test_access_and_existing_evidence_short_circuit_without_downloads():
    class API:
        def dataset_info(self, *args, **kwargs):
            pytest.fail("must not request content")

    policy = json.loads(CONFIG.read_text())
    assert (
        preview_dataset(row(profile_status="profiled"), policy, Budget(100), api=API())["status"]
        == "existing_full_profile"
    )
    assert (
        preview_dataset(row(access="gated"), policy, Budget(100), api=API())["status"] == "deferred"
    )

    class Changed:
        def dataset_info(self, *args, **kwargs):
            assert kwargs["revision"] == OLD
            return SimpleNamespace(sha=NEW)

    result = preview_dataset(row(), policy, Budget(100), api=Changed())
    assert result["status"] == "error" and result["reason"] == "ValueError"


def test_catalog_identity_and_policy_are_checked_before_work():
    snapshot = {"state": "ready", "records": [row()]}
    assert len(source_rows(snapshot)) == 1
    snapshot["records"] *= 2
    with pytest.raises(ValueError, match="Duplicate"):
        source_rows(snapshot)
    policy = json.loads(CONFIG.read_text())
    policy["max_rows_per_dataset"] = 1_000_000
    with pytest.raises(ValueError, match="bounded"):
        validate_policy(policy)


def report():
    record = {
        **row(),
        "status": "sample_profiled",
        "coverage": "bounded_nonrandom_preview",
        "profile_id": "test",
        "metrics": {"sample_rows": 2},
    }
    payload = {
        "schema": "agent-dataset-previews-v1",
        "run_id": "20261205",
        "observed_at": "now",
        "status": "complete",
        "expected_entry_ids": [record["entry_id"]],
        "catalog_run_id": "catalog-test",
        "limitations": ["Synthetic fixture; never published"],
        "requested_content_bytes": 0,
        "policy": {"max_rows_per_dataset": 200, "max_bytes_per_run": 1024},
        "records": [record],
        "counts": {"sample_profiled": 1},
    }
    return {**payload, "report_sha256": digest(payload)}


def test_preview_store_is_atomic_idempotent_and_does_not_replace_full_profiles():
    engine = create_engine("sqlite://")
    assert preview_store.read_snapshot(engine.connect())["state"] == "empty"
    preview_store.initialize(engine)
    saved = report()
    assert preview_store.persist(engine, saved)["stored_entries"] == 1
    assert preview_store.persist(engine, saved)["stored_entries"] == 1
    with engine.connect() as connection:
        loaded = preview_store.read_snapshot(connection)
    assert loaded["records"] == saved["records"]
    changed = deepcopy(saved)
    changed["counts"] = {}
    with pytest.raises(ValueError, match="identity"):
        preview_store.persist(engine, changed)
    changed.pop("report_sha256")
    changed["report_sha256"] = digest(changed)
    with pytest.raises(ValueError, match="counts"):
        preview_store.persist(engine, changed)
    incomplete = deepcopy(saved)
    incomplete["records"] = []
    incomplete.pop("report_sha256")
    incomplete["report_sha256"] = digest(incomplete)
    with pytest.raises(ValueError, match="incomplete"):
        preview_store.persist(engine, incomplete)
    engine.dispose()


def test_schema_only_outcome_retains_footer_evidence(monkeypatch):
    policy = json.loads(CONFIG.read_text())

    class API:
        def dataset_info(self, *args, **kwargs):
            return SimpleNamespace(sha=OLD, private=False, gated=False)

        def list_repo_tree(self, *args, **kwargs):
            assert kwargs["revision"] == OLD and kwargs["token"] is False
            return [RepoFile(path="data.parquet", size=1000, oid="blob")]

    def too_large(remote, *args):
        remote.metadata = {"columns": ["messages"], "file_rows_from_footer": 5000}
        raise PreviewLimit("parquet_row_group_memory_limit")

    monkeypatch.setattr("src.datasets.previews.read_file", too_large)
    result = preview_dataset(row(), policy, Budget(10000), api=API())
    assert result["status"] == "schema_preview" and "metrics" not in result
    assert result["files"][0]["file_rows_from_footer"] == 5000


def test_dashboard_preview_does_not_inherit_between_revisions_or_mark_evaluated():
    from src.dashboard.datasets import dataset_profile, merge_snapshot
    from tests.test_dashboard import encoded

    dataset = row(evaluation_status="not_evaluated", completed_counterparts=0)
    newer = entry(
        "dataset",
        "test/data",
        NEW,
        origin="head",
        evaluation_status="not_evaluated",
        completed_counterparts=0,
    )
    preview = {
        **dataset,
        "status": "sample_profiled",
        "metrics": profile_rows([{"query": "a", "answer": "b"}]),
        "reason": "Sample inspected",
        "files": [],
    }
    catalog = {
        "state": "ready",
        "records": [dataset, newer],
        "dataset_previews": {"state": "ready", "run_id": "preview-run", "records": [preview]},
    }
    merged = merge_snapshot({"state": "ready", "units": []}, catalog)
    by_revision = {r["revision"]: r for r in merged["dataset_records"]}
    assert by_revision[OLD]["structure_status"] == "Sample profiled · unverified"
    assert by_revision[NEW]["structure_status"] == "Metadata only · unverified"
    assert all(r["evaluation_status"] == "not_evaluated" for r in by_revision.values())
    from src.dashboard.views import profile_details

    text = encoded(dataset_profile(merged, dataset["entry_id"])) + encoded(
        profile_details(merged, "discovery:" + dataset["entry_id"])
    )
    from src.dashboard.profiles import explorer_units, profile_facts

    facts = profile_facts(merged, explorer_units(merged, dataset["entry_id"])[0])
    assert facts["rows"] == 1 and facts["scope"] == "Nonrandom content sample"
    assert "nonrandom" in text and "recorded scope" in text
    assert "Metadata-only discovery does not download" not in text


def test_failed_preview_publication_cannot_promote_pointer(tmp_path, monkeypatch):
    from src.orchestration import profiles as workflow

    path = tmp_path / "report.json"
    path.write_text(json.dumps(report()))
    pointer = tmp_path / "latest_complete.json"
    pointer.write_text("previous")

    def fail(*args):
        raise RuntimeError("publication failure")

    monkeypatch.setattr(workflow, "publish_previews", fail)
    with pytest.raises(RuntimeError, match="publication failure"):
        workflow.preview_flow.fn(target="hosted", report_path=str(path), output=str(tmp_path))
    assert pointer.read_text() == "previous"


def test_sample_reuse_requires_identical_source_code_policy_and_tokenizer(tmp_path, monkeypatch):
    from src.datasets import previews

    policy = json.loads(CONFIG.read_text())
    source = row()
    observed = {
        **source,
        "status": "sample_profiled",
        "profile_id": "test",
        "metrics": {"sample_rows": 1},
        "source_sha256": digest(previews.DatasetSource.for_record(source).definition()),
    }
    old = {
        "run_id": "old",
        "code_sha256": previews.code_hash(),
        "policy_sha256": digest(policy),
        "records": [observed],
        "tokenizer": None,
    }
    monkeypatch.setattr(
        previews,
        "preview_dataset",
        lambda *args, **kwargs: pytest.fail("successful sample should be reused"),
    )
    path = previews.run(
        {"state": "ready", "run_id": "catalog", "records": [source]},
        output=tmp_path,
        use_tokens=False,
        cached=old,
    )
    saved = json.loads(path.read_text())
    assert saved["records"][0]["reused_from_run"] == "old"
    assert saved["requested_content_bytes"] == 0


def test_gzip_samples_are_bounded_in_decompressed_bytes_and_do_not_open_archives():
    import gzip

    from src.datasets.preview_io import file_extension

    content = gzip.compress(b'{"query":"hi"}\n' * 100_000)
    remote, _ = remote_bytes(content)
    rows, errors, metadata = read_file(remote, "train.jsonl.gz", 200, 1_000_000)
    assert len(rows) == 200 and errors == 0
    assert metadata["decompressed_prefix_bytes"] == 1024 * 1024
    assert metadata["entire_stream_decoded"] is False
    assert file_extension("archive.tar.gz") == ".gz"
    assert file_extension("data.csv.gz") == ".csv.gz"
    remote, _ = remote_bytes(gzip.compress(b"query,answer\nhi,ok\n"))
    rows, errors, metadata = read_file(remote, "train.csv.gz", 200, 1_000_000)
    assert rows == [{"query": "hi", "answer": "ok"}] and metadata["entire_stream_decoded"] is True


def test_later_api_failure_preserves_earlier_same_version_evidence_and_attempt():
    engine = create_engine("sqlite://")
    preview_store.initialize(engine)
    first = report()
    preview_store.persist(engine, first)
    later = deepcopy(first)
    later["run_id"] = "20261206"
    later["records"][0].update(status="error", reason="HfHubHTTPError")
    later["records"][0].pop("metrics")
    later["counts"] = {"error": 1}
    later.pop("report_sha256")
    later["report_sha256"] = digest(later)
    preview_store.persist(engine, later)
    with engine.connect() as connection:
        display = preview_store.read_display(connection)
    assert display["counts"] == {"sample_profiled": 1}
    assert display["latest_attempt_counts"] == {"error": 1}
    assert display["records"][0]["evidence_run_id"] == first["run_id"]
    assert display["records"][0]["latest_attempt"]["status"] == "error"
    assert display["records"][0]["metrics"]["sample_rows"] == 2
    engine.dispose()


def test_api_pacer_reserves_bounded_slots_without_network_or_real_sleep():
    from src.datasets.preview_rate import Pacer

    now = [10.0]
    waits = []

    def sleep(seconds):
        waits.append(seconds)
        now[0] += seconds

    pacer = Pacer(per_minute=80, clock=lambda: now[0], sleep=sleep)
    for _ in range(4):
        pacer(None)
    assert waits == [0.75, 0.75, 0.75]
    with pytest.raises(ValueError):
        Pacer(per_minute=1000)
