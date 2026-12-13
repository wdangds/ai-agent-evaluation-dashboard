"""Local transport checks do not score smoke reports or mutate pipeline state."""

import hashlib
import json
import subprocess

import pytest

from scripts.hpc import export_progress
from scripts.hpc.export_progress import digest, finalized, snapshot_suite
from scripts.hpc.prepare_returns import check_returns, verify_checksum, write_export_script


@pytest.mark.parametrize("source_name", ["returned.tar.gz", "/sfs/home/user/returned.tar.gz"])
def test_checksum_accepts_original_uva_path_without_using_it(tmp_path, source_name):
    archive = tmp_path / "returned.tar.gz"
    archive.write_bytes(b"private test archive")
    checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
    (tmp_path / "returned.tar.gz.sha256").write_text(f"{checksum}  {source_name}\n")
    assert verify_checksum(archive)["sha256"] == checksum
    archive.write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum mismatch"):
        verify_checksum(archive)


def test_missing_returns_do_not_claim_content_validation(tmp_path):
    result = check_returns([{"archive": "returned.tar.gz"}], tmp_path)
    assert result == {
        "status": "awaiting_downloads",
        "missing_files": ["returned.tar.gz", "returned.tar.gz.sha256"],
    }


def test_export_checks_sources_and_contains_no_submission_or_database_commands(tmp_path):
    rows = [
        {
            "archive": "returned.tar.gz",
            "scratch_directory": "agent-dashboard-evaluation",
            "id": "a" * 64,
        }
    ]
    script = write_export_script(rows, tmp_path)
    subprocess.run(["bash", "-n", str(script)], check=True)
    contents = script.read_text()
    assert contents.index("test -d") < contents.index("tar -czf")
    assert "sha256sum" in contents
    assert all(command not in contents for command in ("sbatch", "psql", "prefect", "git push"))


@pytest.mark.parametrize("full", [False, True])
def test_progress_export_keeps_terminal_failures_and_skips_running_cases(
    tmp_path, full, monkeypatch
):
    from src.evaluation.collection import extract_archives

    def write(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))

    root = tmp_path / "prepared"
    ids = ["success", "truncated", "timeout", "running", "vanished"]
    if full:
        manifest = {"chunk_keys": ["example/chunk-00000"], "files": {}}
        write(
            root / "datasets/example/chunk-00000/manifest.json",
            {
                "models": [{"key": "model"}],
                "selected_ids": ids,
            },
        )
    else:
        manifest = {
            "tracks": {"example": {"chunks": 1, "model_keys": ["model"]}},
            "chunk_size": 100,
            "files": {},
        }
        path = root / "tracks/example/items.jsonl"
        path.parent.mkdir(parents=True)
        path.write_text("".join(json.dumps({"id": value}) + "\n" for value in ids))
    manifest["suite_sha256"] = digest(manifest)
    write(root / "suite.json", manifest)
    (root / "SUITE_ID").write_text(manifest["suite_sha256"])
    result = tmp_path / "scratch" / manifest["suite_sha256"] / "example/chunk-00000/model"
    hashes = {}
    for name in ("request.json", "runtime.json", "runtime_gate.json"):
        value = {"name": name}
        hashes[name] = digest(value)
        write(result / name, {"binding": value, "binding_sha256": hashes[name]})
    for item_id, state in zip(
        ids, ["completed", "truncated", "timeout", "started", "started"], strict=True
    ):
        record = {
            "id": item_id,
            "request_sha256": hashes["request.json"],
            "attempts": [{"state": state, "runtime_sha256": hashes["runtime.json"]}],
        }
        record["record_sha256"] = digest(record)
        write(result / "cases" / (digest(item_id) + ".json"), record)
    original_read = export_progress.read
    missing = result / "cases" / (digest("vanished") + ".json")
    attempts = []

    def disappearing_read(path):
        if path == missing:
            attempts.append(path)
            raise FileNotFoundError(path)
        return original_read(path)

    monkeypatch.setattr(export_progress, "read", disappearing_read)
    monkeypatch.setattr(export_progress.time, "sleep", lambda _: None)
    summary = snapshot_suite(root, tmp_path / "scratch", tmp_path / "returns")
    assert summary["captured_outcomes"] == 3
    assert summary["unfinished_records_skipped"] == 2
    assert summary["unavailable_records_skipped"] == 1
    assert summary["unavailable_record_paths"] == [str(missing)]
    assert len(attempts) == 3
    assert summary["extension_complete"] is False
    archive = next((tmp_path / "returns").glob("*.tar.gz"))
    extract_archives([archive], tmp_path / "extracted", {"chunk-00000": ["model"]})
    cases = tmp_path / "extracted/chunk-00000/model/cases"
    assert len(list(cases.glob("*.json"))) == 3
    assert not (cases / (digest("running") + ".json")).exists()
    assert not (result / ".writer.lock").exists()
    before = archive.read_bytes()
    resumed = snapshot_suite(root, tmp_path / "scratch", tmp_path / "returns", resume=True)
    assert resumed["reused_archives"] == 1
    assert resumed["captured_outcomes"] == 3
    assert archive.read_bytes() == before
    assert len(attempts) == 3  # Resuming never rereads the archived chunk's source cases.
    path = result / "cases" / (digest("success") + ".json")
    path.write_text(path.read_text().replace('"completed"', '"timeout"'))
    with pytest.raises(ValueError, match="Invalid journal record"):
        finalized(result, set(ids), full)
    archive.write_bytes(before + b"corrupted")
    with pytest.raises(ValueError, match="Existing snapshot checksum mismatch"):
        snapshot_suite(root, tmp_path / "scratch", tmp_path / "returns", resume=True)
