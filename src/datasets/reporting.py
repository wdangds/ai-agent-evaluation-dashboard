"""Database-wide, aggregate-only dataset reports over the shared explorer evidence.

This is a read model, never an ingestion/scoring input. Historical exact versions
remain inventoried, while distributions use the explorer's preferred versions.
"""

import argparse
import csv
import gzip
import hashlib
import io
import json
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

from src.catalog.dataset_metadata import dataset_taxonomy
from src.dashboard.capabilities import dataset_category_mapping, dataset_task_mapping
from src.dashboard.collections import publisher_collections, representatives
from src.dashboard.datasets import configured_catalog, merge_snapshot, observed_columns, title
from src.dashboard.profiles import explorer_units, profile_facts
from src.dashboard.views import comparison_value
from src.datasets.measurements import missing_summary, scan_diagnosis
from src.datasets.profiling import distribution

OUTPUT = Path("data/processed/dataset_reports")
METRICS = {
    "rows": "Rows scanned",
    "tokens": "Input tokens · p95",
    "duplicates": "Repeated input rate (%)",
}


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
    ).hexdigest()


def csv_bytes(rows):
    stream = io.StringIO(newline="")
    if rows:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v
                    for k, v in row.items()
                }
            )
    return stream.getvalue().encode()


class DatasetReport:
    """Own one immutable report input, its analysis, and all export formats."""

    def __init__(self, snapshot):
        if (
            snapshot.get("state") != "ready"
            or snapshot.get("catalog_state") != "ready"
            or not snapshot.get("dataset_records")
        ):
            raise ValueError(
                "A complete catalog is required; a legacy three-dataset bundle alone is insufficient"
            )
        keys = (
            "state",
            "catalog_state",
            "run_id",
            "completed_at",
            "status",
            "bundle_id",
            "bundle_sha256",
            "profiler_sha256",
            "tokenizer",
            "definitions",
            "overlaps",
            "units",
            "dataset_records",
            "catalog_observed_at",
            "report_publications",
            "dataset_quality",
        )
        self.input = json.loads(json.dumps({k: snapshot.get(k) for k in keys}, allow_nan=False))
        self.rows = [r for g in publisher_collections(self.input) for r in representatives(g)]
        self.units = explorer_units(self.input)
        self.by_dataset = defaultdict(list)
        for unit in self.units:
            self.by_dataset[unit["catalog_entry_id"]].append(unit)
        self.summary = self.analyze()

    @classmethod
    def from_sections(cls, sections):
        values = {
            k: v["value"] if isinstance(v, dict) and "value" in v else v
            for k, v in sections.items()
        }
        catalog = configured_catalog(values["catalog"])
        if (
            values["snapshot"].get("state") != "ready"
            or catalog.get("dataset_previews", {}).get("state") == "unavailable"
        ):
            raise ValueError("Dataset evidence is unavailable; retain the previous report")
        return cls(merge_snapshot(values["snapshot"], catalog))

    @classmethod
    def from_file(cls, path):
        path = Path(path)
        raw = path.read_bytes()
        document = json.loads(gzip.decompress(raw) if path.suffix == ".gz" else raw)
        return cls.from_sections(document["sections"]) if "sections" in document else cls(document)

    @classmethod
    def from_database(cls, target):
        from src.dashboard.repository import DashboardRepository
        from src.db import Database

        engine = Database(target, read_only=True).engine()
        try:
            repository = DashboardRepository(engine)
            for _ in range(3):
                before = repository.version()
                sections = repository.snapshot()
                if before == repository.version():
                    return cls.from_sections(sections)
            raise ValueError(
                "Database publications changed during reporting; retry without replacing the previous report"
            )
        finally:
            engine.dispose()

    def profile(self, unit):
        facts = profile_facts(self.input, unit)
        fields = (
            "method",
            "scope",
            "purpose",
            "revision",
            "source_url",
            "observed_at",
            "profile_id",
            "run_id",
            "input_sha256",
            "gold_sha256",
            "manifest_sha256",
            "rows",
            "object_rows",
            "valid_rows",
            "invalid_rows",
            "parse_errors",
            "non_object_rows",
            "duplicate_inputs",
            "eligible_inputs",
            "duplicate_records",
            "issues",
            "reference_kind",
            "reference_present_rows",
            "reference_checked_rows",
            "reference_coverage",
            "distributions",
            "file_count",
            "manifest_files",
            "scanned_files",
            "excluded_files",
            "unsupported_files",
            "reason",
            "latest_attempt",
            "measurement_availability",
            "scan_diagnosis",
            "quality_audit",
        )
        return {
            "unit_key": unit["unit_key"],
            "name": unit["spec"].get("category", unit["unit_key"]).replace("_", " "),
            "dataset": unit.get("member_repository", unit["canonical_id"]),
            "status": unit.get("status"),
            **{k: facts[k] for k in fields},
            "duplicate_rate_pct": comparison_value(unit, "duplicates"),
        }

    def analyze(self):
        profiles = {u["unit_key"]: self.profile(u) for u in self.units}
        datasets = []
        for row in self.rows:
            review = row.get("documentation_review") or {}
            units = self.by_dataset[row["entry_id"]]
            category = dataset_category_mapping(row)
            datasets.append(
                {
                    "entry_id": row["entry_id"],
                    "repository": row["repository"],
                    "revision": row["revision"],
                    "name": title(row),
                    "source_url": row.get("source_url"),
                    "description": row.get("description_reported") or review.get("summary"),
                    "purpose": row.get("purpose"),
                    "review_decision": review.get("decision"),
                    "reviewed_on": review.get("reviewed_on"),
                    "capability_status": category["status"],
                    "categories": category["categories"],
                    "capability_mapping": dataset_task_mapping(row),
                    "license": row.get("license_reported")
                    or (row.get("license_evidence") or {}).get("license"),
                    "languages": row.get("languages_reported") or [],
                    "declared_splits": row.get("splits_reported") or [],
                    "declared_columns": row.get("fields_reported") or [],
                    "observed_columns": observed_columns(row, units),
                    "source_modified_at": row.get("source_modified_at"),
                    "structure_status": row.get("structure_status"),
                    "reference_notes": review.get("reference_notes"),
                    "limitations": review.get("limitations"),
                    "next_step": review.get("next_step"),
                    "review_evidence": review.get("evidence", []),
                    "access_review": review.get("access_review"),
                    "documentation_findings": review.get("documentation_findings"),
                    "profiles": [profiles[u["unit_key"]] for u in units],
                }
            )
        completeness = []

        def measure(group, name, values):
            available = sum(v is not None and v != "" and v != [] for v in values)
            completeness.append(
                {
                    "group": group,
                    "field": name,
                    "available": available,
                    "missing": len(values) - available,
                    "total": len(values),
                    "available_pct": available / len(values) * 100 if values else None,
                }
            )

        for key in (
            "description",
            "purpose",
            "license",
            "languages",
            "declared_splits",
            "declared_columns",
            "observed_columns",
            "source_modified_at",
            "review_decision",
        ):
            measure("Preferred datasets", key, [d[key] for d in datasets])
        measure(
            "Preferred datasets",
            "classified_capabilities",
            [True if d["capability_status"] != "pending" else None for d in datasets],
        )
        for key in ("rows", "invalid_rows", "duplicate_rate_pct", "reference_coverage"):
            measure("Profiles", key, [p[key] for p in profiles.values()])
        measure(
            "Profiles",
            "input_tokens_p95",
            [
                (p["distributions"].get("initial_input_tokens") or {}).get("p95")
                for p in profiles.values()
            ],
        )
        scopes = defaultdict(list)
        for unit in self.units:
            scopes[
                (unit.get("coverage") or "Unknown scope", unit.get("purpose") or "unreviewed")
            ].append(unit)
        stats = []
        for (scope, purpose), units in sorted(scopes.items()):
            for metric in METRICS:
                values = [
                    value for u in units if (value := comparison_value(u, metric)) is not None
                ]
                stats.append(
                    {
                        "scope": scope,
                        "purpose": purpose,
                        "metric": metric,
                        "profiles": len(units),
                        "missing": len(units) - len(values),
                        **distribution(values),
                    }
                )
        all_rows = self.input["dataset_records"]
        version_map = Counter(dataset_task_mapping(r)["status"] for r in all_rows)
        return {
            "schema": "database-dataset-report-v1",
            "generated_at": datetime.now(UTC).isoformat(),
            "input_sha256": digest(self.input),
            "reporter_sha256": hashlib.sha256(
                Path(__file__).read_bytes()
                + Path(__file__).with_name("report_render.py").read_bytes()
                + Path(__file__).with_name("measurements.py").read_bytes()
            ).hexdigest(),
            "taxonomy_id": dataset_taxonomy().taxonomy_id,
            "publications": self.input.get("report_publications")
            or {
                "profiles_run_id": self.input.get("run_id"),
                "catalog_observed_at": self.input.get("catalog_observed_at"),
            },
            "counts": {
                "repositories": len(datasets),
                "recorded_versions": len(all_rows),
                "preferred_profiles": len(profiles),
            },
            "capability_dispositions_all_versions": dict(version_map),
            "purposes": dict(Counter(d["purpose"] or "unreviewed" for d in datasets)),
            "review_decisions": dict(
                Counter(d["review_decision"] or "unreviewed" for d in datasets)
            ),
            "categories": {
                key: sum(key in d["categories"] for d in datasets)
                for key in dataset_taxonomy().categories
            },
            "completeness": completeness,
            "missing_measurements": missing_summary(profiles.values()),
            "scan_attempts": [
                {
                    "repository": r["repository"],
                    "revision": r["revision"],
                    "preferred": any(r["entry_id"] == d["entry_id"] for d in datasets),
                    "status": a.get("status", "not_attempted"),
                    "reason": a.get("reason"),
                    "run_id": a.get("run_id") or p.get("evidence_run_id", r.get("preview_run_id")),
                    "observed_at": a.get("observed_at")
                    or p.get("evidence_observed_at", r.get("preview_observed_at")),
                    "retained_evidence_status": p.get("status")
                    if p.get("latest_attempt")
                    else None,
                    **scan_diagnosis(a),
                }
                for r in all_rows
                for p in [r.get("content_preview") or {}]
                for a in [p.get("latest_attempt") or p]
            ],
            "statistics": stats,
            "datasets": datasets,
            "recorded_versions": [
                {
                    "repository": r["repository"],
                    "revision": r["revision"],
                    "preferred": any(r["entry_id"] == d["entry_id"] for d in datasets),
                }
                for r in all_rows
            ],
            "selected_file_definitions": self.input.get("definitions") or [],
            "exact_input_overlaps": self.input.get("overlaps") or [],
            "broader_quality": self.input.get("dataset_quality")
            or {"state": "empty", "records": []},
            "tokenizer": self.input.get("tokenizer"),
        }

    def files(self):
        from src.datasets.report_render import markdown, profile_markdown

        dataset_rows, profile_rows = [], []
        for dataset in self.summary["datasets"]:
            dataset_rows.append(
                {
                    k: dataset[k]
                    for k in (
                        "repository",
                        "revision",
                        "name",
                        "purpose",
                        "review_decision",
                        "capability_status",
                        "categories",
                        "license",
                        "languages",
                        "structure_status",
                    )
                }
                | {
                    "profiles": len(dataset["profiles"]),
                    "measured_row_profiles": sum(
                        p["rows"] is not None for p in dataset["profiles"]
                    ),
                }
            )
            for profile in dataset["profiles"]:
                row = {
                    "repository": dataset["repository"],
                    "revision": dataset["revision"],
                    **{
                        k: profile[k]
                        for k in (
                            "unit_key",
                            "purpose",
                            "method",
                            "scope",
                            "status",
                            "rows",
                            "invalid_rows",
                            "duplicate_inputs",
                            "eligible_inputs",
                            "duplicate_rate_pct",
                            "duplicate_records",
                            "reference_kind",
                            "reference_present_rows",
                            "reference_checked_rows",
                            "reference_coverage",
                            "issues",
                            "run_id",
                            "profile_id",
                            "source_url",
                            "measurement_availability",
                            "scan_diagnosis",
                        )
                    },
                }
                for key in (
                    "initial_input_characters",
                    "conversation_characters",
                    "initial_input_tokens",
                    "tool_count",
                    "message_count",
                    "required_arguments_per_tool",
                ):
                    for stat in ("n", "p50", "p95", "max"):
                        row[key + "_" + stat] = (profile["distributions"].get(key) or {}).get(stat)
                profile_rows.append(row)
        files = {
            "DATASET_PROFILE_REPORT.md": markdown(self.summary).encode(),
            "DATASET_PROFILES.md": profile_markdown(self.summary).encode(),
            "summary.json": (
                json.dumps(self.summary, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
            ).encode(),
            "datasets.csv": csv_bytes(dataset_rows),
            "profiles.csv": csv_bytes(profile_rows),
            "completeness.csv": csv_bytes(self.summary["completeness"]),
            "missing_measurements.csv": csv_bytes(self.summary["missing_measurements"]),
            "scan_attempts.csv": csv_bytes(self.summary["scan_attempts"]),
            "input.json.gz": gzip.compress(
                json.dumps(self.input, ensure_ascii=False, allow_nan=False).encode(), mtime=0
            ),
        }
        for name, content in files.items():
            raw = gzip.decompress(content) if name.endswith(".gz") else content
            if any(
                marker in raw
                for marker in (
                    b"/Users/",
                    b"/scratch/",
                    b"/sfs/",
                    b"postgresql://",
                    b"postgresql+psycopg://",
                )
            ):
                raise ValueError("Report input contains a private path or database URI")
        files["manifest.json"] = (
            json.dumps(
                {
                    "schema": "dataset-report-artifacts-v1",
                    "input_sha256": self.summary["input_sha256"],
                    "files": {
                        name: hashlib.sha256(content).hexdigest() for name, content in files.items()
                    },
                },
                indent=2,
            )
            + "\n"
        ).encode()
        return files

    def write(self, output=OUTPUT, *, publish_docs=False):
        from src.evaluation.checkpoints import atomic_json

        files = self.files()
        run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        directory = Path(output) / run_id
        directory.mkdir(parents=True, exist_ok=False)
        for name, content in files.items():
            (directory / name).write_bytes(content)
        if publish_docs:
            generated = Path("docs/generated")
            generated.mkdir(parents=True, exist_ok=True)
            for name in ("DATASET_PROFILE_REPORT.md", "DATASET_PROFILES.md"):
                (generated / name).write_bytes(files[name])
        atomic_json(
            Path(output) / "latest_complete.json",
            {"run_id": run_id, "directory": run_id, "input_sha256": self.summary["input_sha256"]},
        )
        return {
            "status": "report_generated",
            **self.summary["counts"],
            "output": str(directory),
            "input_sha256": self.summary["input_sha256"],
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "--snapshot",
        type=Path,
        help="Saved compact dashboard sections or a report input.json.gz; no database access",
    )
    source.add_argument(
        "--target",
        choices=("hosted", "local-compose"),
        help="Read published database aggregates (default: hosted)",
    )
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument(
        "--publish-docs",
        action="store_true",
        help="Copy Markdown reports to ignored docs/generated/",
    )
    args = parser.parse_args()
    try:
        report = (
            DatasetReport.from_file(args.snapshot)
            if args.snapshot
            else DatasetReport.from_database(args.target or "hosted")
        )
        print(json.dumps(report.write(args.output, publish_docs=args.publish_docs), indent=2))
    except Exception as error:
        parser.exit(
            1,
            f"Dataset report failed ({type(error).__name__}); previous reports retained, private details omitted.\n",
        )


if __name__ == "__main__":
    main()
