"""Discovery coverage, missing metadata and revision-history regressions."""

from types import SimpleNamespace

from src.models.discovery import (
    build_queries,
    collect_catalog,
    model_to_dict,
    revision_key,
    screen_record,
    update_registry,
)

COHORT = {"min_total_parameters_inclusive": 500000000, "max_total_parameters_inclusive": 8000000000}


def model(model_id, sha="abc", count=1000000000):
    return SimpleNamespace(
        id=model_id,
        sha=sha,
        safetensors={"total": count},
        card_data={"license": "apache-2.0", "base_model": "example/base"},
        private=False,
        gated=False,
        downloads=0,
    )


def test_discovery_unions_queries_without_popularity_rejection():
    class API:
        def list_models(self, **params):
            assert params["gated"] is False
            assert "safetensors" in params["expand"]
            assert "full" not in params
            return [model("example/shared"), model("example/" + params["sort"])]

    rows, observations, failures = collect_catalog(
        API(),
        2,
        queries=[
            {"name": "recent", "sort": "last_modified"},
            {"name": "popular", "sort": "downloads"},
        ],
    )
    assert len(rows) == 3
    assert not failures
    shared = next(row for row in rows if row["model_id"] == "example/shared")
    assert shared["discovered_via"] == ["recent", "popular"]
    assert shared["downloads"] == 0
    assert screen_record(shared, COHORT)["status"] == "reported_size_access_match"
    assert all(row["reached_cap"] for row in observations)


def test_missing_size_stays_reviewable_and_names_are_not_used():
    record = model_to_dict(model("example/Agent-7B", count=None))
    record["license_reported"] = None
    result = screen_record(record, COHORT)
    assert result["status"] == "needs_metadata_review"
    assert "M_PARAMETER_COUNT_UNKNOWN" in result["reason_codes"]
    assert record["evaluation_status"] == "needs_review"


def test_oversized_model_and_missing_access_are_distinct():
    assert (
        screen_record(model_to_dict(model("example/large", count=30000000000)), COHORT)["status"]
        == "outside_initial_cohort"
    )
    record = model_to_dict(model("example/small"))
    record["gated"] = None
    assert "M_ACCESS_PENDING" in screen_record(record, COHORT)["reason_codes"]


def test_query_failure_preserves_successes_and_is_not_a_complete_search():
    class API:
        def list_models(self, **params):
            if params["sort"] == "likes":
                raise RuntimeError("temporary failure")
            return [model("example/valid")]

    records, observations, failures = collect_catalog(
        API(), queries=[{"name": "ok", "sort": "downloads"}, {"name": "bad", "sort": "likes"}]
    )
    assert len(records) == 1
    assert len(failures) == 1
    assert observations[1]["error"]["error_type"] == "RuntimeError"


def test_registry_preserves_revisions_and_does_not_add_repeat_observations():
    old = dict(
        model_id="example/model", sha="old", discovered_at="first", discovered_via=["recent"]
    )
    current = dict(
        model_id="example/model", sha="new", discovered_at="second", discovered_via=["popular"]
    )
    merged, new = update_registry([current], [old])
    assert {revision_key(row) for row in merged} == {
        ("example/model", "old"),
        ("example/model", "new"),
    }
    assert new == [current]
    again, new_again = update_registry([current], merged)
    assert len(again) == 2
    assert not new_again


def test_queries_cover_size_strata_and_unknown_size_discovery():
    queries = build_queries()
    assert len({q.get("num_parameters") for q in queries if q.get("num_parameters")}) == 3
    assert any(q.get("search") == "tool" and "num_parameters" not in q for q in queries)
    assert any(q["sort"] == "last_modified" and "num_parameters" not in q for q in queries)


def test_partial_run_keeps_last_complete_catalog(tmp_path, monkeypatch):
    import json
    import sys

    import pytest

    from src.models import discovery

    monkeypatch.setattr(discovery, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(discovery, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(discovery, "PROCESSED_DIR", tmp_path / "processed")
    for constant in ["KNOWN_MODELS_PATH", "NEW_MODELS_PATH", "CATALOG_PATH", "SUMMARY_PATH"]:
        path = tmp_path / "processed" / f"{constant}.json"
        discovery.save_json([{"model_id": "example/old", "sha": "old"}], path)
        monkeypatch.setattr(discovery, constant, path)
    policy_path = tmp_path / "policy.json"
    discovery.save_json({"policy_id": "test", "model_cohort": COHORT}, policy_path)
    monkeypatch.setattr(discovery, "POLICY_PATH", policy_path)
    record = {**model_to_dict(model("example/new")), "discovered_via": ["ok"]}
    monkeypatch.setattr(
        discovery,
        "collect_catalog",
        lambda *args, **kwargs: ([record], [], [{"query": "bad", "error_type": "RuntimeError"}]),
    )
    monkeypatch.setattr(sys, "argv", ["discovery"])
    with pytest.raises(SystemExit, match="partial"):
        discovery.main()
    assert json.loads(discovery.CATALOG_PATH.read_text()) == [
        {"model_id": "example/old", "sha": "old"}
    ]
    assert json.loads(discovery.NEW_MODELS_PATH.read_text()) == [
        {"model_id": "example/old", "sha": "old"}
    ]
    assert len(json.loads(discovery.KNOWN_MODELS_PATH.read_text())) == 2
    attempt = json.loads(
        (discovery.PROCESSED_DIR / "hf_model_discovery_attempt_latest.json").read_text()
    )
    assert attempt["status"] == "partial"
