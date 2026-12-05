#!/usr/bin/env python3
"""Prepare one UVA export script and verify returned model archives locally.

No dataset jobs, database connections, model inference or benchmark scoring run here.
"""

import argparse
import hashlib
import json
import re
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
RETURNS = ROOT / "data/raw/hpc_returns"
OUTPUT = ROOT / "data/processed/hpc_collection"


def expected_returns():
    cohort = json.loads((ROOT / "config/evaluation_collection.json").read_text())
    prepared = json.loads(
        (ROOT / "data/processed/model_exploration/latest_prepared.json").read_text()
    )
    rows = [
        {
            "kind": "scored_pilot",
            "id": entry["execution_id"],
            "model_keys": entry["model_keys"],
            "prefix": "agent-evaluation-results",
            "scratch_directory": "agent-dashboard-evaluation",
        }
        for entry in cohort["executions"]
    ]
    rows.append(
        {
            "kind": "synthetic_exploration",
            "id": prepared["exploration_id"],
            "new_gpu_checks": prepared["new_gpu_checks"],
            "prefix": "model-exploration-results",
            "scratch_directory": "agent-dashboard-model-exploration",
        }
    )
    for row in rows:
        if not re.fullmatch(r"[0-9a-f]{64}", row["id"]):
            raise ValueError("Return plan requires immutable 64-character execution IDs")
        row["archive"] = f"{row['prefix']}-{row['id']}.tar.gz"
    if len({row["archive"] for row in rows}) != len(rows):
        raise ValueError("Duplicate return archive in plan")
    return rows


def verify_checksum(archive):
    """Accept the basename or original UVA absolute path in a standard checksum file."""
    archive = Path(archive)
    checksum_file = archive.with_name(archive.name + ".sha256")
    match = re.fullmatch(r"([0-9a-fA-F]{64})\s+\*?([^\n]+)", checksum_file.read_text().strip())
    if not match or PurePosixPath(match[2]).name != archive.name:
        raise ValueError(f"Checksum filename/format mismatch: {checksum_file.name}")
    if archive.stat().st_size > 128 * 1024**2:
        raise ValueError(f"Archive exceeds the return collector's 128 MiB limit: {archive.name}")
    checksum = hashlib.sha256()
    with archive.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(block)
    if checksum.hexdigest() != match[1].lower():
        raise ValueError(f"Archive checksum mismatch: {archive.name}")
    return {"archive": str(archive.resolve()), "sha256": checksum.hexdigest()}


def write_export_script(rows, output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    script = output / "export_completed_results.sh"
    lines = [
        "#!/bin/bash",
        "# Read completed checkpoints and create private return archives. No Slurm submissions.",
        "set -euo pipefail",
        'cd "$HOME"',
        "",
        "# Check every source before writing any archive.",
    ]
    for row in rows:
        lines.append(f'test -d "/scratch/$USER/{row["scratch_directory"]}/{row["id"]}"')
    for row in rows:
        lines += [
            "",
            f'tar -czf "{row["archive"]}" -C "/scratch/$USER/{row["scratch_directory"]}" "{row["id"]}"',
            f'sha256sum "{row["archive"]}" > "{row["archive"]}.sha256"',
            f'printf \'%s\\n\' "$HOME/{row["archive"]}" "$HOME/{row["archive"]}.sha256"',
        ]
    script.write_text("\n".join(lines) + "\n")
    return script


def check_returns(rows, directory):
    directory = Path(directory)
    missing = [
        row["archive"] + suffix
        for row in rows
        for suffix in ("", ".sha256")
        if not (directory / (row["archive"] + suffix)).is_file()
    ]
    if missing:
        return {"status": "awaiting_downloads", "missing_files": missing}
    return {
        "status": "checksums_verified",
        "archives": [verify_checksum(directory / row["archive"]) for row in rows],
        "content_validation": "pending; checksum verification alone is not scoring or evaluation approval",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=RETURNS)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument(
        "--prepare", action="store_true", help="Create the bundled UVA export helper"
    )
    args = parser.parse_args()
    try:
        rows = expected_returns()
        if args.prepare:
            args.directory.mkdir(parents=True, exist_ok=True)
            script = write_export_script(rows, args.output)
            result = {
                "export_script": str(script),
                "return_directory": str(args.directory),
                "expected_archives": rows,
                **check_returns(rows, args.directory),
            }
            (args.output / "return_plan.json").write_text(json.dumps(result, indent=2) + "\n")
        else:
            result = check_returns(rows, args.directory)
        print(json.dumps(result, indent=2))
        return 0 if args.prepare or result["status"] == "checksums_verified" else 2
    except (OSError, ValueError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
