"""Pipeline failure isolation, row accounting, source provenance and DB replay."""

import copy
import hashlib
import json

import pytest
from sqlalchemy import create_engine, event, func, select

from src.datasets.artifacts import ArtifactCache
from src.datasets.pipeline import run_bundle, validate_bundle
from src.datasets.profile_store import initialize, links, persist, profiles, runs
from src.datasets.profiling import embedded_tools, iter_rows, load_gold, normalize_row, profile_file


def task(identifier="test_0"):
    return {
        "id": identifier,
        "question": [[{"role": "user", "content": "Add two and three."}]],
        "function": [
            {
                "name": "add",
                "parameters": {"properties": {"a": {"type": "integer"}}, "required": ["a"]},
            }
        ],
    }


def cache_seed(cache, url, value):
    raw = value if isinstance(value, bytes) else json.dumps(value).encode()
    key = hashlib.sha256(url.encode()).hexdigest()
    digest = hashlib.sha256(raw).hexdigest()
    cache.mkdir(parents=True, exist_ok=True)
    (cache / f"{key}.bin").write_bytes(raw)
    (cache / f"{key}.json").write_text(
        json.dumps(
            {"url": url, "sha256": digest, "bytes": len(raw), "fetched_at": "2026-12-03T00:00:00Z"}
        )
    )
    return digest


def seeded_bundle(tmp_path):
    sha = "a" * 40
    cache = tmp_path / "cache"
    url = f"https://example.test/{sha}/rows.jsonl"
    metadata_url = f"https://example.test/api/{sha}"
    license_url = f"https://example.test/{sha}/LICENSE"
    cache_seed(cache, metadata_url, {"sha": sha, "gated": False})
    proof = cache_seed(cache, license_url, b"Synthetic fixture license evidence")
    cache_seed(cache, url, (json.dumps(task()) + "\n").encode())
    unit = {
        "unit_key": "fixture",
        "adapter": "bfcl",
        "format": "jsonl",
        "url": url,
        "reference_kind": "category_no_call_rule",
    }
    bundle = {
        "bundle_id": "synthetic",
        "tokenizer": {"url": "https://example.test/tokenizer.json"},
        "sources": [
            {
                "source_key": "fixture_source",
                "canonical_id": "fixture",
                "purpose": "evaluation",
                "revision": sha,
                "content_download_allowed": True,
                "metadata_url": metadata_url,
                "license_evidence": {"url": license_url, "sha256": proof, "license": "Apache-2.0"},
                "units": [unit],
            }
        ],
    }
    path = tmp_path / "bundle.json"
    path.write_text(json.dumps(bundle))
    return path, cache, bundle


def test_streamed_array_boundaries_and_jsonl_quarantine(tmp_path):
    values = [{"text": "x" * 70000}, {"text": 'quoted ] , [ \\" text'}]
    path = tmp_path / "array.json"
    path.write_text(json.dumps(values))
    assert [row for _, row, _ in iter_rows(path, "json_array")] == values
    path.write_text('{"id": "good"}\n{bad\n\n{"id":"last"}\n')
    rows = list(iter_rows(path, "jsonl"))
    assert rows[1] == (2, None, "malformed_json")
    assert rows[2][0] == 4


@pytest.mark.parametrize("text", ['[{"x":1},]', '[{"x":1} {"x":2}]', '[{"x":1}', "[{}] junk"])
def test_malformed_array_cannot_pass_as_complete_scan(tmp_path, text):
    path = tmp_path / "array.json"
    path.write_text(text)
    with pytest.raises(ValueError):
        list(iter_rows(path, "json_array"))


def test_validation_counts_bad_rows_duplicate_ids_and_missing_gold(tmp_path):
    path = tmp_path / "rows.jsonl"
    path.write_text(
        "\n".join(
            [json.dumps(task()), json.dumps(task()), json.dumps(task("missing")), "{bad", "{}"]
        )
    )
    spec = {"format": "jsonl", "adapter": "bfcl", "reference_kind": "upstream_gold_alternatives"}
    metrics, _ = profile_file(path, spec, tmp_path / "output", gold={"test_0": [{}]})
    assert metrics["rows_seen"] == 5
    assert metrics["valid_rows"] == 3
    assert metrics["invalid_rows"] == 2
    assert metrics["duplicate_id_rows"] == 1
    assert metrics["duplicate_initial_input_rows"] == 2
    assert metrics["reference_coverage"] == pytest.approx(2 / 3)
    assert metrics["issues"]["missing_gold_id"] == 1
    assert metrics["distributions"]["initial_input_tokens"]["p95"] is None


def test_training_adapters_do_not_execute_embedded_calls():
    tools = 'prefix [{"name":"add", "parameters":{"properties":{}}}] tail'
    row = {
        "system": tools,
        "conversations": [
            {"from": "user", "value": "Request"},
            {"from": "assistant", "value": "[dangerous_call()]"},
        ],
    }
    item = normalize_row(row, "toolace")
    assert item["reference"] and len(item["initial"]) == 1
    assert embedded_tools(tools)[0]["name"] == "add"
    glaive = {"system": tools, "chat": "USER: Request\n\nASSISTANT: response <|endoftext|>\n\n"}
    assert normalize_row(glaive, "glaive")["reference"]


def test_duplicate_gold_and_license_gates_fail(tmp_path):
    gold = tmp_path / "gold.jsonl"
    value = json.dumps({"id": "one", "ground_truth": [{}]})
    gold.write_text(value + "\n" + value)
    with pytest.raises(ValueError, match="Duplicate gold"):
        load_gold(gold)
    _, _, bundle = seeded_bundle(tmp_path)
    bundle["sources"][0]["content_download_allowed"] = False
    with pytest.raises(ValueError, match="license"):
        validate_bundle(bundle)


def test_offline_replay_and_cache_tampering(tmp_path, monkeypatch):
    path, cache, bundle = seeded_bundle(tmp_path)

    def no_network(*args, **kwargs):
        raise AssertionError("Offline run attempted network")

    monkeypatch.setattr("requests.Session.get", no_network)
    first, _ = run_bundle(path, cache, tmp_path / "output", offline=True, skip_tokens=True)
    second, _ = run_bundle(path, cache, tmp_path / "output", offline=True, skip_tokens=True)
    assert first["status"] == "completed"
    assert first["units"][0]["profile_id"] == second["units"][0]["profile_id"]
    url = bundle["sources"][0]["units"][0]["url"]
    key = hashlib.sha256(url.encode()).hexdigest()
    (cache / f"{key}.bin").write_text("tampered")
    with pytest.raises(ValueError, match="hash mismatch"):
        ArtifactCache(cache, offline=True).get(url)


def test_new_schema_and_answer_file_flow_through_storage_and_dashboard_without_source_rules(
    tmp_path, monkeypatch
):
    from src.catalog.coverage import profile_versions
    from src.dashboard.datasets import merge_snapshot

    path, cache, bundle = seeded_bundle(tmp_path)
    source = bundle["sources"][0]
    source["repository"] = "another/publisher-dataset"
    unit = source["units"][0]
    unit["adapter"] = {
        "id_field": "case",
        "require_id": True,
        "messages_field": "turns",
        "messages_format": "list",
        "role_field": "actor",
        "content_field": "text",
        "role_mapping": {"human": "user"},
        "tools_field": "apis",
        "tools_format": "optional_list",
        "reference_mode": "external",
    }
    unit["reference_kind"] = "external_reference"
    unit["reference_file"] = {
        "url": f"https://example.test/{source['revision']}/answers.json",
        "format": "json_array",
        "id_field": "question_id",
        "value_field": "answer",
        "value_type": "string",
    }
    cache_seed(
        cache,
        unit["url"],
        b'{"case":"one","turns":[{"actor":"human","text":"Add two and three."}]}\n',
    )
    cache_seed(cache, unit["reference_file"]["url"], [{"question_id": "one", "answer": "5"}])
    path.write_text(json.dumps(bundle))
    monkeypatch.setattr(
        "requests.Session.get", lambda *a, **k: pytest.fail("offline replay made a request")
    )
    report, _ = run_bundle(path, cache, tmp_path / "output", offline=True, skip_tokens=True)
    assert report["status"] == "completed"
    assert report["units"][0]["metrics"]["reference_coverage"] == 1
    engine = create_engine("sqlite://")
    initialize(engine)
    persist(engine, report)
    with engine.connect() as connection:
        assert (source["repository"], source["revision"]) in profile_versions(connection)
    joined = merge_snapshot({"units": report["units"]}, {"state": "ready", "records": []})
    assert joined["dataset_records"][0]["repository"] == source["repository"]
    engine.dispose()


def test_failed_unit_preserves_successful_profiles_and_report(tmp_path):
    path, cache, bundle = seeded_bundle(tmp_path)
    broken = {
        **bundle["sources"][0]["units"][0],
        "unit_key": "unavailable",
        "url": f"https://example.test/{'a' * 40}/missing",
    }
    bundle["sources"][0]["units"].append(broken)
    path.write_text(json.dumps(bundle))
    report, directory = run_bundle(path, cache, tmp_path / "output", offline=True, skip_tokens=True)
    assert report["status"] == "failed"
    assert report["coverage"]["profiled_units"] == 1
    assert (directory / "report.json").exists()
    assert {row["status"] for row in report["units"]} == {"validated", "error"}


def test_failed_metadata_lists_blocked_units_and_tokenizer_failure_is_reported(tmp_path):
    path, cache, bundle = seeded_bundle(tmp_path)
    url = bundle["sources"][0]["metadata_url"]
    cache_seed(cache, url, {"sha": "b" * 40})
    report, _ = run_bundle(path, cache, tmp_path / "output", offline=True)
    assert report["status"] == "failed"
    assert report["units"][0]["status"] == "error"
    assert "error" in report["tokenizer"]


def test_download_limit_never_promotes_partial_artifact(tmp_path, monkeypatch):
    class Response:
        headers = {}
        status_code = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def raise_for_status(self):
            pass

        def iter_content(self, size):
            yield b"too large"

    cache = ArtifactCache(tmp_path)
    monkeypatch.setattr(cache.session, "get", lambda *args, **kwargs: Response())
    with pytest.raises(ValueError, match="download limit"):
        cache.get("https://example.test/large", max_bytes=2)
    assert not list(tmp_path.iterdir())


def test_profile_database_replay_and_transaction_rollback(tmp_path):
    path, cache, _ = seeded_bundle(tmp_path)
    report, _ = run_bundle(path, cache, tmp_path / "output", offline=True, skip_tokens=True)
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def foreign_keys(connection, record):
        connection.execute("PRAGMA foreign_keys=ON")

    initialize(engine)
    initialize(engine)
    persist(engine, report)
    persist(engine, report)
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(runs)) == 1
        assert connection.scalar(select(func.count()).select_from(profiles)) == 1
        assert connection.scalar(select(func.count()).select_from(links)) == 1
    collision = copy.deepcopy(report)
    collision["run_id"] = "rollback-test"
    collision["units"][0]["metrics"]["valid_rows"] = 999
    with pytest.raises(ValueError, match="collision"):
        persist(engine, collision)
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(runs)) == 1
