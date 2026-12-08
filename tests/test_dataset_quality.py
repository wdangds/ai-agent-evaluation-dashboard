"""Whole-file audit correctness, boundary evidence, and failure-safe reuse."""

import json
import time
from copy import deepcopy

import ijson
import pytest

from src.datasets.quality import CONFIG, QualityAudit, QualityIndex, analysis_key, document
from src.datasets.quality_checks import file_split, inspect_row
from src.evaluation.execution_bundle import digest, sha256


def tool():
    return {
        "name": "add",
        "parameters": {
            "type": "object",
            "properties": {"a": {"type": "integer"}},
            "required": ["a"],
            "additionalProperties": False,
        },
    }


def test_structural_checks_preserve_reference_limits_and_representations():
    row = {
        "messages": [
            {"role": "user", "content": "Add one"},
            {
                "role": "assistant",
                "tool_calls": [{"function": {"name": "add", "arguments": '{"a": 1}'}}],
            },
        ],
        "tools": [{"type": "function", "function": tool()}],
    }
    initial, context, counts, issues = inspect_row(row)
    assert initial == ["Add one"] and context
    assert counts["reference_argument_checked_calls"] == 1 and not issues
    bad = deepcopy(row)
    bad["messages"][1]["tool_calls"][0]["function"]["arguments"] = '{"a": "one"}'
    assert inspect_row(bad)[3]["reference_arguments_fail_schema"] == 1
    bad["messages"][1]["tool_calls"][0]["function"]["name"] = "invented"
    assert inspect_row(bad)[3]["reference_tool_not_offered"] == 1
    answer = inspect_row({"question": "What is one plus one?", "answer": "two"})
    assert answer[2]["reference_present_rows"] == 1
    assert answer[2]["reference_format_unsupported_rows"] == 1
    assert not answer[2]["call_reference_checked_rows"]


def test_schema_refs_are_unmeasured_and_request_contexts_are_distinct():
    remote = {"name": "add", "parameters": {"$ref": "https://invalid.example/schema.json"}}
    request, _, counts, issues = inspect_row(
        {"query": "Add one", "tools": [remote], "calls": [{"name": "add", "arguments": {"a": 1}}]}
    )
    assert request == ["Add one"]
    assert issues["schema_reference_unsupported"] == 1
    assert counts["reference_argument_check_unavailable_calls"] == 1
    native = inspect_row(
        {
            "query": "Native schema",
            "tools": [{"name": "native", "parameters": {"type": "dict", "properties": {}}}],
        }
    )
    assert native[3]["parameter_schema_dialect_unsupported"] == 1
    assert not native[3]["invalid_parameter_schema"]
    assert (
        inspect_row({"prompt": "Add one", "tools": []})[1]
        != inspect_row({"prompt": "Add one", "tools": [tool()]})[1]
    )
    assert file_split("data/test-00000.parquet", []) == ("test", "filename_inferred")
    assert file_split("data.json", [{"split": "train"}]) == ("train", "single_declared_split")
    assert file_split("data.json", [{"split": "train"}, {"split": "test"}]) == (
        "unknown",
        "not_established",
    )


def parser_policy():
    rules = document(CONFIG.parent / "dataset_full_profiles.json")
    return {**rules, **document(CONFIG)}


def test_late_parse_failure_rolls_back_inputs_and_near_index(tmp_path):
    index = QualityIndex(tmp_path / "index.sqlite", document(CONFIG))
    path = tmp_path / "data"
    path.write_text('[{"query":"valid initial question"}, {"query":"second question"}] trailing')
    try:
        with pytest.raises(ijson.JSONError):
            index.scan(path, "data.json", "content", parser_policy(), time.monotonic() + 30)
        for table in ("records", "inputs", "requests", "features", "near_pairs", "contents"):
            assert index.db.execute("SELECT count(*) FROM " + table).fetchone()[0] == 0
    finally:
        index.close()


def test_complete_packed_splits_keep_all_rows_and_report_near_pair_once(tmp_path):
    index = QualityIndex(tmp_path / "index.sqlite", document(CONFIG))
    path = tmp_path / "data"
    request = " ".join(f"word{i}" for i in range(100))
    modified = request.replace("word50", "replaced")
    path.write_text(
        json.dumps(
            {"train": [{"query": request}] * 513, "test": [{"query": request}, {"query": modified}]}
        )
    )
    try:
        result = index.scan(path, "data.json", "content", parser_policy(), time.monotonic() + 30)
        assert result["rows_scanned"] == 515
        assert result["counts"]["recognized_request_rows"] == 515
        assert index.db.execute("SELECT count(*) FROM inputs").fetchone()[0] == 3
        assert {r[0] for r in index.db.execute("SELECT DISTINCT split FROM inputs")} == {
            "train",
            "test",
        }
        assert index.db.execute("SELECT count(*) FROM near_pairs").fetchone()[0] == 1
        # A cached content replay does not regenerate request pairs or change counts.
        assert (
            index.scan(path, "data.json", "content", parser_policy(), time.monotonic() + 30)
            == result
        )
    finally:
        index.close()


def audit_inputs(tmp_path):
    local = tmp_path / "cache"
    local.mkdir()
    request = " ".join(f"word{i}" for i in range(100))
    data = {
        "train": [{"query": request}],
        "test": [{"query": request}, {"query": request.replace("word50", "replaced")}],
    }
    path = local / "content.bin"
    path.write_text(json.dumps(data))
    rows, records = [], []
    for repo in ("test/a", "test/b"):
        row = {"kind": "dataset", "repository": repo, "revision": "a" * 40, "access": "public"}
        row["entry_id"] = digest({k: row[k] for k in ("kind", "repository", "revision")})
        rows.append(row)
        manifest = [{"path": "data.json", "size_bytes": path.stat().st_size, "blob_id": "blob"}]
        records.append(
            {
                "entry_id": row["entry_id"],
                "repository": repo,
                "revision": row["revision"],
                "status": "full_profiled",
                "coverage": "all_rows_all_supported_manifest_files",
                "complete_scan": True,
                "tree_complete": True,
                "manifest": manifest,
                "manifest_file_count": 1,
                "manifest_sha256": digest(manifest),
                "files": [
                    {
                        **manifest[0],
                        "status": "scanned",
                        "entire_file_scanned": True,
                        "downloaded_bytes": path.stat().st_size,
                        "sha256": sha256(path),
                        "rows_scanned": 3,
                    }
                ],
                "metrics": {"rows_scanned": 3},
                "profile_id": digest(repo),
            }
        )
    payload = {
        "schema": "agent-dataset-previews-v1",
        "status": "complete",
        "run_id": "test",
        "records": records,
        "expected_entry_ids": [r["entry_id"] for r in rows],
        "policy": {"profiling_mode": "full"},
        "counts": {"full_profiled": 2},
    }
    payload["report_sha256"] = digest(payload)
    snapshot = {"state": "ready", "run_id": "test", "records": rows}
    return snapshot, payload, local


def test_audit_mirrors_exact_context_split_and_near_counts_without_raw_outputs(tmp_path):
    snapshot, profiles, cache = audit_inputs(tmp_path)
    audit = QualityAudit(snapshot, profiles, document(CONFIG), tmp_path / "audit")
    try:
        report = document(audit.run(local=[cache], offline=True))
        assert report["summary"]["dataset_statuses"] == {"complete": 2}
        assert report["summary"]["byte_mirror_groups"] == 1
        assert report["exact_overlaps"][0]["shared_unique_requests"] == 2
        assert report["exact_overlaps"][0]["shared_unique_request_tool_contexts"] == 2
        assert report["summary"]["split_overlap_pairs"] == 2
        assert report["summary"]["near_split_pairs"] == 2
        assert report["near_overlaps"][0]["verified_near_request_pairs"] == 1
        assert report["requested_content_bytes"] == 0
        assert "word50" not in json.dumps(report)
        assert "word50".encode() not in audit.index.path.read_bytes()
        assert (
            digest({k: v for k, v in report.items() if k != "report_sha256"})
            == report["report_sha256"]
        )
    finally:
        audit.index.close()


def test_resource_deferrals_and_unrecognized_inputs_do_not_become_zero_quality(tmp_path):
    snapshot, profiles, cache = audit_inputs(tmp_path)
    policy = {**document(CONFIG), "max_bytes_per_file": 1}
    audit = QualityAudit(snapshot, profiles, policy, tmp_path / "audit")
    try:
        report = document(audit.run(local=[cache], offline=True))
        assert report["summary"]["audited_files"] == 0
        assert all(d["unavailable_reasons"] == {"file_size_limit": 1} for d in report["datasets"])
        assert report["exact_overlaps"] == []
        assert all(d["audit_status"] == "not_measured" for d in report["datasets"])
        assert inspect_row({"unrelated": "artifact"})[2]["input_unrecognized_rows"] == 1
    finally:
        audit.index.close()


def test_quality_publication_is_compact_idempotent_and_exact_version_bound(tmp_path):
    from sqlalchemy import create_engine, func, select

    from src.dashboard.datasets import merge_snapshot
    from src.dashboard.repository import read_version
    from src.datasets import quality_store

    snapshot, profiles, cache = audit_inputs(tmp_path)
    audit = QualityAudit(snapshot, profiles, document(CONFIG), tmp_path / "audit")
    try:
        path = audit.run(local=[cache], offline=True)
        report = document(path)
    finally:
        audit.index.close()
    display = quality_store.compact(report)
    assert "files" not in display and "byte_mirrors" not in display
    engine = create_engine("sqlite://")
    quality_store.initialize(engine)
    initial = read_version(engine)
    quality_store.persist(engine, report)
    quality_store.persist(engine, report)
    assert read_version(engine) != initial
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(quality_store.runs)) == 1
        assert quality_store.read_snapshot(connection) == display
    changed = deepcopy(report)
    changed["observed_at"] = "different"
    changed["report_sha256"] = digest({k: v for k, v in changed.items() if k != "report_sha256"})
    with pytest.raises(ValueError, match="replace"):
        quality_store.persist(engine, changed)
    newer = {**snapshot["records"][0], "revision": "b" * 40}
    newer["entry_id"] = digest({k: newer[k] for k in ("kind", "repository", "revision")})
    merged = merge_snapshot(
        {"state": "ready", "units": []},
        {**snapshot, "records": [*snapshot["records"], newer], "dataset_quality": display},
    )
    rows = {r["entry_id"]: r for r in merged["dataset_records"]}
    assert (
        rows[snapshot["records"][0]["entry_id"]]["quality_audit"]["exact_counterpart_versions"] == 1
    )
    assert "quality_audit" not in rows[newer["entry_id"]]
    from plotly.utils import PlotlyJSONEncoder

    from src.dashboard.profiles import explorer_units
    from src.dashboard.views import profile_details
    from src.datasets.reporting import DatasetReport

    unit = next(
        u
        for u in explorer_units(merged)
        if u["catalog_entry_id"] == snapshot["records"][0]["entry_id"]
    )
    page = json.dumps(profile_details(merged, unit["unit_key"]), cls=PlotlyJSONEncoder)
    assert "Dataset quality checks" in page
    assert "Other versions with byte-identical files" in page
    database_report = DatasetReport(merged)
    assert database_report.summary["broader_quality"] == display
    assert b"Broader CPU audit" in database_report.files()["DATASET_PROFILE_REPORT.md"]


def test_weekly_quality_flow_and_saved_publication_do_not_require_gpu_or_rescan(
    tmp_path, monkeypatch
):
    import yaml

    from src.config import PROJECT_ROOT
    from src.orchestration import profiles as flows

    snapshot, profiles, cache = audit_inputs(tmp_path)
    audit = QualityAudit(snapshot, profiles, document(CONFIG), tmp_path / "audit")
    try:
        path = audit.run(local=[cache], offline=True)
    finally:
        audit.index.close()

    def no_scan(*args, **kwargs):
        raise AssertionError("A saved publication must not rescan sources")

    monkeypatch.setattr(flows, "audit_quality", no_scan)
    result = flows.quality_flow.fn(target="none", report_path=str(path))
    assert result["publication"] == "not_requested"
    workflow = yaml.safe_load((PROJECT_ROOT / ".github/workflows/dataset-profiles.yml").read_text())
    job = workflow["jobs"]["dataset-quality"]
    assert job["needs"] == ["dataset-previews"]
    assert "dataset-quality" in workflow["jobs"]["dataset-report"]["needs"]
    assert "report_only" in job["if"]
    for name in ("profile-bundle", "model-evidence", "discovery-catalog"):
        assert "inputs.audit_only != true" in workflow["jobs"][name]["if"]
    profiles_job = workflow["jobs"]["dataset-previews"]
    assert "steps.reuse.outputs.run_id" in profiles_job["outputs"]["profiles_run"]
    download = next(
        step
        for step in job["steps"]
        if step.get("uses", "").startswith("actions/download-artifact")
    )
    assert download["with"]["run-id"] == "${{ needs.dataset-previews.outputs.profiles_run }}"
    command = next(
        s["run"]
        for s in job["steps"]
        if "python -m src.orchestration.profiles quality" in s.get("run", "")
    )
    assert "--profiles" in command and "--target" in command


def test_split_near_analysis_uses_sparse_pairs_under_a_bounded_sql_work_budget(tmp_path):
    snapshot, profiles, _ = audit_inputs(tmp_path)
    audit = QualityAudit(snapshot, profiles, document(CONFIG), tmp_path / "audit")
    try:
        content = analysis_key(audit.files[0])
        result = {
            "counts": {"rows": 2000, "recognized_request_rows": 2000},
            "issues": {},
            "parse_errors": 0,
            "rows_scanned": 2000,
        }
        audit.index.db.execute("INSERT INTO contents VALUES (?,?)", (content, json.dumps(result)))
        hashes = [digest(str(i)) for i in range(2000)]
        audit.index.db.executemany(
            "INSERT INTO inputs VALUES (?,?,?,?)",
            [(content, h, h, "train" if i < 1000 else "test") for i, h in enumerate(hashes)],
        )
        a, b = sorted((hashes[0], hashes[1000]))
        audit.index.db.execute("INSERT INTO near_pairs VALUES (?,?,?)", (a, b, 0.9))
        audit.index.db.commit()
        steps = [0]

        def budget():
            steps[0] += 1
            return int(steps[0] > 5000)

        audit.index.db.set_progress_handler(budget, 1000)
        report = audit.report()
        assert len(report["near_split_overlaps"]) == 2
        assert all(r["verified_near_request_pairs"] == 1 for r in report["near_split_overlaps"])
    finally:
        audit.index.close()


def test_newly_observed_pinned_file_receipts_avoid_repeated_downloads(tmp_path, monkeypatch):
    from src.datasets import quality

    snapshot, profiles, cache = audit_inputs(tmp_path)
    content = (cache / "content.bin").read_bytes()
    for row in profiles["records"]:
        row.update(status="deferred", complete_scan=False)
        row["files"][0].pop("sha256")
    profiles["counts"] = {"deferred": 2}
    profiles["report_sha256"] = digest({k: v for k, v in profiles.items() if k != "report_sha256"})
    calls = []

    def fetch(url, size, path, budget, deadline, **kwargs):
        calls.append(url)
        budget.claim(size)
        path.write_bytes(content)
        return {"sha256": sha256(path), "downloaded_bytes": size}

    monkeypatch.setattr(quality, "download", fetch)
    output = tmp_path / "audit"
    first = QualityAudit(snapshot, profiles, document(CONFIG), output)
    try:
        report = document(first.run())
        assert len(calls) == 2
    finally:
        first.index.close()
    second = QualityAudit(snapshot, profiles, document(CONFIG), output)
    try:
        replay = document(second.run(offline=True))
        assert replay["summary"] == report["summary"]
        assert replay["requested_content_bytes"] == 0
        assert len(calls) == 2
    finally:
        second.index.close()


def test_general_checks_include_outside_scope_sources_and_keep_access_reviews(tmp_path):
    snapshot, profiles, cache = audit_inputs(tmp_path)
    audit = QualityAudit(snapshot, profiles, document(CONFIG), tmp_path / "audit")
    audit.reviews = {row["entry_id"]: {"decision": "out_of_scope"} for row in snapshot["records"]}
    try:
        report = document(audit.run(local=[cache], offline=True))
        assert all(row["audit_status"] == "complete" for row in report["datasets"])
        for row in report["datasets"]:
            assert row["checks"]["duplicates"]["checked_rows"] == 3
            assert row["checks"]["duplicates"]["finding_rows"] == 1
            assert row["checks"]["tools"]["status"] == "not_applicable"
            assert row["checks"]["references"]["status"] == "not_applicable"
    finally:
        audit.index.close()
    restricted = QualityAudit(snapshot, profiles, document(CONFIG), tmp_path / "restricted")
    restricted.reviews = {
        row["entry_id"]: {"decision": "access_deferred"} for row in snapshot["records"]
    }
    try:
        report = document(restricted.run(local=[cache], offline=True))
        assert all(row["audit_status"] == "not_measured" for row in report["datasets"])
        assert all(
            row["unavailable_reasons"] == {"access_restriction": 1} for row in report["datasets"]
        )
    finally:
        restricted.index.close()


def test_non_agent_records_are_checked_and_raw_values_are_not_retained(tmp_path):
    from src.datasets.measurements import audit_checks

    path = tmp_path / "data.json"
    path.write_text(json.dumps([{"score": 17}, {"score": 17}, {"score": 23}]))
    index = QualityIndex(tmp_path / "index.sqlite", document(CONFIG))
    try:
        result = index.scan(path, "data.json", "non-agent", parser_policy(), time.monotonic() + 30)
        assert result["counts"]["duplicate_record_rows"] == 1
        assert result["counts"]["input_unrecognized_rows"] == 3
        checks = audit_checks(result)
        assert checks["records"]["status"] == checks["duplicates"]["status"] == "checked"
        assert checks["tools"]["status"] == checks["references"]["status"] == "not_applicable"
        assert index.db.execute("SELECT count(*) FROM records").fetchone()[0] == 2
        assert index.db.execute("SELECT count(*) FROM inputs").fetchone()[0] == 0
    finally:
        index.close()


def test_capacity_increases_reuse_completed_content_but_method_changes_do_not(
    tmp_path, monkeypatch
):
    from src.datasets.quality import signature

    snapshot, profiles, cache = audit_inputs(tmp_path)
    policy = document(CONFIG)
    audit = QualityAudit(snapshot, profiles, policy, tmp_path / "audit")
    try:
        first = document(audit.run(local=[cache], offline=True))
    finally:
        audit.index.close()
    larger = {
        **policy,
        "max_bytes_per_run": policy["max_bytes_per_run"] * 2,
        "max_seconds_per_run": policy["max_seconds_per_run"] * 2,
        "max_seconds_per_dataset": policy["max_seconds_per_dataset"] * 2,
    }
    assert signature(larger) == signature(policy)
    assert signature({**policy, "near_jaccard_threshold": 0.9}) != signature(policy)

    def no_scan(*args, **kwargs):
        raise AssertionError("Completed files must not be rescanned after a capacity increase")

    monkeypatch.setattr(QualityIndex, "scan", no_scan)
    replay = QualityAudit(snapshot, profiles, larger, tmp_path / "audit")
    try:
        second = document(replay.run(offline=True))
        assert second["summary"] == first["summary"]
        assert second["requested_content_bytes"] == 0
    finally:
        replay.index.close()


def test_scheduler_shares_turns_and_prioritizes_unvisited_datasets(tmp_path):
    snapshot, profiles, _ = audit_inputs(tmp_path)
    audit = QualityAudit(snapshot, profiles, document(CONFIG), tmp_path / "audit")
    first, second = audit.files
    audit.files = [
        *[{**first, "path": f"part-{i}.json"} for i in range(20)],
        second,
    ]
    try:
        pending = list(audit.pending_files({}))
        # A twenty-file repository cannot consume its entire queue first.
        assert {row["entry_id"] for row in pending[:2]} == {first["entry_id"], second["entry_id"]}
        assert pending[0]["entry_id"] == second["entry_id"]
        audit.last_attempted[second["entry_id"]] = 1
        assert next(audit.pending_files({}))["entry_id"] == first["entry_id"]
    finally:
        audit.index.close()


def test_dataset_time_allowance_defers_large_queues_and_persists_visit_order(tmp_path, monkeypatch):
    from src.datasets import quality

    snapshot, profiles, cache = audit_inputs(tmp_path)
    policy = {**document(CONFIG), "max_seconds_per_dataset": 3}
    output = tmp_path / "audit"
    audit = QualityAudit(snapshot, profiles, policy, output)
    first, second = audit.files
    files = []
    for i in range(3):
        path = cache / f"part-{i}.bin"
        path.write_text(json.dumps([{"query": f"Request {i}"}]))
        files.append(
            {
                **first,
                "path": f"part-{i}.json",
                "sha256": sha256(path),
                "size_bytes": path.stat().st_size,
            }
        )
    audit.files = [*files, second]
    clock = [0]
    scan = QualityIndex.scan

    def timed_scan(*args, **kwargs):
        result = scan(*args, **kwargs)
        clock[0] += 3
        return result

    monkeypatch.setattr(quality.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(QualityIndex, "scan", timed_scan)
    try:
        report = document(audit.run(local=[cache], offline=True))
        rows = {row["entry_id"]: row for row in report["datasets"]}
        assert rows[second["entry_id"]]["audit_status"] == "complete"
        assert rows[first["entry_id"]]["audited_files"] == 1
        assert rows[first["entry_id"]]["unavailable_reasons"] == {"dataset_time_limit": 2}
    finally:
        audit.index.close()
    resumed = QualityAudit(snapshot, profiles, policy, output)
    try:
        assert set(resumed.last_attempted) == {first["entry_id"], second["entry_id"]}
    finally:
        resumed.index.close()


def test_historical_scope_survives_a_new_incomplete_method_without_revision_transfer(tmp_path):
    from sqlalchemy import create_engine, select

    from src.dashboard.quality_views import audit_figure
    from src.datasets import quality_store

    snapshot, profiles, cache = audit_inputs(tmp_path)
    audit = QualityAudit(snapshot, profiles, document(CONFIG), tmp_path / "audit")
    try:
        first = document(audit.run(local=[cache], offline=True))
    finally:
        audit.index.close()
    second = deepcopy(first)
    second.update(run_id=first["run_id"] + "z", signature="new-method")
    for row in second["datasets"]:
        row.update(
            audit_status="not_measured",
            audited_files=0,
            counts={},
            issues={},
            checks={},
            complete_supported_manifest_audit=False,
        )
    newer = second["datasets"][1]
    old_id = newer["entry_id"]
    newer["revision"] = "b" * 40
    newer["entry_id"] = digest(
        {"kind": "dataset", **{key: newer[key] for key in ("repository", "revision")}}
    )
    for file in second["files"]:
        if file["entry_id"] == old_id:
            file["entry_id"] = newer["entry_id"]
    for key in (
        "byte_mirrors",
        "exact_overlaps",
        "near_overlaps",
        "split_overlaps",
        "near_split_overlaps",
    ):
        second[key] = []
    second["summary"].update(audited_files=0, dataset_statuses={"not_measured": 2})
    second["report_sha256"] = digest({k: v for k, v in second.items() if k != "report_sha256"})
    engine = create_engine("sqlite://")
    quality_store.initialize(engine)
    quality_store.persist(engine, first)
    quality_store.persist(engine, second)
    quality_store.persist(engine, second)
    with engine.connect() as connection:
        display = quality_store.read_snapshot(connection)
        original = connection.scalar(
            select(quality_store.runs.c.display).where(
                quality_store.runs.c.run_id == first["run_id"]
            )
        )
    rows = display["records"]
    assert all(row["audit_status"] == "not_measured" for row in rows)
    assert rows[0]["prior_audit"]["audit_status"] == "complete"
    assert rows[0]["prior_audit"]["method_signature"] == first["signature"]
    assert rows[0]["prior_audit"]["run_id"] == first["run_id"]
    assert "prior_audit" not in rows[1]
    assert all("prior_audit" not in row for row in original["records"])
    assert display["summary"]["prior_scope_statuses"] == {"complete": 1, "not_measured": 1}
    plot = audit_figure([{"quality_audit": row} for row in rows])
    assert list(plot.data[0].y) == ["Latest audit", "Earlier scopes"]
    assert list(plot.data[0].x) == [0, 1]


def test_tool_wrappers_and_unavailable_calls_do_not_hide_later_or_earlier_limits():
    from src.datasets.measurements import audit_checks, audit_finding_groups

    single = {
        "query": "Add one",
        "tools": tool(),
        "calls": [{"name": "add", "arguments": {"a": 1}}],
    }
    assert inspect_row(single)[2]["call_reference_fully_checked_rows"] == 1
    single["tools"] = {"functions": [tool()]}
    assert inspect_row(single)[2]["call_reference_fully_checked_rows"] == 1
    remote = {"name": "remote", "parameters": {"$ref": "https://invalid.example/schema"}}
    _, _, counts, issues = inspect_row(
        {
            "query": "Two tools",
            "tools": [remote, tool()],
            "calls": [{"name": "remote", "arguments": {}}, {"name": "add", "arguments": {"a": 1}}],
        }
    )
    checks = audit_checks({"counts": counts, "issues": issues})
    assert checks["tools"]["status"] == checks["references"]["status"] == "unavailable"
    groups = audit_finding_groups({"counts": counts, "issues": issues})
    assert groups["Unsupported checks"]["schema_reference_unsupported"] == 1
    assert not groups["Data findings"]
    bad = {**single, "calls": [{"name": "add", "arguments": {"a": "one"}}]}
    _, _, counts, issues = inspect_row(bad)
    check = audit_checks({"counts": counts})["references"]
    assert check["status"] == "checked" and check["finding_rows"] == 1
    assert (
        audit_finding_groups({"issues": issues})["Data findings"]["reference_arguments_fail_schema"]
        == 1
    )


def test_parquet_native_values_support_general_record_checks(tmp_path):
    from datetime import date

    import pyarrow as pa
    import pyarrow.parquet as pq

    path = tmp_path / "data.parquet"
    pq.write_table(pa.Table.from_pylist([{"date": date(2026, 12, 8), "bytes": b"data"}] * 2), path)
    index = QualityIndex(tmp_path / "index.sqlite", document(CONFIG))
    try:
        result = index.scan(path, "data.parquet", "typed", parser_policy(), time.monotonic() + 30)
        assert result["rows_scanned"] == 2
        assert result["counts"]["duplicate_record_rows"] == 1
    finally:
        index.close()


def test_mixed_reference_formats_remain_partial_even_if_one_call_parses():
    from src.datasets.measurements import audit_checks

    _, _, counts, issues = inspect_row(
        {
            "query": "Add one",
            "tools": [tool()],
            "calls": [{"name": "add", "arguments": {"a": 1}}],
            "answer": "add(a=1)",
        }
    )
    assert counts["reference_argument_checked_calls"] == 1
    assert counts["reference_format_unsupported_rows"] == 1
    assert not issues
    assert audit_checks({"counts": counts})["references"]["status"] == "unavailable"
