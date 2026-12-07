"""Documentation can fill gaps, but cannot transfer evaluation or validation evidence."""

import gzip
import json
from copy import deepcopy
from pathlib import Path

import pytest

from src.catalog.discovery import entry
from src.catalog.reviews import DatasetReviews, dataset_reviews
from src.dashboard.datasets import dataset_profile, merge_snapshot
from tests.test_dashboard import encoded


def shipped_snapshot():
    sections = json.loads(
        gzip.decompress(Path("tests/fixtures/dashboard_reviewed_2026_12_07.json.gz").read_bytes())
    )["sections"]
    return sections["snapshot"]["value"], sections["catalog"]["value"]


def test_every_saved_version_has_review_fields_without_rewriting_evidence_or_layout():
    snapshot, catalog = shipped_snapshot()
    before = deepcopy((snapshot, catalog))
    merged = merge_snapshot(snapshot, catalog)
    reviews = dataset_reviews()
    for row in merged["dataset_records"]:
        review = reviews.get(row["repository"], row["revision"])
        assert review is not None
        stored = row["documentation_review"]
        for field in set(review) - {"evidence", "capability_mapping"}:
            assert stored.get(field) == review[field]
        expected_mapping = deepcopy(review["capability_mapping"])
        stored_mapping = deepcopy(stored["capability_mapping"])
        # Junction-table assignments are sets, with no configuration-file order.
        expected_mapping["capabilities"] = sorted(expected_mapping["capabilities"])
        stored_mapping["capabilities"] = sorted(stored_mapping["capabilities"])
        assert stored_mapping == expected_mapping
        assert {(e["url"], e.get("sha256")) for e in stored["evidence"]} == {
            (e["url"], e.get("sha256")) for e in review["evidence"]
        }
        text = encoded(dataset_profile(merged, row["entry_id"]))
        assert json.dumps(review["reference_notes"]) in text
        assert json.dumps(review["next_step"]) in text
        assert "Publisher information" in text
        assert "Documentation review across members" not in text
        original = next(r for r in catalog["records"] if r["entry_id"] == row["entry_id"])
        for field in ("evaluation_status", "completed_counterparts", "coverage"):
            assert row.get(field) == original.get(field)
    assert (snapshot, catalog) == before


def test_new_versions_and_same_named_mirrors_do_not_inherit_review_or_metadata():
    snapshot, catalog = shipped_snapshot()
    reviewed = next(r for r in catalog["records"] if r["kind"] == "dataset")
    new = entry("dataset", reviewed["repository"], "f" * 40, origin="test")
    mirror = entry(
        "dataset",
        "a-mirror/" + reviewed["repository"].split("/")[-1],
        reviewed["revision"],
        origin="test",
    )
    catalog["records"] += [new, mirror]
    merged = merge_snapshot(snapshot, catalog)
    for row in merged["dataset_records"]:
        if row["entry_id"] in {new["entry_id"], mirror["entry_id"]}:
            assert "documentation_review" not in row
            assert not row.get("languages_reported")
            assert "awaiting review" in encoded(dataset_profile(merged, row["entry_id"]))


@pytest.mark.parametrize("field", ["evaluation_status", "revision", "metrics", "content_preview"])
def test_review_metadata_cannot_write_identity_measurements_or_scores(field):
    row = deepcopy(next(iter(dataset_reviews().records.values())))
    row["metadata_fill"][field] = "untrusted"
    with pytest.raises(ValueError, match="cannot override"):
        DatasetReviews({"schema": "dataset-documentation-reviews-v1", "records": [row]})


def test_every_version_has_a_capability_disposition_with_clear_ui_and_no_score_promotion():
    from src.catalog.dataset_metadata import CAPABILITY_DEFINITIONS, SCORED_CAPABILITIES
    from src.dashboard.analytics import build_analysis
    from src.dashboard.capabilities import CAPABILITIES, dataset_capability_text

    snapshot, catalog = shipped_snapshot()
    original_analysis = build_analysis(catalog)
    merged = merge_snapshot(snapshot, catalog)
    for row in merged["dataset_records"]:
        mapping = row["documentation_review"]["capability_mapping"]
        assert mapping["status"] in {"mapped", "pending", "not_applicable"}
        assert set(mapping["capabilities"]) <= set(CAPABILITY_DEFINITIONS)
        text = dataset_capability_text(row)
        if mapping["status"] == "mapped":
            assert mapping["capabilities"] and row["documentation_review"]["evidence"]
            assert all(
                CAPABILITY_DEFINITIONS[key]["label"] in text for key in mapping["capabilities"]
            )
        else:
            assert not mapping["capabilities"]
            assert text in {"Mapping pending", "Not applicable"}
    assert set(CAPABILITIES) == set(SCORED_CAPABILITIES)
    assert "agent_security" not in CAPABILITIES
    assert build_analysis(catalog) == original_analysis


def test_routing_parallel_sequential_and_subset_modes_are_not_conflated():
    def mapping(repository):
        return next(r for r in dataset_reviews().records.values() if r["repository"] == repository)[
            "capability_mapping"
        ]["capabilities"]

    assert mapping("pyuvraj/bfcl-v4-jev-routing") == ["tool_routing"]
    assert mapping("OpenMLRL/BFCL-V4-Parallel-Native") == ["parallel_call"]
    assert "parallel_call" not in mapping("stindardlogic/openai-function-calling-5k")
    assert "parallel_call" not in mapping("harshbhx/ratchet-toolcall-exam-bfcl")
    assert "multi_turn" not in mapping("jgalego/bfcl-pt-pt")
    assert mapping("nyleeaa0503/ToolACE-fc-window-01") == ["function_calling"]


def test_mapping_requires_exact_revision_and_measurements_require_exact_source():
    from src.dashboard.capabilities import BFCL, dataset_capabilities, dataset_task_mapping

    review = next(r for r in dataset_reviews().records.values() if r["decision"] == "candidate")
    row = {"repository": review["repository"], "revision": "f" * 40, "documentation_review": review}
    assert dataset_task_mapping(row)["status"] == "pending"
    edge = {
        "dataset_id": review["repository"],
        "dataset_revision": review["revision"],
        "complete": True,
        "protocol_verified": True,
        "scorer_id": BFCL,
        "categories": ["simple_python"],
    }
    assert (
        dataset_capabilities(row["repository"], measurements=[edge], revision=row["revision"]) == []
    )
    assert dataset_capabilities(
        row["repository"], measurements=[edge], revision=review["revision"]
    ) == ["single_call"]
    assert (
        dataset_capabilities("other/mirror", measurements=[edge], revision=review["revision"]) == []
    )


@pytest.mark.parametrize(
    "capabilities", [[], ["imagined_capability"], ["single_call", "single_call"]]
)
def test_mapped_capabilities_need_known_nonempty_distinct_ids(capabilities):
    row = deepcopy(
        next(
            r
            for r in dataset_reviews().records.values()
            if r["capability_mapping"]["status"] == "mapped"
        )
    )
    row["capability_mapping"]["capabilities"] = capabilities
    with pytest.raises(ValueError, match="Invalid dataset capability mapping"):
        DatasetReviews({"schema": "dataset-documentation-reviews-v1", "records": [row]})


def test_shared_taxonomy_is_multi_label_and_deduplicates_modes_within_each_category():
    from src.catalog.dataset_metadata import CAPABILITY_DEFINITIONS, dataset_taxonomy
    from src.dashboard.capabilities import dataset_category_mapping, dataset_category_text

    taxonomy = dataset_taxonomy()
    assert set(taxonomy.by_capability) == set(CAPABILITY_DEFINITIONS)
    assert taxonomy.tags(["single_call", "tool_selection", "parallel_call"]) == ["function_calling"]
    assert taxonomy.tags(["single_call", "abstention", "multi_turn"]) == [
        "function_calling",
        "tool_use_decisions",
        "agent_workflows",
    ]
    snapshot = merge_snapshot(*shipped_snapshot())
    for row in snapshot["dataset_records"]:
        mapping = dataset_category_mapping(row)
        assert len(mapping["categories"]) == len(set(mapping["categories"]))
        assert set(mapping["categories"]) <= set(taxonomy.categories)
        if mapping["status"] != "mapped":
            assert not mapping["categories"]
            assert dataset_category_text(row) in {"Unclassified", "Not applicable"}
    bfcl = next(
        r
        for r in snapshot["dataset_records"]
        if r.get("purpose") == "evaluation"
        and r["repository"] == "github:ShishirPatil/gorilla/bfcl-v4"
    )
    assert "function_calling" in dataset_category_mapping(bfcl)["categories"]
    assert "tool_use_decisions" in dataset_category_mapping(bfcl)["categories"]


def test_shared_taxonomy_rejects_missing_duplicate_and_unknown_capabilities():
    from src.catalog.dataset_metadata import DatasetTaxonomy

    document = json.loads(Path("config/dataset_taxonomy.json").read_text())
    missing = deepcopy(document)
    missing["categories"][0]["capability_ids"].pop()
    duplicate = deepcopy(document)
    duplicate["categories"][1]["capability_ids"].append("single_call")
    unknown = deepcopy(document)
    unknown["categories"][0]["capability_ids"].append("dataset_specific_guess")
    for invalid in (missing, duplicate, unknown):
        with pytest.raises(ValueError):
            DatasetTaxonomy(invalid)
