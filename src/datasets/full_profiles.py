"""Automatically profile all rows in the complete supported-file manifest for each catalog version."""

import importlib.metadata
import json
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from itertools import islice
from pathlib import Path, PurePosixPath

from huggingface_hub import HfApi, RepoFile

from src.config import PROJECT_ROOT
from src.datasets.full_io import DownloadGate, download, scan_file
from src.datasets.full_metrics import FullMetrics
from src.datasets.preview_io import Budget, PreviewLimit, file_extension
from src.datasets.previews import tokenizer_for_preview
from src.datasets.profiling import adapter_definitions
from src.datasets.sources import BUNDLE, DatasetBundle, DatasetSource
from src.evaluation.checkpoints import atomic_json
from src.evaluation.execution_bundle import digest, sha256

CONFIG = PROJECT_ROOT / "config/dataset_full_profiles.json"
OUTPUT = PROJECT_ROOT / "data/processed/dataset_full_profiles"
COMPLETE = {"full_profiled", "full_profiled_with_findings"}


def code_hash():
    return digest(
        {
            "formats": digest(adapter_definitions()),
            **{
                name: sha256(Path(__file__).with_name(name))
                for name in (
                    "full_profiles.py",
                    "full_io.py",
                    "full_metrics.py",
                    "preview_metrics.py",
                    "sources.py",
                    "profiling.py",
                )
            },
        }
    )


def validate_policy(policy):
    for key in (
        "workers",
        "max_tree_entries",
        "max_bytes_per_file",
        "max_bytes_per_dataset",
        "max_bytes_per_run",
        "max_seconds_per_dataset",
        "max_seconds_per_run",
        "max_decompressed_bytes_per_file",
        "max_uncompressed_row_group_bytes",
        "max_record_bytes",
        "max_columns",
        "batch_rows",
    ):
        if type(policy.get(key)) is not int or policy[key] < 1:
            raise ValueError(f"Invalid full scan policy: {key}")
    if policy["workers"] > 4 or policy["batch_rows"] > 1024:
        raise ValueError("Full scan worker/batch memory limit exceeded")
    allowed = json.loads((PROJECT_ROOT / "config/dataset_previews.json").read_text())[
        "supported_extensions"
    ]
    if not set(policy["supported_extensions"]) <= set(allowed):
        raise ValueError("Unsupported executable or passive format")


def select_manifest(tree, policy, source=None):
    selected, excluded, unsupported = [], [], []
    for item in tree:
        if not isinstance(item, RepoFile):
            continue
        path = PurePosixPath(item.path)
        if (
            (source and not source.includes(item.path))
            or path.name.lower() in policy["excluded_basenames"]
            or any(part.lower() in policy["excluded_directories"] for part in path.parts[:-1])
        ):
            excluded.append(item.path)
        elif file_extension(item.path) in policy["supported_extensions"]:
            selected.append({"path": item.path, "size_bytes": item.size, "blob_id": item.blob_id})
        elif path.suffix.lower() not in {
            ".md",
            ".txt",
            ".py",
            ".yml",
            ".yaml",
            ".gitignore",
            ".gitattributes",
            "",
        }:
            unsupported.append(item.path)
    return sorted(selected, key=lambda f: f["path"]), sorted(excluded), sorted(unsupported)


def full_dataset(
    row,
    policy,
    budget,
    *,
    tokenizer=None,
    api=None,
    get=None,
    run_deadline=None,
    workspace=None,
    gate=None,
):
    result = {
        **{k: row[k] for k in ("entry_id", "repository", "revision")},
        "status": "deferred",
        "reason": "not_attempted",
        "files": [],
        "coverage": "full_manifest_attempt",
        "complete_scan": False,
        "license_reported": row.get("license_reported"),
        "eligibility": "Unapproved; source terms, task suitability and reference semantics require review.",
    }
    if row.get("access") == "gated" or row.get("gated") not in (False, None):
        result["reason"] = "Gated source; anonymous full scan unavailable."
        return result
    deadline = min(
        time.monotonic() + policy["max_seconds_per_dataset"], run_deadline or float("inf")
    )
    metrics = None
    try:
        if time.monotonic() >= deadline:
            raise PreviewLimit("run_time_limit")
        api = api or HfApi(token=False)
        source = DatasetSource.for_record(row)
        result["source_sha256"] = digest(source.definition())
        info = source.info(row["revision"], api=api, get=get)
        if info.sha != row["revision"]:
            raise ValueError("Pinned revision mismatch")
        if info.private is not False or info.gated is not False:
            result["reason"] = (
                "Anonymous public/ungated access was not confirmed at the pinned revision."
            )
            return result
        tree = list(
            islice(
                source.tree(row["revision"], api=api, get=get),
                policy["max_tree_entries"] + 1,
            )
        )
        if len(tree) > policy["max_tree_entries"]:
            raise PreviewLimit("repository_tree_limit")
        manifest, excluded, unsupported = select_manifest(tree, policy, source)
        result.update(
            manifest=manifest,
            manifest_sha256=digest(manifest),
            tree_complete=True,
            excluded_files=excluded,
            unsupported_files=unsupported,
            manifest_file_count=len(manifest),
            manifest_bytes=sum(f["size_bytes"] for f in manifest),
        )
        if not manifest:
            result["reason"] = "No supported non-metadata data files in the complete pinned tree."
            return result
        if result["manifest_bytes"] > policy["max_bytes_per_dataset"]:
            raise PreviewLimit("dataset_size_limit")
        if any(f["size_bytes"] > policy["max_bytes_per_file"] for f in manifest):
            raise PreviewLimit("file_size_limit")
        with tempfile.TemporaryDirectory(prefix="dataset-full-") as temporary:
            directory = Path(temporary)
            state_directory = Path(workspace) if workspace else directory
            state_directory.mkdir(parents=True, exist_ok=True)
            metrics = FullMetrics(
                state_directory / "counts.sqlite", policy, tokenizer, adapter=source.schema
            )
            result["files"] = metrics.resume(result["manifest_sha256"])
            completed = {f["path"] for f in result["files"]}
            result["resumed_file_count"] = len(completed)
            try:
                for file in manifest:
                    if file["path"] in completed:
                        continue
                    evidence = {
                        **file,
                        "url": source.file_url(row["revision"], file["path"]),
                        "status": "pending",
                        "entire_file_scanned": False,
                    }
                    result["files"].append(evidence)
                    if time.monotonic() > deadline:
                        raise PreviewLimit("dataset_time_limit")
                    path = directory / "content"
                    try:
                        evidence.update(
                            download(
                                evidence["url"],
                                file["size_bytes"],
                                path,
                                budget,
                                deadline,
                                gate=gate,
                            )
                        )
                        evidence.update(scan_file(path, file["path"], metrics, policy, deadline))
                        evidence["status"] = "scanned"
                        metrics.checkpoint(result["manifest_sha256"], result["files"])
                    except Exception as error:
                        evidence.update(
                            status="incomplete",
                            reason=str(error)
                            if isinstance(error, PreviewLimit)
                            else type(error).__name__,
                        )
                        metrics.rollback(result["manifest_sha256"])
                        raise
                    finally:
                        path.unlink(missing_ok=True)
                result["metrics"] = metrics.result()
            finally:
                # Preserve explicitly partial aggregates after any interrupted file scan.
                if "metrics" not in result:
                    result["metrics"] = metrics.result()
                metrics.close()
        result.update(
            status="full_profiled_with_findings"
            if result["metrics"]["parse_errors"]
            else "full_profiled",
            complete_scan=True,
            coverage="all_rows_all_supported_manifest_files",
            reason="Every supported file in the automatic manifest was downloaded and scanned to EOF. Generic structure and answer semantics remain unapproved.",
        )
        result["profile_id"] = digest(
            {
                "source": row["entry_id"],
                "manifest": result["manifest_sha256"],
                "policy": digest(policy),
                "code": code_hash(),
                "metrics": result["metrics"],
                "files": result["files"],
            }
        )
    except PreviewLimit as error:
        result["reason"] = str(error)
    except Exception as error:
        result.update(status="error", reason=type(error).__name__)
    return result


def run(
    snapshot, *, policy_path=None, output=OUTPUT, cached=None, use_tokens=True, bundle_path=BUNDLE
):
    bundle = DatasetBundle.load(bundle_path)
    policy = json.loads(Path(policy_path or bundle.full_policy).read_text())
    validate_policy(policy)
    policy = {**policy, "profiling_mode": "full"}
    resolved = bundle.resolve(snapshot)
    rows = resolved["datasets"]
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    directory = Path(output) / run_id
    directory.mkdir(parents=True, exist_ok=False)
    atomic_json(
        directory / "input.json", {"catalog_run_id": resolved["catalog_run_id"], "datasets": rows}
    )
    atomic_json(directory / "resolved_bundle.json", resolved)
    tokenizer, token_evidence = (
        tokenizer_for_preview(bundle.data["tokenizer"]) if use_tokens else (None, None)
    )
    signature = digest({"code": code_hash(), "policy": policy, "tokenizer": token_evidence})
    checkpoints = Path(output) / "checkpoints" / signature
    checkpoints.mkdir(parents=True, exist_ok=True)
    workspaces = checkpoints / "incomplete"
    cache = (
        {r["entry_id"]: r for r in (cached or {}).get("records", [])}
        if (
            (cached or {}).get("code_sha256") == code_hash()
            and (cached or {}).get("policy_sha256") == digest(policy)
            and (cached or {}).get("tokenizer") == token_evidence
        )
        else {}
    )
    budget, results, gate = Budget(policy["max_bytes_per_run"]), [], DownloadGate()
    deadline = time.monotonic() + policy["max_seconds_per_run"]
    with ThreadPoolExecutor(max_workers=policy["workers"]) as pool:
        futures = {}
        for row in sorted(
            rows, key=lambda r: (r.get("profile_status") != "profiled", r["entry_id"])
        ):
            if row.get("source_resolution_error"):
                results.append(
                    {
                        **{key: row[key] for key in ("entry_id", "repository", "revision")},
                        "status": "deferred",
                        "reason": row["source_resolution_error"],
                        "coverage": "full_manifest_attempt",
                        "complete_scan": False,
                        "files": [],
                    }
                )
                continue
            checkpoint = checkpoints / (row["entry_id"] + ".json")
            old = cache.get(row["entry_id"])
            if checkpoint.exists():
                sealed = json.loads(checkpoint.read_text())
                if sealed.get("signature") == signature and sealed.get("sha256") == digest(
                    sealed.get("record")
                ):
                    old = sealed["record"]
            source_hash = digest(DatasetSource.for_record(row).definition())
            if (
                old
                and old["status"] in COMPLETE
                and old.get("complete_scan")
                and old.get("source_sha256") == source_hash
            ):
                results.append(
                    {**old, "reused_from_run": (cached or {}).get("run_id", "local-checkpoint")}
                )
            else:
                futures[
                    pool.submit(
                        full_dataset,
                        row,
                        policy,
                        budget,
                        tokenizer=tokenizer,
                        run_deadline=deadline,
                        workspace=workspaces / (row["entry_id"] + "-" + source_hash),
                        gate=gate,
                    )
                ] = row
        for future in as_completed(futures):
            value = future.result()
            results.append(value)
            atomic_json(directory / (value["entry_id"] + ".json"), value)
            if value["status"] in COMPLETE:
                atomic_json(
                    checkpoints / (value["entry_id"] + ".json"),
                    {"signature": signature, "record": value, "sha256": digest(value)},
                )
                import shutil

                shutil.rmtree(
                    workspaces / (value["entry_id"] + "-" + value["source_sha256"]),
                    ignore_errors=True,
                )
            print(
                f"{value['repository']}@{value['revision'][:8]}: {value['status']} ({value.get('metrics', {}).get('rows_scanned', 0):,} rows)",
                flush=True,
            )
    payload = {
        "schema": "agent-dataset-previews-v1",
        "run_id": run_id,
        "observed_at": datetime.now(UTC).isoformat(),
        "status": "complete",
        "catalog_run_id": resolved["catalog_run_id"],
        "input_sha256": digest(rows),
        "bundle_sha256": resolved["configuration_sha256"],
        "resolved_bundle_sha256": digest(resolved),
        "expected_entry_ids": sorted(r["entry_id"] for r in rows),
        "policy": policy,
        "policy_sha256": digest(policy),
        "code_sha256": code_hash(),
        "tokenizer": token_evidence,
        "versions": {
            name: importlib.metadata.version(name)
            for name in ("pyarrow", "ijson", "requests", "tokenizers")
        },
        "records": sorted(results, key=lambda r: r["entry_id"]),
        "counts": dict(Counter(r["status"] for r in results)),
        "requested_content_bytes": budget.used,
        "limitations": [
            policy["scope"],
            "Complete inventory includes deferred/errors. Only complete_scan=true means every selected file reached EOF; partial metrics never imply full coverage.",
            "Alternate exports, configurations and mirrors may repeat examples; row totals count physical manifest records, not unique benchmark cases.",
            "Generic full profiling is not schema-specific validation, reference verification, terms approval or model evaluation.",
            "Only aggregate metrics, manifest paths and whole-file hashes are published. Temporary raw files and duplicate hash databases are deleted.",
            "All recognized input lengths are measured; tokens use the pinned diagnostic tokenizer without chat templates. Inputs over 100,000 characters are counted as token skips.",
            "Immutable completed versions are reused; deferred/error versions retry automatically on later weekly runs without per-dataset commands.",
        ],
    }
    atomic_json(directory / "report.json", {**payload, "report_sha256": digest(payload)})
    return directory / "report.json"
