"""Declared metadata improves coverage without inheriting counts, terms or approval."""

import gzip
import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.catalog import metadata_evidence
from src.catalog.discovery import entry, model_record
from src.catalog.metadata_evidence import MetadataEvidence, review_report
from src.catalog.model_metadata import enrich_models
from src.catalog.reviews import DatasetReviews, dataset_reviews
from src.dashboard.analytics import build_analysis
from src.dashboard.catalog import model_profile
from src.models.discovery import model_to_dict
from tests.test_dashboard import encoded


def test_gguf_counts_are_declared_totals_not_filename_guesses_or_safetensors_overrides():
    model = SimpleNamespace(id="Team/model-27B", safetensors=None, gguf={"total": 1234567})
    result = model_to_dict(model)
    assert result["parameter_count_reported"] == 1234567
    assert result["parameter_count_source"] == "hub_gguf_total"
    model.safetensors = {"total": 7654321}
    assert model_to_dict(model)["parameter_count_reported"] == 7654321
    assert model_to_dict(model)["parameter_count_source"] == "hub_safetensors_total"
    for total in (True, 0, -1, "27B"):
        model.safetensors = None
        model.gguf = {"total": total}
        assert model_to_dict(model)["parameter_count_reported"] is None


def test_source_count_provenance_survives_weekly_catalog_adapter():
    record = model_to_dict(
        SimpleNamespace(
            id="Team/model", sha="a" * 40, private=False, gated=False, gguf={"total": 1_000_000_000}
        )
    )
    result = model_record(
        record, "test", dict(model_min_parameters=500_000_000, model_max_parameters=8_000_000_000)
    )
    assert result["parameter_count_source"] == "hub_gguf_total"


def test_family_evidence_never_transfers_size_license_or_metadata_to_other_pins():
    old = entry(
        "model",
        "test/parent",
        "a" * 40,
        origin="test",
        family_group="Qwen",
        parameter_count_reported=2_000_000_000,
        license_reported="apache-2.0",
    )
    child = entry("model", "test/child", "b" * 40, origin="test", declared_parents=["test/parent"])
    rows = enrich_models([old, child])
    assert rows[1]["family_group"] == "Qwen"
    assert not rows[1].get("parameter_count_reported") and not rows[1].get("license_reported")
    newest = {**child, "revision": "f" * 40, "declared_parents": []}
    assert not enrich_models([old, child, newest])[-1].get("family_group")


def test_conflicting_parent_versions_are_not_resolved_by_iteration_order():
    rows = [
        entry("model", "test/parent", "a" * 40, origin="test", family_group="Qwen"),
        entry("model", "test/parent", "b" * 40, origin="test", family_group="Llama"),
        entry("model", "test/child", "c" * 40, origin="test", declared_parents=["test/parent"]),
    ]
    assert not enrich_models(rows)[-1].get("family_group")
    assert not enrich_models([rows[1], rows[0], rows[2]])[-1].get("family_group")


def test_collector_reuses_cached_evidence_and_falls_back_to_bounded_access_fields(
    tmp_path, monkeypatch
):
    calls = []

    class Session:
        headers = {}

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def mount(self, *_):
            pass

    def get(_session, url, params=None):
        calls.append((url, params))
        if params and "siblings" in params["expand"]:
            return {"status": "too_large", "url": url, "http_status": 200}
        if params:
            return {
                "status": "available",
                "url": url,
                "http_status": 200,
                "text": json.dumps({"sha": "a" * 40, "gated": "manual", "private": False}),
            }
        return {"status": "absent", "url": url, "http_status": 404}

    monkeypatch.setattr(metadata_evidence.requests, "Session", Session)
    monkeypatch.setattr(metadata_evidence, "get_document", get)
    monkeypatch.setattr(metadata_evidence.time, "sleep", lambda *_: None)
    row = dict(kind="dataset", repository="Team/data", revision="a" * 40)
    collector = MetadataEvidence(tmp_path)
    result = collector.collect_one(row)
    assert result["documents"]["metadata"]["json"]["gated"] == "manual"
    assert result["documents"]["inventory_attempt"]["status"] == "too_large"
    count = len(calls)
    assert collector.collect_one(row) == result and len(calls) == count
    assert all(not u.endswith((".safetensors", ".bin", ".gguf")) for u, _ in calls)


def test_access_and_documentation_reviews_cannot_claim_wrong_revision_or_approval():
    review = deepcopy(next(r for r in dataset_reviews().records.values() if r.get("access_review")))
    review["access_review"]["url"] = (
        "https://huggingface.co/api/datasets/Team/data/revision/" + "f" * 40
    )
    with pytest.raises(ValueError, match="access review"):
        DatasetReviews(dict(schema="dataset-documentation-reviews-v1", records=[review]))
    review["access_review"].pop("url")
    with pytest.raises(ValueError, match="access review"):
        DatasetReviews(dict(schema="dataset-documentation-reviews-v1", records=[review]))


def test_review_cohort_reports_remaining_unknowns_preserves_scored_evidence_and_renders_notes():
    snapshot = json.loads(
        gzip.decompress(Path("tests/fixtures/dashboard_reviewed_2026_12_07.json.gz").read_bytes())
    )
    catalog = snapshot["sections"]["catalog"]["value"]
    before = deepcopy(catalog)
    enriched = {**catalog, "records": enrich_models(catalog["records"])}
    assert build_analysis(enriched) == build_analysis(catalog)
    assert catalog == before
    report = review_report(snapshot)
    assert report["models"] == dict(
        versions=548, family_missing=67, parameters_missing=82, license_missing=53
    )
    assert report["datasets"]["capabilities_pending"] == 10
    assert report["datasets"]["decisions"]["needs_documentation"] == 13
    assert report["datasets"]["access_clarification"] == dict(gated=15, anonymous_unavailable=7)
    text = encoded(
        model_profile(
            enriched, next(row["entry_id"] for row in enriched["records"] if row["kind"] == "model")
        )
    )
    assert "Metadata review" not in text and "licenses" not in report["models"]
    assert catalog == before
