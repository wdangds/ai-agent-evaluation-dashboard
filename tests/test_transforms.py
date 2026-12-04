"""Offline checks on the real benchmark normalization code."""

import copy
import json
from pathlib import Path

import pytest

from src.datasets.transform import normalize_snapshot


@pytest.fixture
def snapshot():
    path = Path(__file__).resolve().parents[1] / "data/sample/benchmark_snapshot.json"
    return json.loads(path.read_text())


def test_normalization_preserves_provenance_and_deduplicates_tags(snapshot):
    original = copy.deepcopy(snapshot)
    tables = normalize_snapshot(snapshot)
    assert len(tables["hf_dataset_sources"]) == 2
    assert len(tables["source_snapshots"]) == 2
    assert len(tables["tags"]) == 2
    assert len(tables["source_tags"]) == 3
    assert {r["collected_at"] for r in tables["source_snapshots"]} == {snapshot["collected_at"]}
    assert tables["source_snapshots"][0]["sha"] == "test-revision-1"
    assert snapshot == original
    assert normalize_snapshot(snapshot) == tables


def test_duplicate_source_ids_are_rejected(snapshot):
    snapshot["records"].append(snapshot["records"][0])
    with pytest.raises(ValueError, match="Duplicate"):
        normalize_snapshot(snapshot)


def test_old_status_spelling_is_read_without_losing_reviews(snapshot):
    first = snapshot["records"][0]
    first["verfication_status"] = first.pop("verification_status")
    first["verfication_status"] = "verified"
    tables = normalize_snapshot(snapshot)
    assert tables["hf_dataset_sources"][0]["verification_status"] == "verified"


def test_empty_snapshot_produces_empty_tables(snapshot):
    snapshot["records"] = []
    assert all(not records for records in normalize_snapshot(snapshot).values())
