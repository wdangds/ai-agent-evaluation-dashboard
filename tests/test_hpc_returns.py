"""Local transport checks do not score smoke reports or mutate pipeline state."""

import hashlib
import subprocess

import pytest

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
