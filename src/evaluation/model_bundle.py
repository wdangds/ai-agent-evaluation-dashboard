"""Validate a pinned model cohort and collect development evidence without a GPU.

This importer deliberately has no benchmark scoring path. Full original reports
and manually transcribed observations remain distinguishable evidence types.
"""

import hashlib
import json
import re
from pathlib import Path

from src.config import PROJECT_ROOT
from src.evaluation.preflight import file_hash, load_inputs

DEFAULT_PLAN = PROJECT_ROOT / "config/model_deployment_pilot.json"
DEFAULT_REPORTS = PROJECT_ROOT / "data/raw/model_reports"


def identity(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
    ).hexdigest()


def resource_summary(value):
    fields = (
        "gpu",
        "dtype",
        "actual_parameters",
        "load_seconds",
        "peak_cuda_allocated_bytes",
        "peak_cuda_reserved_bytes",
        "slurm_elapsed_seconds",
        "slurm_batch_max_rss_kib",
    )
    result = {key: value.get(key) for key in fields}
    for key in fields[2:]:
        number = result[key]
        if number is not None and (
            isinstance(number, bool) or not isinstance(number, (int, float)) or number < 0
        ):
            raise ValueError("Invalid resource measurement")
    return result


def build_bundle(plan_path=DEFAULT_PLAN, reports_dir=DEFAULT_REPORTS):
    plan_path, reports_dir = Path(plan_path), Path(reports_dir)
    plan = json.loads(plan_path.read_text())
    manifest_path = PROJECT_ROOT / plan["preflight_manifest"]
    manifest, fixtures, fixture_path = load_inputs(manifest_path)
    by_key = {model["key"]: model for model in manifest["models"]}
    selected, deferred = plan["selected_model_keys"], plan["deferred_model_keys"]
    keys = selected + deferred
    if not selected or len(keys) != len(set(keys)) or set(keys) != set(by_key):
        raise ValueError("Plan must partition the pinned cohort into selected/deferred models")
    expected_hashes = {
        "manifest_sha256": file_hash(manifest_path),
        "fixtures_sha256": file_hash(fixture_path),
        "runner_sha256": file_hash(PROJECT_ROOT / "src/evaluation/preflight.py"),
    }
    expected_tasks = {task["id"] for task in fixtures["tasks"]}
    rows = {}
    for key in keys:
        source = by_key[key]
        model = {
            field: source[field]
            for field in (
                "key",
                "model_id",
                "revision",
                "family_group",
                "reported_parameters",
                "template_kwargs",
                "license_declared",
                "source_card",
            )
        }
        rows[key] = {
            "model": model,
            "version_id": identity(model),
            "deployment_status": "selected" if key in selected else "deferred",
            "evaluation_status": plan["evaluation_status"],
            "evidence": [],
        }

    def locate(model_id, revision):
        matches = [
            r
            for r in rows.values()
            if r["model"]["model_id"] == model_id and r["model"]["revision"] == revision
        ]
        if len(matches) != 1:
            raise ValueError("Evidence model revision is outside the pinned cohort")
        return matches[0]

    observations_path = PROJECT_ROOT / plan["observations"]
    observations = json.loads(observations_path.read_text())
    for run in observations["runs"]:
        row = locate(run["model_id"], run["revision"])
        if any(run.get(key) != value for key, value in expected_hashes.items()):
            raise ValueError("Transcribed observation does not match the pinned preflight")
        if run.get("scored_benchmark") is not False:
            raise ValueError("Only development observations belong in the smoke bundle")
        row["evidence"].append(
            {
                "kind": "user_transcription",
                "source_sha256": file_hash(observations_path),
                "job_id": run["job_id"],
                "slurm_state": run["slurm_state"],
                "infrastructure_status": run["infrastructure_status"],
                "original_report_verified": False,
                "versions": run.get("versions_from_report", {}),
                "resources": resource_summary(run),
            }
        )
    for path in sorted(reports_dir.glob("*.json")):
        report = json.loads(path.read_text())
        if report.get("mode") != "gpu" or report.get("preflight_id") != manifest["preflight_id"]:
            raise ValueError("Import only GPU preflight report JSON files in the reports directory")
        if any(report.get(key) != value for key, value in expected_hashes.items()):
            raise ValueError("Report hashes do not match the pinned preflight inputs and runner")
        if not report.get("models"):
            raise ValueError("Preflight report contains no models")
        for result in report["models"]:
            row = locate(result["model_id"], result["revision"])
            if result.get("key") != row["model"]["key"]:
                raise ValueError("Report model key does not match the pinned model")
            status = result.get("status")
            if status not in ("gpu_smoke_pass", "error"):
                raise ValueError("Unknown GPU preflight status")
            if status == "gpu_smoke_pass":
                model = row["model"]
                if (
                    result.get("template_kwargs") != model["template_kwargs"]
                    or result.get("dtype") != "torch.bfloat16"
                    or result.get("seed") != manifest["seed"]
                    or result.get("max_new_tokens") != manifest["max_new_tokens"]
                    or result.get("actual_parameters") != model["reported_parameters"]
                    or not result.get("gpu")
                    or not re.fullmatch(r"[0-9a-f]{64}", result.get("chat_template_sha256", ""))
                ):
                    raise ValueError(
                        "Smoke pass runtime settings do not match the pinned preflight"
                    )
                tasks = result.get("tasks", [])
                if len(tasks) != len(expected_tasks) or {t["id"] for t in tasks} != expected_tasks:
                    raise ValueError("Smoke pass must contain every development task exactly once")
                if any(not isinstance(t.get("output"), str) for t in tasks):
                    raise ValueError("Smoke pass is missing captured generations")
            row["evidence"].append(
                {
                    "kind": "original_report",
                    "source_sha256": file_hash(path),
                    "job_id": None,
                    "slurm_state": None,
                    "infrastructure_status": status,
                    "original_report_verified": True,
                    "versions": report.get("versions", {}),
                    "resources": resource_summary(result),
                }
            )
    for row in rows.values():
        # Identical copied report files do not create additional observations.
        row["evidence"] = sorted({identity(e): e for e in row["evidence"]}.values(), key=identity)
    report = {
        "pilot_id": plan["pilot_id"],
        "purpose": plan["purpose"],
        "plan_sha256": file_hash(plan_path),
        "evaluation_policy_sha256": file_hash(PROJECT_ROOT / plan["evaluation_policy"]),
        "preflight_hashes": expected_hashes,
        "deferred_reason": plan["deferred_reason"],
        "models": [rows[key] for key in keys],
        "scored_benchmark": False,
    }
    return {"bundle_id": identity(report), **report}
