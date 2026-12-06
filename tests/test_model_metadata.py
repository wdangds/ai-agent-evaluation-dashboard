"""Metadata fills are exact-version, provenance-bound and separate from results."""

from copy import deepcopy

import pytest

from src.app import create_app
from src.catalog.dataset_metadata import dataset_metadata
from src.catalog.discovery import curated_entries, entry
from src.catalog.model_metadata import ModelMetadata, enrich_models, model_metadata
from src.dashboard.analytics import build_analysis
from src.dashboard.datasets import dataset_profile, merge_snapshot
from tests.test_dashboard import encoded, post_callback
from tests.test_dataset_reviews import shipped_snapshot


def test_model_metadata_cannot_transfer_to_a_new_revision_or_override_scores():
    review = next(r for r in model_metadata().records.values() if r.get("family_group"))
    row = entry("model", review["model_id"], review["revision"], origin="test", accuracy=0.25)
    before = deepcopy(row)
    filled = model_metadata().fill(row)
    assert filled["family_group"] == review["family_group"]
    assert filled["accuracy"] == 0.25 and row == before
    new = {**row, "revision": "f" * 40}
    assert "metadata_review" not in model_metadata().fill(new)
    bad = {**review, "evaluation_status": "evaluated"}
    with pytest.raises(ValueError, match="Invalid model metadata"):
        ModelMetadata({"schema": "model-metadata-reviews-v1", "records": [bad]})


def test_model_family_uses_declared_parents_not_architecture_or_checkpoint_names():
    rows = [
        entry(
            "model", "test/fine-tune", "a" * 40, origin="test", declared_parents=["Qwen/Qwen3-1B"]
        ),
        entry("model", "test/fine-tune", "b" * 40, origin="test"),
        entry("model", "test/Llama-sounding", "c" * 40, origin="test", architecture="llama"),
    ]
    enriched = enrich_models(rows)
    assert enriched[0]["family_group"] == "Qwen"
    assert not enriched[1].get("family_group")
    assert not enriched[2].get("family_group")


def test_enrichment_preserves_existing_scores_and_curated_model_declarations():
    _, catalog = shipped_snapshot()
    before = deepcopy(catalog)
    filled = {**catalog, "records": enrich_models(catalog["records"])}
    assert build_analysis(filled) == build_analysis(catalog)
    assert catalog == before


def test_configured_dataset_profiles_do_not_require_imported_results():
    snapshot, catalog = shipped_snapshot()
    selected = next(r for r in curated_entries() if r["repository"] == "nvidia/When2Call")
    merged = merge_snapshot(snapshot, catalog)
    row = next(r for r in merged["dataset_records"] if r["entry_id"] == selected["entry_id"])
    text = encoded(dataset_profile(merged, row["entry_id"]))
    assert "3,652" in text and "response-choice" in text
    assert row["completed_counterparts"] == 0
    assert row["structure_status"] == "Metadata only · unverified"


def test_observed_columns_do_not_become_publisher_declarations():
    snapshot, catalog = shipped_snapshot()
    merged = merge_snapshot(snapshot, catalog)
    row = next(
        r
        for r in merged["dataset_records"]
        if not r.get("fields_reported")
        and (r.get("content_preview", {}).get("metrics") or {}).get("columns")
    )
    before = deepcopy(row)
    text = encoded(dataset_profile(merged, row["entry_id"]))
    assert "Observed columns (profiled files)" in text
    assert "not publisher declarations or schema approval" in text
    assert row == before


def test_published_pipeline_status_handles_missing_evidence_without_false_zeroes():
    app = create_app()
    response = post_callback(app, "snapshot", [{}, {}])
    text = response["pipeline-publication-status"]["children"]
    assert "Unknown" in text and "outcomes are unavailable" in text
    assert "0 failed" not in text


def test_publisher_config_split_names_do_not_invent_counts():
    from types import SimpleNamespace

    result = dataset_metadata(
        SimpleNamespace(
            card_data={
                "configs": [
                    {
                        "config_name": "test",
                        "data_files": [
                            {"split": "mcq", "path": "a.jsonl"},
                            {"split": "mcq", "path": "b.jsonl"},
                        ],
                    }
                ]
            }
        )
    )
    assert result["splits_reported"] == [{"configuration": "test", "split": "mcq", "rows": None}]
