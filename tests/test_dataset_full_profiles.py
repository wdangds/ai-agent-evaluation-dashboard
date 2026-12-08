"""Whole-file coverage, late failures, cross-shard metrics and reusable immutable evidence."""

import gzip
import json
import time
from copy import deepcopy
from types import SimpleNamespace

import ijson
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from src.catalog.discovery import entry
from src.datasets import full_profiles, preview_store
from src.datasets.full_io import DownloadGate, download, scan_file
from src.datasets.full_metrics import FullMetrics, quantiles
from src.datasets.preview_io import Budget, PreviewLimit
from src.datasets.preview_metrics import profile_rows
from src.evaluation.execution_bundle import digest, sha256


def policy():
    return json.loads(full_profiles.CONFIG.read_text())


def test_streaming_metrics_match_existing_sample_definitions_across_shards(tmp_path):
    rows = [
        {"query": " a  b ", "x": 1},
        {"query": "a b", "x": 1},
        {"query": "new", "late": None},
        7,
    ]
    metrics = FullMetrics(tmp_path / "hashes.sqlite", policy())
    try:
        for row in rows:
            metrics.add(row)
        full = metrics.result()
        sample = profile_rows(rows)
        for key in (
            "object_rows",
            "non_object_rows",
            "columns",
            "duplicate_record_rows",
            "duplicate_initial_input_rows",
            "initial_input_characters",
            "initial_input_tokens",
        ):
            assert full[key] == sample[key]
        assert full["rows_scanned"] == 4
        assert full["duplicate_record_rows"] == 1
        assert quantiles({1: 2, 7: 1})["p95"] == pytest.approx(6.4)
    finally:
        metrics.close()


@pytest.mark.parametrize("kind", [".json", ".jsonl.gz", ".csv", ".parquet"])
def test_full_parser_has_no_200_row_cap_and_reads_all_parquet_groups(tmp_path, kind):
    path, rules = tmp_path / "input", policy()
    rows = [{"query": f"q{i}"} for i in range(513)]
    if kind == ".parquet":
        pq.write_table(pa.Table.from_pylist(rows), path, row_group_size=41)
    elif kind == ".json":
        path.write_text(json.dumps(rows))
    elif kind.endswith(".gz"):
        path.write_bytes(gzip.compress("\n".join(map(json.dumps, rows)).encode()))
    else:
        path.write_text("query\n" + "\n".join(f"q{i}" for i in range(513)))
    metrics = FullMetrics(tmp_path / "hashes.sqlite", rules)
    try:
        evidence = scan_file(path, "data" + kind, metrics, rules, time.monotonic() + 60)
        assert evidence["entire_file_scanned"]
        assert evidence["rows_scanned"] == metrics.result()["rows_scanned"] == 513
        if kind == ".parquet":
            assert evidence["row_groups"] == 13
    finally:
        metrics.close()


def test_split_arrays_all_processed_and_late_malformed_json_never_complete(tmp_path):
    path, rules = tmp_path / "input", policy()
    metrics = FullMetrics(tmp_path / "hashes.sqlite", rules)
    try:
        path.write_text('{"train":[{"query":"a"}],"test":[{"query":"b"}],"metadata":1}')
        assert (
            scan_file(path, "data.json", metrics, rules, time.monotonic() + 60)["rows_scanned"] == 2
        )
        path.write_text('[{"query":"a"}, {"query":"b"}] TRAILING GARBAGE')
        with pytest.raises(ijson.JSONError):
            scan_file(path, "data.json", metrics, rules, time.monotonic() + 60)
    finally:
        metrics.close()


def fake_source(monkeypatch, tmp_path, contents):
    from huggingface_hub import RepoFile

    row = entry("dataset", "test/full", "a" * 40, origin="test")
    files = [
        RepoFile(path=name, size=len(content), oid="b" * 40) for name, content in contents.items()
    ]
    api = SimpleNamespace(
        dataset_info=lambda *a, **k: SimpleNamespace(
            sha=row["revision"], private=False, gated=False
        ),
        list_repo_tree=lambda *a, **k: iter(files),
    )

    def download(url, size, path, budget, deadline, **kwargs):
        budget.claim(size)
        name = next(name for name in contents if url.endswith(name))
        path.write_bytes(contents[name])
        return {"downloaded_bytes": size, "sha256": sha256(path)}

    monkeypatch.setattr(full_profiles, "download", download)
    return row, api


def test_complete_manifest_excludes_metadata_but_never_skips_profiled_sources(
    monkeypatch, tmp_path
):
    row, api = fake_source(
        monkeypatch,
        tmp_path,
        {
            "train.jsonl": b'{"query":"same"}\n',
            "test.jsonl": b'{"query":"same"}\n',
            "metadata.json": b"{}",
            "unsupported.arrow": b"abc",
        },
    )
    row["profile_status"] = "profiled"
    result = full_profiles.full_dataset(row, policy(), Budget(10000), api=api)
    assert result["status"] == "full_profiled"
    assert result["complete_scan"]
    assert result["metrics"]["rows_scanned"] == 2
    assert result["metrics"]["duplicate_record_rows"] == 1
    assert result["manifest_file_count"] == 2
    assert result["excluded_files"] == ["metadata.json"]
    assert result["unsupported_files"] == ["unsupported.arrow"]


@pytest.mark.parametrize("truncated", [False, True])
def test_github_subtree_scans_all_rows_and_never_claims_truncated_coverage(
    monkeypatch, tmp_path, truncated
):
    content = b"\n".join(json.dumps({"query": f"question {i}"}).encode() for i in range(513))
    row, _ = fake_source(monkeypatch, tmp_path, {"train.jsonl": content})
    row.update(
        repository="github:another/benchmark/tasks",
        source={
            "provider": "github",
            "repository": "another/benchmark",
            "path": "data",
            "exclude_paths": ["answers/**"],
        },
    )
    calls = []

    def get(url, **kwargs):
        calls.append(url)
        if url.endswith("/benchmark"):
            value = {"private": False}
        elif "/git/commits/" in url:
            value = {"tree": {"sha": "root"}}
        elif url.endswith("/git/trees/root"):
            value = {
                "truncated": False,
                "tree": [{"path": "data", "type": "tree", "sha": "subtree"}],
            }
        elif "?recursive=1" in url:
            value = {
                "truncated": truncated,
                "tree": [
                    {"path": name, "type": "blob", "size": len(content), "sha": "b" * 40}
                    for name in ["train.jsonl", "answers/gold.jsonl"]
                ],
            }
        else:
            value = {"sha": row["revision"]}
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: value)

    result = full_profiles.full_dataset(row, policy(), Budget(100000), get=get)
    if truncated:
        assert not result["complete_scan"] and result["status"] == "error"
    else:
        assert result["complete_scan"] and result["metrics"]["rows_scanned"] == 513
        assert result["excluded_files"] == ["data/answers/gold.jsonl"]
        assert result["files"][0]["url"].startswith(
            "https://raw.githubusercontent.com/another/benchmark/"
        )
    assert all("another/benchmark" in url for url in calls)


def test_late_parse_findings_are_full_coverage_but_truncation_is_not(monkeypatch, tmp_path):
    row, api = fake_source(monkeypatch, tmp_path, {"train.jsonl": b'{"query":"a"}\nBAD\n'})
    result = full_profiles.full_dataset(row, policy(), Budget(10000), api=api)
    assert result["status"] == "full_profiled_with_findings"
    assert result["metrics"]["parse_errors"] == 1
    row, api = fake_source(monkeypatch, tmp_path, {"train.json": b'[{"query":"a"},'})
    result = full_profiles.full_dataset(row, policy(), Budget(10000), api=api)
    assert result["status"] == "error" and not result["complete_scan"]
    assert result["metrics"]["rows_scanned"] == 0  # unfinished-file transaction rolled back
    assert not result["files"][0]["entire_file_scanned"]


def test_sealed_checkpoint_reuse_and_storage_rejects_partial_coverage(monkeypatch, tmp_path):
    row, api = fake_source(monkeypatch, tmp_path, {"train.jsonl": b'{"query":"a"}\n'})
    real_scan, calls = full_profiles.full_dataset, []

    def scan(*args, **kwargs):
        calls.append(1)
        return real_scan(*args, **kwargs, api=api)

    monkeypatch.setattr(full_profiles, "full_dataset", scan)
    snapshot = {"state": "ready", "run_id": "catalog-test", "records": [row]}
    path = full_profiles.run(snapshot, output=tmp_path / "runs", use_tokens=False)
    report = json.loads(path.read_text())
    preview_store.validate(report)
    import csv

    from src.datasets.preview_reporting import write_reports

    write_reports(report, path.parent)
    with (path.parent / "summary.csv").open() as stream:
        exported = next(csv.DictReader(stream))
    assert exported["rows_scanned"] == "1" and exported["parse_errors"] == "0"
    again = json.loads(
        full_profiles.run(snapshot, output=tmp_path / "runs", use_tokens=False).read_text()
    )
    assert len(calls) == 1 and again["records"][0]["reused_from_run"] == "local-checkpoint"
    bad = deepcopy(report)
    bad["records"][0]["files"][0]["entire_file_scanned"] = False
    bad["report_sha256"] = digest({k: v for k, v in bad.items() if k != "report_sha256"})
    with pytest.raises(ValueError, match="EOF"):
        preview_store.validate(bad)


def test_budget_failure_never_promotes_full_and_does_not_download(monkeypatch, tmp_path):
    row, api = fake_source(monkeypatch, tmp_path, {"train.jsonl": b'{"query":"a"}\n'})
    result = full_profiles.full_dataset(row, policy(), Budget(1), api=api)
    assert result["status"] == "deferred" and result["reason"] == "run_byte_budget"
    assert not result["complete_scan"] and result["metrics"]["rows_scanned"] == 0


def test_full_evidence_survives_later_sample_and_is_not_model_evaluation(monkeypatch, tmp_path):
    from sqlalchemy import create_engine

    from src.dashboard.datasets import dataset_profile, merge_snapshot
    from tests.test_dashboard import encoded

    row, api = fake_source(monkeypatch, tmp_path, {"train.jsonl": b'{"query":"a"}\n'})
    row.update(evaluation_status="not_evaluated", completed_counterparts=0)
    original = full_profiles.full_dataset
    monkeypatch.setattr(full_profiles, "full_dataset", lambda *a, **k: original(*a, **k, api=api))
    report = json.loads(
        full_profiles.run(
            {"state": "ready", "run_id": "catalog", "records": [row]},
            output=tmp_path / "runs",
            use_tokens=False,
        ).read_text()
    )
    engine = create_engine("sqlite://")
    preview_store.metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(
            preview_store.migrations.insert().values(
                version="009", sha256=sha256(preview_store.SCHEMA)
            )
        )
    preview_store.persist(engine, report)
    later = deepcopy(report)
    later["run_id"] += "-later"
    later["records"] = [
        {
            **row,
            "status": "sample_profiled",
            "coverage": "bounded_nonrandom_preview",
            "metrics": profile_rows([{"query": "a"}]),
            "profile_id": "sample",
        }
    ]
    later["counts"] = {"sample_profiled": 1}
    later["policy"] = {"max_rows_per_dataset": 200}
    later["report_sha256"] = digest({k: v for k, v in later.items() if k != "report_sha256"})
    preview_store.persist(engine, later)
    with engine.connect() as connection:
        displayed = preview_store.read_display(connection)
    assert displayed["records"][0]["status"] == "full_profiled"
    assert displayed["records"][0]["latest_attempt"]["status"] == "sample_profiled"
    merged = merge_snapshot(
        {"state": "ready", "units": []},
        {"state": "ready", "records": [row], "dataset_previews": displayed},
    )
    from src.dashboard.views import profile_details

    text = encoded(dataset_profile(merged, row["entry_id"])) + encoded(
        profile_details(merged, "discovery:" + row["entry_id"])
    )
    assert "Full supported-file manifest" in text and "1 / 1 manifest files" in text
    from src.dashboard.profiles import explorer_units, profile_facts

    facts = profile_facts(merged, explorer_units(merged, row["entry_id"])[0])
    assert facts["rows"] == 1 and facts["scope"] == "Full supported-file manifest"
    assert "No full-file measurements" not in text
    assert merged["dataset_records"][0]["evaluation_status"] == "not_evaluated"
    from src.dashboard.datasets import catalog_data

    overview_text = str(catalog_data({**merged, "status": "completed_with_findings"}))
    assert "1 datasets" in overview_text
    assert catalog_data(merged)[0][0]["rows"] == 1
    assert "Reviewed bundle datasets" not in overview_text


def test_interrupted_manifest_resumes_at_next_file_with_exact_cross_file_duplicates(
    monkeypatch, tmp_path
):
    row, api = fake_source(
        monkeypatch,
        tmp_path,
        {"shard0.jsonl": b'{"query":"same"}\n', "shard1.jsonl": b'{"query":"same"}\n'},
    )
    original, calls = full_profiles.download, []

    def sometimes_fails(url, *args, **kwargs):
        calls.append(url)
        if len(calls) == 2:
            raise PreviewLimit("dataset_time_limit")
        return original(url, *args, **kwargs)

    monkeypatch.setattr(full_profiles, "download", sometimes_fails)
    options = {"api": api, "workspace": tmp_path / "resume"}
    first = full_profiles.full_dataset(row, policy(), Budget(10000), **options)
    assert not first["complete_scan"] and first["metrics"]["rows_scanned"] == 1
    second = full_profiles.full_dataset(row, policy(), Budget(10000), **options)
    assert second["complete_scan"] and second["resumed_file_count"] == 1
    assert second["metrics"]["rows_scanned"] == 2
    assert second["metrics"]["duplicate_record_rows"] == 1
    assert (
        len(calls) == 3 and calls[0].endswith("shard0.jsonl") and calls[-1].endswith("shard1.jsonl")
    )


def test_shared_resolver_pacing_and_429_backoff_before_retry(tmp_path):
    now, calls = [0.0], []
    gate = DownloadGate(
        per_minute=180,
        clock=lambda: now[0],
        sleep=lambda seconds: now.__setitem__(0, now[0] + seconds),
    )

    class Response:
        def __init__(self, status):
            self.status_code = status
            self.headers = {"RateLimit": '"resolvers";r=0;t=2'}

        def close(self):
            pass

        def raise_for_status(self):
            assert self.status_code == 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def iter_content(self, *args):
            yield b"abc"

    def get(*args, **kwargs):
        calls.append(now[0])
        return Response(429 if len(calls) == 1 else 200)

    result = download(
        "https://huggingface.co/file",
        3,
        tmp_path / "file",
        Budget(3),
        time.monotonic() + 60,
        get=get,
        gate=gate,
    )
    assert result["downloaded_bytes"] == 3 and calls == [0, 3]
    with pytest.raises(PreviewLimit, match="run_byte_budget"):
        download(
            "https://huggingface.co/file",
            3,
            tmp_path / "file",
            Budget(1),
            time.monotonic() + 60,
            get=get,
            gate=gate,
        )
    assert len(calls) == 2


def test_dynamic_bundle_includes_weekly_additions_and_keeps_reviews_revision_bound():
    from src.datasets.sources import DatasetBundle

    bundle = DatasetBundle.load()
    original = deepcopy(bundle.data)
    pinned = bundle.sources[0]
    rows = [entry("dataset", pinned["repository"], pinned["revision"], origin="test")]
    snapshot = {"state": "ready", "run_id": "week-one", "records": rows}
    first = bundle.resolve(snapshot)
    assert first["datasets"][0]["reviewed_units"] == pinned["units"]
    newer = entry("dataset", pinned["repository"], "b" * 40, origin="test")
    added = entry(
        "dataset", "NewPublisher/new-weekly-dataset", "c" * 40, origin="test", access="gated"
    )
    second = bundle.resolve({**snapshot, "run_id": "week-two", "records": [*rows, newer, added]})
    assert set(second["expected_entry_ids"]) == {r["entry_id"] for r in [*rows, newer, added]}
    by_id = {r["entry_id"]: r for r in second["datasets"]}
    assert by_id[newer["entry_id"]]["reviewed_units"] == []
    assert by_id[added["entry_id"]]["source"]["repository"] == added["repository"]
    assert by_id[added["entry_id"]]["access"] == "gated"
    assert first["configuration_sha256"] == second["configuration_sha256"]
    assert snapshot["records"] == rows and bundle.data == original


def test_catalog_cli_offline_replays_full_inventory_without_requests_or_pointer_changes(
    monkeypatch, tmp_path, capsys
):
    from src.datasets import pipeline

    row, api = fake_source(monkeypatch, tmp_path, {"train.jsonl": b'{"query":"a"}\n'})
    real_scan = full_profiles.full_dataset
    monkeypatch.setattr(full_profiles, "full_dataset", lambda *a, **k: real_scan(*a, **k, api=api))
    output = tmp_path / "runs"
    path = full_profiles.run(
        {"state": "ready", "run_id": "catalog", "records": [row]}, output=output, use_tokens=False
    )
    resolved = json.loads((path.parent / "resolved_bundle.json").read_text())
    report = json.loads(path.read_text())
    assert report["resolved_bundle_sha256"] == digest(resolved)
    assert resolved["expected_entry_ids"] == report["expected_entry_ids"]
    pointer = output / "latest_complete.json"
    saved_pointer = json.dumps({"run_id": report["run_id"], "report_path": str(path)})
    pointer.write_text(saved_pointer)
    before = path.read_bytes()

    def no_requests(*args, **kwargs):
        raise AssertionError("Offline catalog replay must not request sources or rescan files")

    import requests

    monkeypatch.setattr(requests.sessions.Session, "request", no_requests)
    monkeypatch.setattr(full_profiles, "full_dataset", no_requests)
    monkeypatch.setattr(
        "src.orchestration.dataset_flow.invoke_flow",
        lambda operation, **options: operation.fn(**options),
    )
    monkeypatch.setattr("sys.argv", ["pipeline", "--offline", "--output-dir", str(output)])
    pipeline.main()
    assert pointer.read_text() == saved_pointer and path.read_bytes() == before
    rendered = capsys.readouterr().out
    assert "replaying saved full-profile evidence" in rendered
    assert '"saved_report_replay": true' in rendered


def test_catalog_offline_missing_report_does_not_fall_back_to_three_sources(
    monkeypatch, tmp_path, capsys
):
    from src.datasets import pipeline

    monkeypatch.setattr("sys.argv", ["pipeline", "--offline", "--output-dir", str(tmp_path)])
    monkeypatch.setattr(
        pipeline, "run_bundle", lambda *a, **k: pytest.fail("Must not silently use reviewed files")
    )
    with pytest.raises(SystemExit) as error:
        pipeline.main()
    assert error.value.code == 2
    assert "Offline catalog mode needs a saved full-profile report" in capsys.readouterr().err


def test_catalog_cli_dispatches_to_existing_full_flow(monkeypatch, tmp_path):
    from src.datasets import pipeline

    calls = []
    monkeypatch.setattr(
        "src.orchestration.dataset_flow.invoke_flow",
        lambda operation, **options: (
            calls.append((operation, options)) or {"counts": {}, "publication": "not_requested"}
        ),
    )
    monkeypatch.setattr(
        "sys.argv", ["pipeline", "--snapshot", str(tmp_path / "input.json"), "--skip-tokens"]
    )
    pipeline.main()
    operation, options = calls[0]
    assert operation.name == "agent-dataset-full-profiles"
    assert options["target"] == "none" and options["use_tokens"] is False
    assert options["snapshot_path"] == str(tmp_path / "input.json")
