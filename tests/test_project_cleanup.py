"""Cleanup must preserve evidence, active work and evaluation answer keys."""

import json

from scripts.clean_project import clean


def test_cleanup_is_preview_first_and_only_deduplicates_completed_identical_indexes(tmp_path):
    base = tmp_path / "data/processed/dataset_profiles"
    paths = []
    for name, status, data in (
        ("old", "completed", b"a" * 1024**2),
        ("recent", "completed", b"a" * 1024**2),
        ("different", "completed", b"b" * 1024**2),
        ("running", "running", b"a" * 1024**2),
    ):
        unit = base / name / "unit"
        unit.mkdir(parents=True)
        (unit.parent / "report.json").write_text(json.dumps({"status": status}))
        path = unit / "row_index.jsonl"
        path.write_bytes(data)
        paths.append(path)
    cache = tmp_path / ".pytest_cache"
    cache.mkdir()
    protected = tmp_path / "data/processed/evaluation/answers/gold.jsonl"
    protected.parent.mkdir(parents=True)
    protected.write_text("gold")
    assert clean(tmp_path)["duplicate_index_bytes"] == 1024**2
    assert cache.exists() and not paths[0].samefile(paths[1])
    clean(tmp_path, apply=True)
    assert not cache.exists() and paths[0].samefile(paths[1])
    assert paths[2].read_bytes() == b"b" * 1024**2
    assert not paths[3].samefile(paths[0])
    assert protected.read_text() == "gold"
    assert clean(tmp_path)["consolidate"] == []
