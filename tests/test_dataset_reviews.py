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
        gzip.decompress(Path("data/sample/dashboard_snapshot.json.gz").read_bytes())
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
        assert row["documentation_review"] == review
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
