"""Bounded, resumable metadata-review evidence; never download weights or run source code."""

import argparse
import gzip
import hashlib
import json
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from src.catalog.model_metadata import enrich_models
from src.catalog.reviews import dataset_reviews
from src.models.evidence import evidence_path, get_document

OUTPUT = Path("data/processed/metadata_review/evidence")
EXPAND = ["sha", "cardData", "gguf", "safetensors", "config", "private", "gated"]


class MetadataEvidence:
    """Collect exact-version documents with two workers, byte/time bounds and checkpoints."""

    def __init__(self, output=OUTPUT):
        self.output = Path(output)

    def collect_one(self, row):
        kind, repository, revision = row["kind"], row["repository"], row["revision"]
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository) or not re.fullmatch(
            r"[0-9a-f]{40}", revision
        ):
            raise ValueError("Evidence requires a supported immutable Hub identity")
        key = hashlib.sha256(f"{repository}@{revision}".encode()).hexdigest()
        path = self.output / kind / (key + ".json")
        if path.exists():
            return json.loads(path.read_text())
        retry = Retry(total=2, backoff_factor=1, status_forcelist=[429, 502, 503, 504])
        with requests.Session() as session:
            session.mount("https://", HTTPAdapter(max_retries=retry))
            session.headers["User-Agent"] = "agent-dashboard-metadata-review/1"
            prefix = "datasets/" if kind == "dataset" else ""
            base = f"https://huggingface.co/{prefix}{repository}/resolve/{revision}"
            api = f"https://huggingface.co/api/{'datasets' if kind == 'dataset' else 'models'}/{repository}/revision/{revision}"
            fields = (
                EXPAND + (["siblings"] if not row.get("license_reported") else [])
                if kind == "model"
                else ["sha", "cardData", "gated", "private", "description", "siblings"]
            )
            documents = {"metadata": get_document(session, api, {"expand": fields})}
            if documents["metadata"]["status"] == "too_large":
                documents["inventory_attempt"] = documents["metadata"]
                documents["metadata"] = get_document(
                    session, api, {"expand": ["sha", "private", "gated"]}
                )
            if documents["metadata"]["status"] == "available" and "text" in documents["metadata"]:
                try:
                    documents["metadata"]["json"] = json.loads(documents["metadata"].pop("text"))
                except ValueError:
                    documents["metadata"]["status"] = "invalid_json"
            metadata = documents["metadata"].get("json") or {}
            if documents["metadata"]["status"] == "available" and metadata.get("sha") != revision:
                raise ValueError("Pinned metadata revision mismatch")
            old_path = evidence_path(repository, revision)
            old = (
                json.loads(old_path.read_text()).get("documents", {})
                if kind == "model" and old_path.exists()
                else {}
            )
            if (
                kind == "dataset"
                or row.get("family_group") in {None, "", "Unreviewed"}
                or not row.get("license_reported")
            ):
                for name, filename in (("card", "README.md"), ("config", "config.json")):
                    if kind == "dataset" and name == "config":
                        continue
                    documents[name] = old.get(name) or get_document(session, f"{base}/{filename}")
            if kind == "model" and not row.get("license_reported"):
                names = [f.get("rfilename", "") for f in metadata.get("siblings", [])]
                license_name = next(
                    (
                        n
                        for n in names
                        if n.lower()
                        in {"license", "license.md", "license.txt", "licence", "license-model"}
                    ),
                    None,
                )
                if license_name:
                    documents["license"] = old.get("license") or get_document(
                        session, f"{base}/{license_name}"
                    )
            result = {
                "repository": repository,
                "revision": revision,
                "kind": kind,
                "retrieved_at": datetime.now(UTC).isoformat(),
                "documents": documents,
            }
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(result, ensure_ascii=True, indent=2) + "\n")
        temporary.replace(path)
        time.sleep(0.2)
        return result

    def collect(self, rows):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = []
            for number, value in enumerate(pool.map(self.collect_one, rows), 1):
                results.append(value)
                if number % 20 == 0 or number == len(rows):
                    print(f"Metadata evidence: {number}/{len(rows)}", flush=True)
        return results


def review_report(snapshot):
    """Report the exact saved catalog cohort using current revision-bound reviews."""
    from src.dashboard.datasets import configured_catalog

    catalog = configured_catalog(snapshot["sections"]["catalog"]["value"])
    records = enrich_models(catalog["records"])
    models = [r for r in records if r["kind"] == "model"]
    datasets = [r for r in records if r["kind"] == "dataset"]
    unknown = []
    for row in models:
        fields = (row.get("metadata_review") or {}).get("field_reviews") or {}
        missing = [
            key
            for key, value in {
                "family": row.get("family_group") not in {None, "", "Unreviewed"},
                "parameters": bool(row.get("parameter_count_reported")),
                "license": bool(row.get("license_reported")),
            }.items()
            if not value
        ]
        if missing:
            unknown.append(
                {
                    "repository": row["repository"],
                    "revision": row["revision"],
                    "missing": missing,
                    "field_reviews": {k: fields.get(k) for k in missing},
                }
            )
    reviews = [dataset_reviews().get(r["repository"], r["revision"]) for r in datasets]
    reviews = [r for r in reviews if r]
    decisions = Counter(r["decision"] for r in reviews)
    access = Counter(
        r.get("access_review", {}).get("status", "not_checked")
        for r in reviews
        if r["decision"] == "access_deferred"
    )
    return {
        "schema": "metadata-review-report-v1",
        "input_sha256": hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest(),
        "review_config_sha256": {
            name: hashlib.sha256(Path("config", name).read_bytes()).hexdigest()
            for name in (
                "model_metadata_reviews.json",
                "model_family_rules.json",
                "dataset_reviews.json",
            )
        },
        "generated_at": datetime.now(UTC).isoformat(),
        "scope": "Saved catalog versions joined to exact-version reviews. Ancestor evidence is not counted as additional catalog models. No evaluation approval, weight download or source-pin change.",
        "models": {
            "versions": len(models),
            **{
                k + "_missing": sum(k in r["missing"] for r in unknown)
                for k in ("family", "parameters", "license")
            },
        },
        "datasets": {
            "versions": len(datasets),
            "capabilities_pending": sum(
                r.get("capability_mapping", {}).get("status") == "pending" for r in reviews
            ),
            "decisions": dict(decisions),
            "access_clarification": dict(access),
            "follow_up_versions": sum(
                r["decision"] in {"needs_documentation", "access_deferred"} for r in reviews
            ),
        },
        "remaining_models": unknown,
        "dataset_reviews": [
            {
                k: r.get(k)
                for k in (
                    "repository",
                    "revision",
                    "decision",
                    "capability_mapping",
                    "access_review",
                    "documentation_findings",
                    "next_step",
                )
            }
            for r in reviews
            if r.get("access_review") or r.get("documentation_findings")
        ],
    }


def report_markdown(report):
    def cell(value):
        return str(value).replace("|", "\\|").replace("\n", " ")

    models, datasets = report["models"], report["datasets"]
    lines = [
        "# Metadata review report",
        "",
        "Generated: " + report["generated_at"],
        "",
        report["scope"],
        "",
        "## Model metadata",
        "",
        f"{models['versions']} catalog versions: {models['family_missing']} without a single supported family, {models['parameters_missing']} without a parameter declaration, and {models['license_missing']} without a license declaration.",
        "",
        "GGUF totals and Safetensors totals are reported artifact counts. They are not active-MoE counts, memory estimates, runtime tensor verification or parent-model sizes. Licenses are never inherited through family lineage. Mixed lineage and non-model artifacts may legitimately remain without a single family.",
        "",
        "| Model | Revision | Missing fields | Review findings |",
        "|---|---|---|---|",
    ]
    for r in report["remaining_models"]:
        notes = "; ".join(
            k + ": " + ((v or {}).get("reason") or "Exact-version review pending")
            for k, v in r["field_reviews"].items()
        )
        lines.append(
            "| "
            + " | ".join(
                map(cell, [r["repository"], r["revision"], ", ".join(r["missing"]), notes])
            )
            + " |"
        )
    lines += [
        "",
        "## Dataset metadata",
        "",
        f"{datasets['versions']} versions: {datasets['capabilities_pending']} capability mappings pending; {datasets['decisions'].get('needs_documentation', 0)} need documentation for a purpose decision; {datasets['decisions'].get('access_deferred', 0)} remain access-deferred. These groups overlap.",
        "",
        "Access-deferred breakdown: "
        + ", ".join(
            f"{key.replace('_', ' ')}: {n}"
            for key, n in sorted(datasets["access_clarification"].items())
        )
        + ".",
        "",
        "A training-reference disposition identifies the documented data format and inspected content. Outstanding provenance, reference, split and terms checks remain listed; it does not grant use permission or establish held-out benchmark suitability. Public metadata does not imply downloadable data. An anonymous HTTP 401 does not distinguish private, gated and source-identity restrictions.",
        "",
        "| Dataset | Revision | Disposition | Access findings | Documentation gaps |",
        "|---|---|---|---|---|",
    ]
    for r in report["dataset_reviews"]:
        lines.append(
            "| "
            + " | ".join(
                map(
                    cell,
                    [
                        r["repository"],
                        r["revision"],
                        r["decision"],
                        (r.get("access_review") or {}).get("reason", "Not recorded"),
                        ", ".join(
                            (r.get("documentation_findings") or {}).get("missing_fields", [])
                        ),
                    ],
                )
            )
            + " |"
        )
    lines += [
        "",
        "Regenerate with `python -m src.catalog.metadata_evidence --report-only --publish-report`. The saved catalog defines the cohort; review dates, pinned document URLs and hashes remain in the review configurations. Remaining unknowns are not zeros or inferred values.",
        "",
    ]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--snapshot", type=Path, default=Path("data/sample/dashboard_snapshot.json.gz")
    )
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument(
        "--report-only",
        action="store_true",
        help="Summarize current reviews without network requests",
    )
    parser.add_argument(
        "--publish-report", action="store_true", help="Write the review report to docs/generated/"
    )
    args = parser.parse_args()
    raw = args.snapshot.read_bytes()
    snapshot = json.loads(gzip.decompress(raw) if args.snapshot.suffix == ".gz" else raw)
    if args.report_only:
        report = review_report(snapshot)
        args.output.mkdir(parents=True, exist_ok=True)
        (args.output / "review_report.json").write_text(
            json.dumps(report, ensure_ascii=True, indent=2) + "\n"
        )
        if args.publish_report:
            generated = Path("docs/generated")
            generated.mkdir(parents=True, exist_ok=True)
            (generated / "METADATA_REVIEW_REPORT.md").write_text(report_markdown(report))
        print(json.dumps({"models": report["models"], "datasets": report["datasets"]}, indent=2))
        return
    records = enrich_models(snapshot["sections"]["catalog"]["value"]["records"])
    rows = []
    for row in records:
        review = (
            dataset_reviews().get(row["repository"], row["revision"])
            if row["kind"] == "dataset"
            else None
        )
        if (
            row["kind"] == "model"
            and (
                row.get("family_group") in {None, "", "Unreviewed"}
                or not row.get("parameter_count_reported")
                or not row.get("license_reported")
            )
        ) or (
            review
            and (
                review["decision"] in {"needs_documentation", "access_deferred"}
                or review.get("capability_mapping", {}).get("status") == "pending"
            )
        ):
            rows.append(row)
    values = MetadataEvidence(args.output).collect(rows)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "index.json").write_text(json.dumps(values, ensure_ascii=True, indent=2) + "\n")
    print(
        json.dumps(
            {
                "reviewed_versions": len(values),
                "models": sum(v["kind"] == "model" for v in values),
                "datasets": sum(v["kind"] == "dataset" for v in values),
            }
        )
    )


if __name__ == "__main__":
    main()
