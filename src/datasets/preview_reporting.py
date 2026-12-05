"""Readable bundle reports and aggregate CSV; never export raw dataset examples."""

import csv
from pathlib import Path


def write_reports(report, directory):
    directory = Path(directory)
    columns = [
        "repository",
        "revision",
        "status",
        "rows_scanned",
        "sample_rows",
        "object_rows",
        "parse_errors",
        "parse_errors_in_prefix",
        "duplicate_record_rows",
        "recognized_input_rows",
        "duplicate_initial_input_rows",
        "input_tokens_p95",
        "reason",
    ]
    with (directory / "summary.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        for record in report["records"]:
            metrics = record.get("metrics", {})
            writer.writerow(
                {
                    **{k: record.get(k) for k in ("repository", "revision", "status", "reason")},
                    **{k: metrics.get(k) for k in columns[3:-2]},
                    "input_tokens_p95": metrics.get("initial_input_tokens", {}).get("p95"),
                }
            )
    lines = [
        "# Dataset full profiling bundle"
        if report["policy"].get("profiling_mode") == "full"
        else "# Dataset discovery preview bundle",
        "",
        f"Run: `{report['run_id']}`. Catalog: `{report['catalog_run_id']}`.",
        "",
        f"Every one of {len(report['records'])} frozen dataset versions has an outcome. This is an inventory completion statement, not a validation pass.",
        "",
        "| Outcome | Dataset versions |",
        "|---|---:|",
        *[
            f"| {key.replace('_', ' ')} | {value} |"
            for key, value in sorted(report["counts"].items())
        ],
        "",
        "## Scope",
        "",
        *[f"- {item}" for item in report["limitations"]],
        "",
        f"- Content byte requests: {report['requested_content_bytes']:,}; run budget: {report['policy']['max_bytes_per_run']:,}.",
        "",
        "## Dataset outcomes",
        "",
        "| Repository | Revision | Outcome | Rows inspected | Recognized inputs | Repeated records |",
        "|---|---|---|---:|---:|---:|",
    ]
    for record in report["records"]:
        metrics = record.get("metrics", {})
        lines.append(
            f"| {record['repository']} | {record['revision'][:12]} | {record['status'].replace('_', ' ')} | {metrics.get('rows_scanned', metrics.get('sample_rows', '—'))} | {metrics.get('recognized_input_rows', '—')} | {metrics.get('duplicate_record_rows', '—')} |"
        )
    lines.extend(
        [
            "",
            "See summary.csv for machine-readable aggregates and report.json for source links, per-file outcomes, whole-file hashes, manifest coverage, denominators, policy and tokenizer bindings. No row examples are exported."
            if report["policy"].get("profiling_mode") == "full"
            else "See summary.csv for machine-readable aggregates and report.json for source links, per-file outcomes, byte-range hashes, denominators, policy and tokenizer bindings. No row examples are exported.",
        ]
    )
    (directory / "report.md").write_text("\n".join(lines) + "\n")
