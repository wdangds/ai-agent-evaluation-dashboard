"""Publish aggregate-only documentation from a completed bundle report."""

import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    report_path = args.report
    if report_path is None:
        pointer = json.loads(
            (root / "data/processed/dataset_profiles/latest_complete.json").read_text()
        )
        report_path = Path(pointer["report_path"])
    report = json.loads(report_path.read_text())
    if report["status"] not in ("completed", "completed_with_findings"):
        raise ValueError("Publish documentation only from a complete profiling run")
    date = (
        datetime.fromisoformat(report["completed_at"])
        .astimezone(ZoneInfo("America/New_York"))
        .date()
        .isoformat()
    )
    summary = {
        "purpose": "Computed aggregate dataset profiles, not benchmark model scores.",
        "run_id": report["run_id"],
        "bundle_id": report["bundle_id"],
        "report_sha256": hashlib.sha256(report_path.read_bytes()).hexdigest(),
        "bundle_sha256": report["bundle_sha256"],
        "profiler_sha256": report["profiler_sha256"],
        "coverage": report["coverage"],
        "status": report["status"],
        "rows_seen": sum(unit.get("metrics", {}).get("rows_seen", 0) for unit in report["units"]),
        "units": [
            {
                key: unit[key]
                for key in (
                    "unit_key",
                    "canonical_id",
                    "purpose",
                    "status",
                    "spec",
                    "metrics",
                    "input_sha256",
                    "gold_sha256",
                )
            }
            for unit in report["units"]
            if "metrics" in unit
        ],
        "source_revisions": [
            {
                key: source.get(key)
                for key in (
                    "source_key",
                    "revision",
                    "head_revision",
                    "revision_update_available",
                    "status",
                )
            }
            for source in report["sources"]
        ],
        "overlaps": report["overlaps"],
        "definitions": report["definitions"],
        "limitations": report["limitations"],
    }
    summary_path = root / f"data/manifests/dataset_profile_summary_{date}.json"
    summary_path.write_text(json.dumps(summary, indent=2) + "\n")
    intro = f"Generated from run `{report['run_id']}` on {date} (America/New_York). Rebuild with `python scripts/export_dataset_profile_report.py` after a pipeline run.\n\nTotal source rows scanned: **{summary['rows_seen']:,}**. Canonical datasets profiled: **{report['coverage']['profiled_canonical_datasets']}**; selected files: **{report['coverage']['profiled_units']}**. Counts concern these pinned released files, not all datasets or all BFCL categories. The full selected-file scans do not require sampling confidence intervals; selection/generalizability limitations remain.\n\n"
    markdown = report_path.with_suffix(".md").read_text()
    (root / "docs/DATASET_PROFILE_REPORT.md").write_text(intro + markdown)
    print(summary_path)
    print(root / "docs/DATASET_PROFILE_REPORT.md")


if __name__ == "__main__":
    main()
