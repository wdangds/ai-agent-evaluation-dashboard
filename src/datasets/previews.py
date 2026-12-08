"""Freeze catalog -> bounded content previews -> sealed run; every dataset has an outcome."""

import argparse
import importlib.metadata
import json
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from itertools import islice
from pathlib import Path, PurePosixPath

from huggingface_hub import HfApi, RepoFile

from src.catalog.discovery import revision
from src.config import PROJECT_ROOT
from src.datasets.artifacts import ArtifactCache
from src.datasets.preview_io import Budget, PreviewLimit, RangeFile, file_extension, read_file
from src.datasets.preview_metrics import profile_rows
from src.datasets.profiling import adapter_definitions
from src.datasets.sources import DatasetSource
from src.evaluation.checkpoints import atomic_json
from src.evaluation.execution_bundle import digest, sha256

CONFIG = PROJECT_ROOT / "config/dataset_previews.json"
OUTPUT = PROJECT_ROOT / "data/processed/dataset_previews"


def code_hash():
    return digest(
        {
            "formats": digest(adapter_definitions()),
            **{
                name: sha256(Path(__file__).with_name(name))
                for name in (
                    "previews.py",
                    "preview_io.py",
                    "preview_metrics.py",
                    "sources.py",
                    "profiling.py",
                )
            },
        }
    )


def validate_policy(policy):
    bounds = {
        "max_rows_per_dataset": (1, 1000),
        "max_files_per_dataset": (1, 4),
        "max_tree_entries": (1, 2000),
        "max_bytes_per_dataset": (1024, 32 * 1024**2),
        "max_bytes_per_run": (1024, 1024**3),
        "max_uncompressed_row_group_bytes": (1024, 128 * 1024**2),
        "workers": (1, 8),
    }
    for key, (low, high) in bounds.items():
        if type(policy.get(key)) is not int or not low <= policy[key] <= high:
            raise ValueError(f"Preview policy outside bounded limits: {key}")
    if not set(policy["supported_extensions"]) <= {
        ".parquet",
        ".json",
        ".jsonl",
        ".ndjson",
        ".csv",
        ".tsv",
        ".jsonl.gz",
        ".ndjson.gz",
        ".csv.gz",
        ".tsv.gz",
        ".json.gz",
    }:
        raise ValueError("Only passive supported formats are allowed")


def source_rows(snapshot):
    rows = [r for r in snapshot.get("records", []) if r["kind"] == "dataset"]
    if snapshot.get("state") != "ready" or not rows:
        raise ValueError("A complete retained catalog snapshot is required")
    if len({r["entry_id"] for r in rows}) != len(rows):
        raise ValueError("Duplicate dataset version")
    for row in rows:
        identity = {k: row[k] for k in ("kind", "repository", "revision")}
        if not revision(row["revision"]) or digest(identity) != row["entry_id"]:
            raise ValueError("Dataset input identity mismatch")
    return sorted(rows, key=lambda r: (r["repository"], r["revision"]))


def tokenizer_for_preview(spec=None):
    from tokenizers import Tokenizer

    spec = (
        spec or json.loads((PROJECT_ROOT / "config/dataset_bundle.json").read_text())["tokenizer"]
    )
    path, artifact = ArtifactCache(PROJECT_ROOT / "data/raw/dataset_profiles/cache").get(
        spec["url"], max_bytes=16 * 1024**2
    )
    return Tokenizer.from_file(str(path)), {"spec": spec, "sha256": artifact["sha256"]}


def preview_dataset(row, policy, budget, *, tokenizer=None, api=None, get=None):
    identity = {key: row[key] for key in ("entry_id", "repository", "revision")}
    result = {
        **identity,
        "status": "deferred",
        "reason": "not_attempted",
        "files": [],
        "coverage": "bounded_nonrandom_preview",
        "license_reported": row.get("license_reported"),
        "eligibility": "Unapproved; source terms, task suitability and reference semantics require review.",
    }
    if row.get("profile_status") == "profiled":
        return {
            **result,
            "status": "existing_full_profile",
            "reason": "Retained exact-version full-file evidence; not downloaded again.",
        }
    if row.get("access") == "gated":
        return {
            **result,
            "reason": "Publisher access approval required; anonymous content preview deferred.",
        }
    api = api or HfApi(token=False)
    deadline = time.monotonic() + 120
    try:
        source = DatasetSource.for_record(row)
        result["source_sha256"] = digest(source.definition())
        info = source.info(row["revision"], api=api, get=get)
        if info.sha != row["revision"]:
            raise ValueError("Metadata revision mismatch")
        if getattr(info, "private", None) is not False or getattr(info, "gated", None) is not False:
            return {
                **result,
                "reason": "Public ungated access was not confirmed at the pinned revision.",
            }
        tree = list(
            islice(
                source.tree(row["revision"], api=api, get=get),
                policy["max_tree_entries"] + 1,
            )
        )
        bounded = len(tree) > policy["max_tree_entries"]
        files = [
            f
            for f in tree[: policy["max_tree_entries"]]
            if isinstance(f, RepoFile)
            and source.includes(f.path)
            and file_extension(f.path) in policy["supported_extensions"]
            and PurePosixPath(f.path).name.lower()
            not in {
                "dataset_info.json",
                "dataset_infos.json",
                "config.json",
                "metadata.json",
                "stats.json",
            }
            and f.size > 0
        ]
        files.sort(
            key=lambda f: (
                0
                if file_extension(f.path)
                in {".parquet", ".jsonl", ".ndjson", ".jsonl.gz", ".ndjson.gz"}
                else 1,
                f.path,
            )
        )
        result.update(supported_files_observed=len(files), tree_listing_truncated=bounded)
        if not files:
            return {
                **result,
                "reason": "No supported data files found within the bounded pinned file listing.",
            }
        rows, errors, used = [], 0, 0
        for file in files[: policy["max_files_per_dataset"]]:
            if len(rows) >= policy["max_rows_per_dataset"] or time.monotonic() > deadline:
                break
            url = source.file_url(row["revision"], file.path)
            evidence = {
                "path": file.path,
                "url": url,
                "file_bytes_reported": file.size,
                "blob_id": file.blob_id,
                "status": "pending",
            }
            remote = RangeFile(
                url, file.size, budget, policy["max_bytes_per_dataset"] - used, deadline=deadline
            )
            try:
                observed, failures, metadata = read_file(
                    remote,
                    file.path,
                    policy["max_rows_per_dataset"] - len(rows),
                    policy["max_uncompressed_row_group_bytes"],
                )
                rows.extend(observed)
                errors += failures
                evidence.update(
                    status="previewed",
                    sampled_rows=len(observed),
                    parse_errors=failures,
                    **metadata,
                )
            except Exception as error:
                evidence.update(
                    status="deferred" if isinstance(error, PreviewLimit) else "error",
                    reason=str(error) if isinstance(error, PreviewLimit) else type(error).__name__,
                )
            finally:
                used += remote.used
                evidence.update(
                    requested_bytes=remote.used, byte_ranges=remote.observations, **remote.metadata
                )
                remote.close()
            result["files"].append(evidence)
        result["requested_bytes"] = used
        if not rows:
            if any(f.get("columns") for f in result["files"]):
                return {
                    **result,
                    "status": "schema_preview",
                    "reason": "Pinned file schema and footer inspected; row sampling deferred by recorded file limits.",
                }
            return {
                **result,
                "reason": "No rows obtained within access, parser and resource limits; inspect file outcomes.",
            }
        metrics = profile_rows(
            rows, parse_errors=errors, tokenizer=tokenizer, adapter=source.schema
        )
        result.update(
            status="sample_profiled",
            reason="Bounded content sample profiled; not a full scan or benchmark approval.",
            metrics=metrics,
            sample_sha256=digest(json.loads(json.dumps(rows, default=str))),
        )
        result["profile_id"] = digest(
            {
                "identity": identity,
                "policy": digest(policy),
                "code": code_hash(),
                "sample": result["sample_sha256"],
                "metrics": metrics,
                "files": result["files"],
            }
        )
        return result
    except Exception as error:
        return {**result, "status": "error", "reason": type(error).__name__}


def run(snapshot, *, policy_path=CONFIG, output=OUTPUT, use_tokens=True, cached=None):
    policy = json.loads(Path(policy_path).read_text())
    validate_policy(policy)
    rows = source_rows(snapshot)
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    directory = Path(output) / run_id
    directory.mkdir(parents=True, exist_ok=False)
    atomic_json(directory / "input.json", {"catalog_run_id": snapshot["run_id"], "datasets": rows})
    tokenizer, token_evidence = tokenizer_for_preview() if use_tokens else (None, None)
    budget = Budget(policy["max_bytes_per_run"])
    results = []
    cache = (
        {r["entry_id"]: r for r in (cached or {}).get("records", [])}
        if (cached or {}).get("policy_sha256") == digest(policy)
        and (cached or {}).get("code_sha256") == code_hash()
        else {}
    )
    with ThreadPoolExecutor(max_workers=policy["workers"]) as pool:
        futures = {}
        for row in rows:
            old = cache.get(row["entry_id"])
            if (
                old
                and old["status"] == "sample_profiled"
                and (cached or {}).get("tokenizer") == token_evidence
                and old.get("source_sha256") == digest(DatasetSource.for_record(row).definition())
            ):
                results.append({**old, "reused_from_run": cached["run_id"]})
            else:
                futures[pool.submit(preview_dataset, row, policy, budget, tokenizer=tokenizer)] = (
                    row
                )
        for future in as_completed(futures):
            value = future.result()
            results.append(value)
            atomic_json(directory / (value["entry_id"] + ".json"), value)
            print(f"{value['repository']}@{value['revision'][:8]}: {value['status']}", flush=True)
    payload = {
        "schema": "agent-dataset-previews-v1",
        "run_id": run_id,
        "observed_at": datetime.now(UTC).isoformat(),
        "status": "complete",
        "catalog_run_id": snapshot["run_id"],
        "input_sha256": digest(rows),
        "expected_entry_ids": sorted(r["entry_id"] for r in rows),
        "policy": policy,
        "policy_sha256": digest(policy),
        "code_sha256": code_hash(),
        "tokenizer": token_evidence,
        "versions": {
            name: importlib.metadata.version(name) for name in ("pyarrow", "requests", "tokenizers")
        },
        "records": sorted(results, key=lambda r: r["entry_id"]),
        "counts": dict(Counter(r["status"] for r in results)),
        "requested_content_bytes": budget.used,
        "limitations": [
            "Every retained dataset version has an outcome. Complete means inventory processing completed, not every dataset passed.",
            "Samples are bounded nonrandom file prefixes, not unbiased dataset estimates or held-out evaluation data.",
            "Generic parsing is not schema-specific validation, answer verification or benchmark eligibility.",
            "Only aggregates, column names and byte-range hashes are published; no row contents or examples.",
            "Diagnostic input/token metrics use recognized field patterns and the pinned profiling tokenizer without a model chat template; they are not interchangeable with schema-specific full-file measurements.",
        ],
    }
    report = {**payload, "report_sha256": digest(payload)}
    atomic_json(directory / "report.json", report)
    return directory / "report.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--policy", type=Path, default=CONFIG)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--skip-tokens", action="store_true")
    args = parser.parse_args()
    path = run(
        json.loads(args.snapshot.read_text()),
        policy_path=args.policy,
        output=args.output,
        use_tokens=not args.skip_tokens,
    )
    report = json.loads(path.read_text())
    print(
        json.dumps(
            {
                "report": str(path),
                "counts": report["counts"],
                "requested_content_bytes": report["requested_content_bytes"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
