"""Publication boundaries and archive integrity, without a live database."""

import hashlib
import json
import zipfile
from collections import Counter

import pytest

from src.publication import ArchiveSet, public_value, save, verify


def test_projection_preserves_facts_and_source_urls_but_removes_private_material():
    counts = Counter()
    value = public_value(
        {
            "repository": "author/dataset",
            "description_reported": "Publisher prose",
            "api_key": "private",
            "nested": {"path": "/Users/example/project/output.json"},
            "url": "https://example.org/repo/home/data.json",
            "score": 0,
            "missing": None,
        },
        counts,
    )
    assert value["nested"]["path"] == "[private-location-removed]"
    assert value["url"] == "https://example.org/repo/home/data.json"
    assert value["score"] == 0 and value["missing"] is None
    assert "description_reported" not in value and "api_key" not in value
    assert counts["credential_fields_removed"] == 1
    assert public_value("data/processed/hf_model_catalog_latest.json", Counter()).endswith(".json")
    with pytest.raises(ValueError, match="Credential-like"):
        public_value({"accidental_value": "hf_" + "A" * 30}, Counter())


def test_zip_parts_reconcile_rows_and_detect_tampering(tmp_path):
    writer = ArchiveSet(tmp_path / "archives", "catalog", limit=90)
    expected = [{"id": i, "value": "é" * 8} for i in range(12)]
    writer.add("catalog.records", expected)
    writer.finish()
    assert len(writer.parts) > 1
    actual = []
    for part in writer.parts:
        with zipfile.ZipFile(tmp_path / part["path"]) as archive:
            for member in archive.namelist():
                with archive.open(member) as stream:
                    actual.extend(json.loads(line) for line in stream)
    assert actual == expected
    save(tmp_path / "manifest.json", {"archives": writer.parts, "assessments": 0, "memberships": 0})
    assert verify(tmp_path)["status"] == "verified"
    first = tmp_path / writer.parts[0]["path"]
    original = first.read_bytes()
    assert hashlib.sha256(original).hexdigest() == writer.parts[0]["sha256"]
    first.write_bytes(original + b"changed")
    with pytest.raises(ValueError, match="Archive checksum mismatch"):
        verify(tmp_path)
