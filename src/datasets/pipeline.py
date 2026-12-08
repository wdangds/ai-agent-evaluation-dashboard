"""Profile datasets with an explicit catalog or reviewed-file scope.

Catalog is the project default and resolves every retained dataset version at run
start. Reviewed scope reuses configured schema/reference checks. Offline catalog
mode replays sealed reports; offline reviewed mode rescans cached source files.
"""

import argparse
import csv
import hashlib
import importlib.metadata
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from itertools import combinations
from pathlib import Path

from src.config import PROJECT_ROOT
from src.datasets.artifacts import ArtifactCache, digest_file
from src.datasets.profiling import (
    adapter_definitions,
    adapter_spec,
    fingerprint,
    load_references,
    profile_file,
    reference_spec,
)
from src.datasets.sources import DatasetBundle, DatasetSource

DEFAULT_BUNDLE = PROJECT_ROOT / "config/dataset_bundle.json"


def validate_bundle(bundle):
    bundle = DatasetBundle(bundle).reviewed()
    seen_sources, seen_units = set(), set()
    for source in bundle["sources"]:
        if source.get("repository"):
            DatasetSource.from_config(source)
        if source["source_key"] in seen_sources:
            raise ValueError("Duplicate source key")
        seen_sources.add(source["source_key"])
        if len(source["revision"]) != 40 or any(
            c not in "0123456789abcdef" for c in source["revision"]
        ):
            raise ValueError("Sources require immutable full commit SHAs")
        if source.get("units"):
            if (
                not source.get("content_download_allowed")
                or not source.get("license_evidence", {}).get("sha256")
                or not source.get("license_evidence", {}).get("license")
            ):
                raise ValueError("Content source lacks pinned license evidence/review")
            if source.get("purpose") not in ("training", "evaluation", "both"):
                raise ValueError("Content source requires an explicit purpose")
        for unit in source.get("units", []):
            key = unit["unit_key"]
            if (
                not key
                or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789_-" for c in key)
                or key in seen_units
            ):
                raise ValueError("Invalid or duplicate unit key")
            seen_units.add(key)
            if source["revision"] not in unit["url"]:
                raise ValueError("Input URL is not revision-pinned")
            references = reference_spec(unit)
            if references and source["revision"] not in references["url"]:
                raise ValueError("Gold URL is not revision-pinned")
            adapter_spec(unit["adapter"])
    if not seen_units:
        raise ValueError("Bundle contains no content units")


def code_hash():
    digest = hashlib.sha256()
    for name in ("pipeline.py", "profiling.py", "artifacts.py", "sources.py"):
        digest.update((Path(__file__).parent / name).read_bytes())
    digest.update(json.dumps(adapter_definitions(), sort_keys=True).encode())
    return digest.hexdigest()


def write_reports(report, directory):
    (directory / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    fields = [
        "canonical_id",
        "unit_key",
        "purpose",
        "status",
        "rows_seen",
        "valid_rows",
        "invalid_rows",
        "duplicate_initial_input_rows",
        "reference_coverage",
        "input_tokens_p95",
    ]
    with (directory / "summary.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for unit in report["units"]:
            metrics = unit.get("metrics", {})
            writer.writerow(
                {
                    "canonical_id": unit["canonical_id"],
                    "unit_key": unit["unit_key"],
                    "purpose": unit["purpose"],
                    "status": unit["status"],
                    **{key: metrics.get(key) for key in fields[4:-1]},
                    "input_tokens_p95": metrics.get("distributions", {})
                    .get("initial_input_tokens", {})
                    .get("p95"),
                }
            )
    lines = [
        f"# Dataset bundle {report['bundle_id']}",
        "",
        f"Run: `{report['run_id']}`; status: **{report['status']}**.",
        "",
        "Complete scans of selected files; these counts are not whole-benchmark totals. Training sources remain training data. No benchmark model scores are computed.",
        "",
        "| Benchmark | Unit | Purpose | Rows | Invalid | Duplicate inputs | Reference coverage | Status |",
        "|---|---|---|---:|---:|---:|---:|---|",
    ]
    for unit in report["units"]:
        m = unit.get("metrics", {})
        lines.append(
            f"| {unit['canonical_id']} | {unit['unit_key']} | {unit['purpose']} | {m.get('rows_seen', 'unknown')} | {m.get('invalid_rows', 'unknown')} | {m.get('duplicate_initial_input_rows', 'unknown')} | {m.get('reference_coverage', 'unknown')} | {unit['status']} |"
        )
        if "metrics" in unit:
            sheet = [
                f"# {unit['unit_key']}",
                "",
                f"Canonical benchmark: {unit['canonical_id']}; purpose: {unit['purpose']}; revision: `{unit['spec']['revision']}`.",
                "",
                f"Source: {unit['spec']['url']}",
                "",
                "Coverage: full scan of this selected source file. Reference presence does not verify answer correctness. Model evaluation eligibility remains unapproved.",
                "",
                "```json",
                json.dumps(unit["metrics"], indent=2),
                "```",
                "",
                "See the bundle report for provenance, metric definitions and limitations.",
            ]
            (directory / unit["unit_key"] / "data_sheet.md").write_text("\n".join(sheet) + "\n")
    lines += [
        "",
        "## Measurement definitions",
        "",
        *[f"- {value}" for value in report["definitions"]],
        "",
        "## Sources",
        "",
    ]
    for source in report["sources"]:
        lines.append(
            f"- {source['source_key']}: {source['status']}; {source.get('metadata_url', '')}"
        )
    lines += [
        "",
        "## Lengths and task structure",
        "",
        "Token lengths are diagnostic initial-input lengths, not rendered model contexts.",
        "",
        "| Unit | Input tokens p50 | Input tokens p95 | Input tokens max | Tools p50 | Record duplicates |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for unit in report["units"]:
        if "metrics" not in unit:
            continue
        metrics = unit["metrics"]
        tokens = metrics["distributions"]["initial_input_tokens"]
        lines.append(
            f"| {unit['unit_key']} | {tokens['p50']} | {tokens['p95']} | {tokens['max']} | {metrics['distributions']['tool_count']['p50']} | {metrics['duplicate_record_rows']} |"
        )
    lines += ["", "## Quality findings", ""]
    for unit in report["units"]:
        if unit.get("metrics", {}).get("issues"):
            lines.append(
                f"- {unit['unit_key']}: `{json.dumps(unit['metrics']['issues'], sort_keys=True)}`. Row positions are retained in its issues.jsonl file."
            )
    lines += ["", "## Exact initial-input overlap", ""]
    for overlap in report["overlaps"]:
        lines.append(
            f"- {overlap['left']} vs {overlap['right']}: {overlap['shared_unique_initial_inputs']} shared unique normalized initial inputs. This test does not measure near-duplicate or semantic overlap."
        )
    lines += ["", "## Scope and limitations", "", *[f"- {item}" for item in report["limitations"]]]
    (directory / "report.md").write_text("\n".join(lines) + "\n")


def run_bundle(bundle_path, cache_dir, output_dir, *, offline=False, workers=2, skip_tokens=False):
    """Reviewed-file engine; catalog scope dispatches to the shared full-profile flow."""
    bundle = DatasetBundle.load(bundle_path).reviewed()
    validate_bundle(bundle)
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    directory = Path(output_dir) / run_id
    directory.mkdir(parents=True, exist_ok=False)
    (directory / "bundle.json").write_bytes(Path(bundle_path).read_bytes())
    snapshot = directory / "profiler_source"
    snapshot.mkdir()
    for name in ("pipeline.py", "profiling.py", "artifacts.py", "profile_store.py", "sources.py"):
        (snapshot / name).write_bytes((Path(__file__).parent / name).read_bytes())
    (snapshot / "dataset_formats.json").write_text(
        json.dumps(adapter_definitions(), indent=2) + "\n"
    )
    source_evidence = directory / "source_evidence"
    source_evidence.mkdir()
    cache = ArtifactCache(cache_dir, offline=offline)
    tokenizer, tokenizer_artifact = None, None
    profiler_hash = code_hash()
    report = {
        "run_id": run_id,
        "artifact_directory": str(directory.resolve()),
        "bundle_id": bundle["bundle_id"],
        "bundle_sha256": digest_file(bundle_path),
        "profiler_sha256": profiler_hash,
        "started_at": datetime.now(UTC).isoformat(),
        "status": "running",
        "offline_replay": offline,
        "tokenizer": {"spec": bundle["tokenizer"], "artifact": tokenizer_artifact},
        "versions": {
            name: importlib.metadata.version(name)
            for name in ("requests", "tokenizers", "sqlalchemy")
        },
        "sources": [],
        "units": [],
        "overlaps": [],
        "definitions": [
            "Initial input = canonical JSON of messages before the first assistant response plus parsed tool definitions, excluding system prose. Token lengths use the pinned tokenizer without special/chat-template tokens; they do not establish model context fit.",
            "Conversation characters = system text plus every parsed message's content, including reference responses. Glaive roles are recovered heuristically from transcript markers.",
            "Input duplicates/overlap hash NFC text with collapsed whitespace, sorted object keys and preserved list order; exact initial-input equality is not proof of training contamination. Record duplicates use the full source row except its id.",
            "Reference coverage denominator = structurally valid rows. References use a configured answer-file ID join, an explicit no-call rule, or assistant-response presence. Presence does not verify answer correctness.",
            "Schema validation checks container/message/tool structure and required-argument definitions. It does not execute functions, check tool availability or establish official benchmark pass rates.",
            "Native IDs are retained when declared by the schema; other records use revision-bound source-row positions. Unknown statistics are null, never inferred zero.",
        ],
        "limitations": [
            "Only manifest-selected files are profiled; the broader discovery catalog remains unreviewed.",
            "Languages and dataset purposes are publisher labels; no language detector or near-duplicate search is applied.",
            "Dataset code and generated tools are never executed. Benchmark-specific scoring, model-training exposure and semantic answer validation remain separate work.",
            "Metadata-only and gated sources are counted separately from successfully profiled canonical datasets.",
        ],
    }
    tokenizer_failed = False
    if not skip_tokens:
        try:
            from tokenizers import Tokenizer

            path, tokenizer_artifact = cache.get(bundle["tokenizer"]["url"])
            tokenizer = Tokenizer.from_file(str(path))
            report["tokenizer"]["artifact"] = tokenizer_artifact
        except Exception as error:
            tokenizer_failed = True
            report["tokenizer"]["error"] = str(error)
    tasks = []
    for source in bundle["sources"]:
        observation = {
            "source_key": source["source_key"],
            "canonical_id": source["canonical_id"],
            "metadata_url": source["metadata_url"],
            "revision": source["revision"],
        }
        try:
            print(f"Metadata: {source['source_key']}", flush=True)
            metadata_path, artifact = cache.get(
                source["metadata_url"], refresh=True, max_bytes=8 * 1024 * 1024
            )
            metadata = json.loads(metadata_path.read_text())
            (source_evidence / f"{source['source_key']}_pinned.json").write_bytes(
                metadata_path.read_bytes()
            )
            if metadata.get("sha") != source["revision"]:
                raise ValueError("Metadata revision differs from pinned source")
            observation["metadata_artifact"] = artifact
            observation["publisher_card_metadata"] = metadata.get("cardData")
            if source.get("head_metadata_url"):
                head_path, head_artifact = cache.get(
                    source["head_metadata_url"], refresh=True, max_bytes=8 * 1024 * 1024
                )
                head = json.loads(head_path.read_text())
                (source_evidence / f"{source['source_key']}_head.json").write_bytes(
                    head_path.read_bytes()
                )
                if not isinstance(head.get("sha"), str):
                    raise ValueError("Latest metadata has no revision")
                observation.update(
                    head_revision=head["sha"],
                    revision_update_available=head["sha"] != source["revision"],
                    head_metadata_artifact=head_artifact,
                )
            if not source.get("units"):
                observation.update(status="metadata_only", reason=source["metadata_only_reason"])
            elif metadata.get("private") or metadata.get("gated") not in (False, None):
                observation.update(
                    status="deferred_access", reason="Public ungated content required"
                )
            else:
                evidence = source["license_evidence"]
                _, proof = cache.get(
                    evidence["url"], expected=evidence["sha256"], max_bytes=2 * 1024 * 1024
                )
                observation.update(status="ready", license_evidence=proof, license_review=evidence)
                tasks.extend((source, unit) for unit in source["units"])
        except Exception as error:
            observation.update(status="error", error_type=type(error).__name__, error=str(error))
        if observation["status"] in ("error", "deferred_access"):
            for unit in source.get("units", []):
                report["units"].append(
                    {
                        "canonical_id": source["canonical_id"],
                        "unit_key": unit["unit_key"],
                        "purpose": source["purpose"],
                        "status": "error",
                        "coverage": "unknown_or_incomplete",
                        "error": "Source metadata/access/evidence stage failed; see source observation.",
                    }
                )
        report["sources"].append(observation)

    input_sets = {}

    def process(source, unit):
        local_cache = ArtifactCache(cache_dir, offline=offline)
        base = {
            "canonical_id": source["canonical_id"],
            "unit_key": unit["unit_key"],
            "purpose": source["purpose"],
        }
        try:
            print(f"Profile: {unit['unit_key']}", flush=True)
            path, input_artifact = local_cache.get(unit["url"], expected=unit.get("sha256"))
            gold, gold_artifact = None, None
            references = reference_spec(unit)
            if references:
                gold_path, gold_artifact = local_cache.get(
                    references["url"], expected=references.get("sha256")
                )
                gold = load_references(gold_path, references)
            stats, hashes = profile_file(
                path, unit, directory / unit["unit_key"], tokenizer=tokenizer, gold=gold
            )
            spec = {
                **unit,
                "source_key": source["source_key"],
                "revision": source["revision"],
                **(
                    {
                        "repository": DatasetSource.from_config(source).repository,
                        "source": DatasetSource.from_config(source).definition(),
                    }
                    if source.get("repository")
                    else {}
                ),
                "license": source["license_evidence"]["license"],
                "languages_reported": source.get("languages_reported"),
            }
            bindings = {
                "spec": spec,
                "input": input_artifact["sha256"],
                "gold": gold_artifact["sha256"] if gold_artifact else None,
                "profiler": profiler_hash,
                "tokenizer": tokenizer_artifact["sha256"] if tokenizer_artifact else None,
            }
            quality_pass = (
                stats["invalid_rows"] == 0
                and stats["duplicate_id_rows"] == 0
                and not stats["issues"]
                and not stats["orphan_gold_ids"]
            )
            base.update(
                profile_id=fingerprint(bindings),
                spec=spec,
                metrics=stats,
                input_sha256=input_artifact["sha256"],
                gold_sha256=bindings["gold"],
                artifacts={"input": input_artifact, "gold": gold_artifact},
                status="validated" if quality_pass else "needs_review",
                coverage="complete_selected_file",
            )
            return base, hashes
        except Exception as error:
            base.update(
                status="error",
                error_type=type(error).__name__,
                error=str(error),
                coverage="unknown_or_incomplete",
            )
            return base, set()

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(process, source, unit) for source, unit in tasks]
        for future in as_completed(futures):
            unit, hashes = future.result()
            report["units"].append(unit)
            if "profile_id" in unit:
                input_sets[unit["unit_key"]] = hashes
            print(f"{unit['unit_key']}: {unit['status']}", flush=True)
    report["units"].sort(key=lambda item: item["unit_key"])
    for left, right in combinations(sorted(input_sets), 2):
        overlap = len(input_sets[left] & input_sets[right])
        report["overlaps"].append(
            {
                "left": left,
                "right": right,
                "unique_initial_inputs_left": len(input_sets[left]),
                "unique_initial_inputs_right": len(input_sets[right]),
                "shared_unique_initial_inputs": overlap,
            }
        )
    errors = tokenizer_failed or any(
        item["status"] in ("error", "deferred_access")
        for item in report["sources"] + report["units"]
    )
    findings = any(item["status"] == "needs_review" for item in report["units"])
    report.update(
        status="failed" if errors else ("completed_with_findings" if findings else "completed"),
        completed_at=datetime.now(UTC).isoformat(),
    )
    report["coverage"] = {
        "canonical_catalog_entries": len({source["canonical_id"] for source in bundle["sources"]}),
        "profiled_canonical_datasets": len(
            {unit["canonical_id"] for unit in report["units"] if "profile_id" in unit}
        ),
        "profiled_units": len(input_sets),
        "planned_units": sum(len(source.get("units", [])) for source in bundle["sources"]),
    }
    write_reports(report, directory)
    return report, directory


def invoke_flow(operation, **options):
    """Use the existing Prefect lifecycle, keeping its local state inside the project."""
    from prefect.settings import PREFECT_HOME, PREFECT_SERVER_ANALYTICS_ENABLED, temporary_settings

    with temporary_settings(
        {
            PREFECT_HOME: PROJECT_ROOT / "data/processed/prefect",
            PREFECT_SERVER_ANALYTICS_ENABLED: False,
        }
    ):
        return operation(**options)


def catalog_command(args, parser):
    """Catalog mode always uses the shared full-file scanner or a sealed-report replay."""
    from src.datasets import full_profiles, preview_store
    from src.orchestration.profiles import full_profile_flow

    if args.load_db:
        parser.error("Catalog publication uses --target local-compose/hosted, not --load-db")
    if args.workers is not None:
        parser.error(
            "--workers applies to reviewed files; catalog workers are configured in dataset_full_profiles.json"
        )
    output = args.output_dir or full_profiles.OUTPUT
    report = args.load_report
    if args.offline and report is None:
        pointer = output / "latest_complete.json"
        if not pointer.is_file():
            parser.error(
                "Offline catalog mode needs a saved full-profile report: use --report PATH, or --scope reviewed --offline for cached reviewed files. No sources were requested."
            )
        report = Path(json.loads(pointer.read_text())["report_path"])
    if args.snapshot and report:
        parser.error("Choose --snapshot to scan a catalog or --report to replay its frozen results")
    if report:
        if not report.is_file():
            parser.error("Saved full-profile report does not exist")
        saved = json.loads(report.read_text())
        preview_store.validate(saved)
        if saved.get("policy", {}).get("profiling_mode") != "full":
            parser.error(
                "Catalog replay requires a full-profile report, not a sample or reviewed-file report"
            )
    target = args.target or "none"
    if target == "none" and not args.snapshot and not report:
        parser.error(
            "Catalog mode needs --snapshot PATH or --target local-compose/hosted. Use --scope reviewed for configured selected files."
        )
    if args.init_db and target == "none":
        parser.error("--init-db requires --target local-compose/hosted")
    print(
        "Scope: catalog · "
        + (
            "replaying saved full-profile evidence; no source requests"
            if report
            else "all retained dataset versions; full supported-file scans"
        ),
        flush=True,
    )
    result = invoke_flow(
        full_profile_flow,
        target=target,
        snapshot_path=str(args.snapshot) if args.snapshot else None,
        bundle_path=str(args.bundle),
        policy_path=str(args.policy) if args.policy else None,
        output=str(output),
        report_path=str(report) if report else None,
        use_tokens=not args.skip_tokens,
        init_db=args.init_db,
    )
    print(json.dumps({"scope": "catalog", **result}, indent=2))
    if args.strict and any(
        key != "full_profiled" and count for key, count in result["counts"].items()
    ):
        raise SystemExit(2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--bundle",
        type=Path,
        default=DEFAULT_BUNDLE,
        help="Dynamic catalog registry and optional reviewed source overrides",
    )
    parser.add_argument(
        "--scope",
        choices=("catalog", "reviewed"),
        help="Defaults to the bundle's declared scope (catalog for the project registry)",
    )
    parser.add_argument(
        "--target",
        choices=("none", "local-compose", "hosted"),
        help="Publish through the existing Prefect flow; catalog mode also reads its inventory from this database",
    )
    parser.add_argument(
        "--snapshot",
        type=Path,
        help="Frozen catalog snapshot or full-profile input.json for catalog scope",
    )
    parser.add_argument("--policy", type=Path, help="Full-file scan policy for catalog scope")
    parser.add_argument(
        "--cache-dir", type=Path, default=PROJECT_ROOT / "data/raw/dataset_profiles/cache"
    )
    parser.add_argument(
        "--output-dir",
        "--output",
        type=Path,
        help="Run outputs; defaults to the selected scope’s directory",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="No source requests: replay a saved catalog report, or rescan cached reviewed files",
    )
    parser.add_argument("--skip-tokens", action="store_true")
    parser.add_argument(
        "--workers",
        type=int,
        help="Reviewed-file workers (default 2); catalog uses its scan policy",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Nonzero exit for data-quality findings as well as extraction failures",
    )
    parser.add_argument("--load-db", action="store_true")
    parser.add_argument(
        "--init-db",
        action="store_true",
        help="Apply the additive profiling migration before loading",
    )
    parser.add_argument(
        "--load-report",
        "--report",
        type=Path,
        help="Replay a saved report for the selected scope without requesting source data",
    )
    args = parser.parse_args()
    args.scope = args.scope or DatasetBundle.load(args.bundle).default_scope
    if args.scope == "catalog":
        try:
            catalog_command(args, parser)
        except Exception as error:
            parser.exit(
                1,
                f"Catalog profiling failed ({type(error).__name__}); previous evidence retained. No private connection details were printed.\n",
            )
        return
    if args.snapshot or args.policy:
        parser.error("--snapshot and --policy belong to catalog scope")
    args.output_dir = args.output_dir or PROJECT_ROOT / "data/processed/dataset_profiles"
    args.workers = args.workers if args.workers is not None else 2
    print("Scope: reviewed · configured source files and schema/reference checks", flush=True)
    if args.target is not None:
        if args.load_db:
            parser.error("Use --target or legacy --load-db, not both")
        from src.orchestration.dataset_flow import dataset_bundle_flow

        result = invoke_flow(
            dataset_bundle_flow,
            bundle_path=str(args.bundle),
            cache_dir=str(args.cache_dir),
            output_dir=str(args.output_dir),
            target=args.target,
            offline=args.offline,
            workers=args.workers,
            skip_tokens=args.skip_tokens,
            init_db=args.init_db,
            report_path=str(args.load_report) if args.load_report else None,
        )
        print(json.dumps({"scope": "reviewed", **result}, indent=2))
        return
    if not 1 <= args.workers <= 8:
        parser.error("--workers must be 1..8")
    if (args.init_db or args.load_report) and not args.load_db:
        parser.error("--init-db and --load-report require --load-db")
    if args.load_report:
        report, directory = json.loads(args.load_report.read_text()), args.load_report.parent
    else:
        report, directory = run_bundle(
            args.bundle,
            args.cache_dir,
            args.output_dir,
            offline=args.offline,
            workers=args.workers,
            skip_tokens=args.skip_tokens,
        )
    if args.load_db:
        from src.datasets.profile_store import initialize, persist
        from src.db import get_engine

        engine = get_engine()
        if args.init_db:
            initialize(engine)
        persist(engine, report)
        print("Database transaction committed")
    # Promote only after successful optional DB persistence; a failed run cannot hide the last complete one.
    if not args.load_report and report["status"] != "failed":
        pointer = args.output_dir / "latest_complete.json"
        temporary = pointer.with_name(f".latest_{report['run_id']}.tmp")
        temporary.write_text(
            json.dumps(
                {
                    "run_id": report["run_id"],
                    "report_path": str(directory / "report.json"),
                    "status": report["status"],
                },
                indent=2,
            )
            + "\n"
        )
        temporary.replace(pointer)
    print(f"Status: {report['status']}; report: {directory / 'report.md'}")
    raise SystemExit(
        1
        if report["status"] == "failed"
        else (2 if args.strict and report["status"] != "completed" else 0)
    )


if __name__ == "__main__":
    main()
