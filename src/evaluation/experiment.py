"""Neutral experiment registry and CLI over immutable, versioned evaluation engines.

Names are operational aliases, never replacements for frozen scientific identities.
"""

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from src.config import PROJECT_ROOT

REGISTRY = PROJECT_ROOT / "config/experiments.json"
SCHEMA = "agent-experiment-registry-v1"
KEY = re.compile(r"experiment-[0-9]{3,}")
# These are internal compatibility implementations, not user-facing experiment types.
ENGINES = {
    "agent-five-dataset-suite-v1": "src.evaluation.service",
    "agent-evaluation-suite-v3": "src.evaluation.service",
    "agent-full-eligible-suite-v2": "src.evaluation.service",
    "agent-configured-full-suite-v3": "src.evaluation.service",
    "agent-full-diversity-v1": "src.evaluation.diversity",
}


def read(path):
    return json.loads(Path(path).read_text())


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n")
    temporary.replace(path)


def report_configuration(configuration):
    """Supply legacy report prose from declared scope, without changing scoring settings."""
    if (
        isinstance(configuration.get("interpretation"), str)
        and configuration["interpretation"].strip()
    ):
        return configuration
    scope = configuration.get("scope")
    if not isinstance(scope, str) or not scope.strip():
        raise ValueError("A configuration needs interpretation text or a declared scope")
    terms = configuration.get("terms_review", "")
    if not isinstance(terms, str):
        raise ValueError("Configuration terms_review must be text")
    return {
        **configuration,
        "interpretation": " ".join(filter(None, (scope.strip(), terms.strip()))),
    }


def collect_frozen(prepared, returns, track):
    """Bridge a legacy report-only field after verifying the complete frozen upload."""
    from src.evaluation import diversity as native
    from src.evaluation.execution_bundle import digest, sha256
    from src.evaluation.result_store import validate

    experiment = native.Experiment(prepared / native.ROOT_NAME)
    experiment.verify()
    path = experiment.root / "configuration.json"
    original = native.read_json
    configuration = original(path)
    if digest(configuration) != experiment.manifest["configuration_sha256"]:
        raise ValueError("Frozen configuration identity mismatch")
    normalized = report_configuration(configuration)
    adapted = normalized != configuration

    def read_report_configuration(incoming):
        return normalized if Path(incoming) == path else original(incoming)

    # Only this process's report read receives the derived prose. Input files,
    # native collector/scorer bytes and all runtime/request checks remain intact.
    try:
        native.read_json = read_report_configuration
        result = native.collect(experiment, prepared, returns, track)
    finally:
        native.read_json = original
    if adapted:
        old_path = Path(result["bundle"])
        bundle = read(old_path)
        payload = {k: v for k, v in bundle["report"].items() if k != "collection_id"}
        payload["collection_adapter"] = {
            "id": "frozen-report-scope-v1",
            "code_sha256": sha256(Path(__file__)),
            "configuration_sha256": experiment.manifest["configuration_sha256"],
            "interpretation_fields": ["scope", "terms_review"],
        }
        bundle["report"] = {**payload, "collection_id": digest(payload)}
        validate(bundle)
        destination = old_path.parent.parent / bundle["report"]["collection_id"]
        write(destination / "bundle.json", bundle)
        diagnostics = old_path.parent / "response_selection_diagnostics.json"
        if diagnostics.exists():
            shutil.copy2(diagnostics, destination / diagnostics.name)
        result["bundle"] = str(destination / "bundle.json")
    return {"collections": [result]}


class Experiments:
    def __init__(self, registry=REGISTRY, root=PROJECT_ROOT):
        self.root, self.path = Path(root), Path(registry)
        self.document = read(self.path)
        if self.document.get("schema") != SCHEMA:
            raise ValueError("Unsupported experiment registry")
        rows = self.document["experiments"]
        self.rows = {r["id"]: r for r in rows}
        if len(self.rows) != len(rows) or any(not KEY.fullmatch(k) for k in self.rows):
            raise ValueError("Use unique experiment-NNN identifiers")
        panels = [p for row in rows for p in row.get("panels", [])]
        if len(panels) != len(set(panels)):
            raise ValueError("A frozen comparison can have only one experiment alias")
        for key, row in self.rows.items():
            seen = {key}
            while row.get("reuse"):
                parent = row["reuse"]
                if parent not in self.rows or parent in seen:
                    raise ValueError("Experiment reuse must reference an existing acyclic chain")
                seen.add(parent)
                row = self.rows[parent]

    def path_for(self, value):
        path = Path(value)
        return path if path.is_absolute() else self.root / path

    def get(self, identifier):
        if identifier not in self.rows:
            raise ValueError("Unknown experiment ID; use the list command")
        return self.rows[identifier]

    def workspace(self, row):
        prepared = self.path_for(row["prepared"])
        if row.get("collection_config"):
            return prepared, None
        roots = [p for p in [prepared, *prepared.glob("*")] if (p / "suite.json").is_file()]
        if len(roots) != 1:
            raise ValueError("Expected exactly one frozen experiment workspace")
        manifest = read(roots[0] / "suite.json")
        if manifest["schema"] not in ENGINES:
            raise ValueError("Unsupported experiment format; explicit adapter review required")
        return roots[0], manifest

    def describe(self, identifier):
        row = self.get(identifier)
        prepared = self.path_for(row["prepared"])
        if not (prepared / "prepared.json").is_file():
            return {"id": identifier, "state": "artifacts_unavailable"}
        receipt = read(prepared / "prepared.json")
        if row.get("collection_config"):
            config = read(self.path_for(row["collection_config"]))
            models, tracks = len(config["expected_model_keys"]), ["bfcl"]
        else:
            _, manifest = self.workspace(row)
            models = receipt.get("model_count", receipt.get("models"))
            tracks = list(manifest.get("tracks", manifest.get("dataset_keys", [])))
        return {
            "id": identifier,
            "state": "prepared_artifacts_present",
            "models": models,
            "tracks": tracks,
            "reuses": row.get("reuse"),
        }

    def execute(self, arguments):
        subprocess.run([sys.executable, "-m", *map(str, arguments)], cwd=self.root, check=True)

    @contextmanager
    def collector_workspace(self, frozen_root, manifest, track):
        """Execute archived scoring bytes in isolation; never patch a frozen upload."""
        from src.evaluation.execution_bundle import safe_path, sha256

        bindings = {
            name: expected
            for name, expected in manifest["files"].items()
            if name.startswith("src/")
        }
        bindings.update(manifest["tracks"][track]["sample"]["scorer_bindings"])
        sources = {}
        for name, expected in bindings.items():
            candidates = [safe_path(frozen_root, name), safe_path(self.root, name)]
            source = next((p for p in candidates if p.is_file() and sha256(p) == expected), None)
            if source is None:
                # Archived preparation workspaces contain the older BFCL scoring
                # dependencies. Accept only the exact bytes named by the binding.
                archive = self.root / "data/processed/evaluation"
                source = next(
                    (
                        p
                        for p in archive.glob("**/" + name)
                        if p.is_file() and sha256(p) == expected
                    ),
                    None,
                )
            if source is None:
                raise ValueError("Missing pinned collection source: " + name)
            sources[name] = source
        cache = self.root / ".cache"
        cache.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="scored-collector-", dir=cache) as temporary:
            workspace = Path(temporary)
            for name in ("src", "config", "third_party"):
                shutil.copytree(
                    self.root / name,
                    workspace / name,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
                )
            for name, source in sources.items():
                target = safe_path(workspace, name)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
            yield workspace

    def collect_pinned_track(self, prepared, returns, frozen_root, manifest, track):
        from src.evaluation.result_store import validate

        with self.collector_workspace(frozen_root, manifest, track) as workspace:
            process = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "src.evaluation.experiment",
                    "collect-frozen",
                    "--prepared",
                    str(prepared),
                    "--returns",
                    str(returns),
                    "--track",
                    track,
                ],
                cwd=workspace,
                env={**os.environ, "PYTHONPATH": str(workspace)},
                check=False,
                capture_output=True,
                text=True,
            )
            if process.returncode:
                raise ValueError(f"Frozen collector failed for {track}:\n{process.stderr[-4000:]}")
            receipt = json.loads(process.stdout)
            for result in receipt["collections"]:
                source = Path(result["bundle"])
                bundle = read(source)
                validate(bundle)
                target = (
                    self.root / "data/processed/scored_results" / bundle["report"]["collection_id"]
                )
                target.mkdir(parents=True, exist_ok=True)
                for filename in ("bundle.json", "response_selection_diagnostics.json"):
                    incoming = source.parent / filename
                    destination = target / filename
                    if not incoming.exists():
                        continue
                    if destination.exists() and read(destination) != read(incoming):
                        raise ValueError("Refusing to overwrite scored evidence")
                    shutil.copy2(incoming, destination)
                result["bundle"] = str(target / "bundle.json")
            print(json.dumps(receipt, indent=2))

    def upload_alias(self, identifier, prepared):
        """Hard-link the original archive under its neutral name, without repacking."""
        receipt = read(Path(prepared) / "prepared.json")
        source = self.path_for(receipt["archive"])
        destination = self.root / "data/processed/experiments" / identifier
        destination.mkdir(parents=True, exist_ok=True)
        archive = destination / f"{identifier}-upload.tar.gz"
        if not archive.exists():
            os.link(source, archive)
        elif not archive.samefile(source):
            raise ValueError("Neutral archive already exists with a different source")
        with archive.open("rb") as stream:
            checksum = hashlib.file_digest(stream, "sha256").hexdigest()
        expected = source.with_name(source.name + ".sha256")
        if expected.is_file() and expected.read_text().split()[0] != checksum:
            raise ValueError("Original upload archive checksum mismatch")
        checksum_path = archive.with_name(archive.name + ".sha256")
        checksum_path.write_text(f"{checksum}  {archive.name}\n")
        return {"archive": str(archive), "checksum": str(checksum_path)}

    def collect(self, identifier, returns, tracks=(), reuse_returns=None):
        row = self.get(identifier)
        prepared = self.path_for(row["prepared"])
        returns = self.path_for(returns)
        if row.get("collection_config"):
            if tracks and list(tracks) != ["bfcl"]:
                raise ValueError("Choose bfcl for this experiment")
            config_path = self.path_for(row["collection_config"])
            args = ["src.evaluation.collection", "--config", config_path]
            for entry in read(config_path)["executions"]:
                archive = returns / f"agent-evaluation-results-{entry['execution_id']}.tar.gz"
                if not archive.is_file():
                    raise ValueError(f"Missing returned archive: {archive.name}")
                args.extend(["--archive", archive])
            self.execute(args)
            return
        frozen_root, manifest = self.workspace(row)
        engine = ENGINES[manifest["schema"]]
        if engine == "src.evaluation.diversity":
            selected = list(tracks) if tracks else list(manifest["tracks"])
            if len(selected) != len(set(selected)) or set(selected) - set(manifest["tracks"]):
                raise ValueError("Choose unique tracks from the experiment inventory")
            for track in selected:
                self.collect_pinned_track(prepared, returns, frozen_root, manifest, track)
            return
        args = [engine, "--prepared", prepared, "--returns", returns]
        for track in tracks:
            args.extend(["--dataset", track])
        if "pilot_suite_sha256" in manifest:
            if not row.get("reuse") or reuse_returns is None:
                raise ValueError("This experiment requires --reuse-returns for its reused results")
            parent = self.get(row["reuse"])
            args.extend(
                [
                    "--pilot-prepared",
                    self.path_for(parent["prepared"]),
                    "--pilot-returns",
                    self.path_for(reuse_returns),
                ]
            )
        self.execute(args)

    def panels(self, prepared, collection_config=None):
        if collection_config:
            return [read(self.path_for(collection_config))["freeze_id"]]
        root, manifest = self.workspace({"prepared": str(prepared)})
        if "tracks" in manifest:
            return [v["freeze_id"] for v in manifest["tracks"].values()]
        filename = "coverage.json" if "pilot_suite_sha256" in manifest else "manifest.json"
        return [
            read(root / "datasets" / key / filename)["freeze_id"]
            for key in manifest["dataset_keys"]
        ]

    def prepare(self, identifier, configuration, online=False, reuse=None):
        if not KEY.fullmatch(identifier) or identifier in self.rows:
            raise ValueError("Choose a new experiment-NNN ID; existing experiments stay immutable")
        configuration = self.path_for(configuration)
        config = read(configuration)
        output = self.root / "data/processed/experiments" / identifier
        if output.exists():
            raise ValueError("Choose a new experiment ID; an output directory already exists")
        if "reuse_experiment" in config:
            reuse = reuse or config["reuse_experiment"]
            if reuse != config["reuse_experiment"]:
                raise ValueError("Expansion reuse must match the declared frozen experiment")
            self.get(reuse)
            args = ["src.evaluation.expansion", "prepare", "--prepared", output]
        elif "new_models" in config and "baseline_config" in config:
            baseline = self.path_for(config["baseline_prepared"]).resolve()
            parents = [
                key
                for key, row in self.rows.items()
                if self.path_for(row["prepared"]).resolve() == baseline
            ]
            reuse = reuse or (parents[0] if len(parents) == 1 else None)
            if reuse is None or self.path_for(self.get(reuse)["prepared"]).resolve() != baseline:
                raise ValueError("Register the reused workspace and select its ID with --reuse")
            args = ["src.evaluation.diversity", "prepare", "--prepared", output]
        elif "pilot_prepared" in config:
            if reuse is None:
                raise ValueError("Specify --reuse with the experiment whose results are reused")
            parent = self.path_for(self.get(reuse)["prepared"]).resolve()
            if self.path_for(config["pilot_prepared"]).resolve() != parent:
                raise ValueError("Configured reused workspace differs from --reuse")
            args = ["src.evaluation.full_suite_prepare", "--output", output]
        elif "examples_per_dataset" in config:
            args = ["src.evaluation.suite_prepare", "--output", output]
        else:
            raise ValueError("Configuration needs reviewed model/dataset or task definitions")
        if reuse is not None:
            self.get(reuse)
        args.extend(["--config", configuration])
        if online:
            if args[0] not in {"src.evaluation.diversity", "src.evaluation.expansion"}:
                raise ValueError("This source preparation does not accept --online")
            args.append("--online")
        self.execute(args)
        row = {
            "id": identifier,
            "configuration": str(configuration.relative_to(self.root))
            if configuration.is_relative_to(self.root)
            else str(configuration),
            "prepared": str(output.relative_to(self.root)),
        }
        if reuse:
            row["reuse"] = reuse
        # Never edit the frozen workspace or the archive's own receipt.
        upload = self.upload_alias(identifier, output)
        lock = self.root / ".cache/experiment-registry.lock"
        lock.parent.mkdir(parents=True, exist_ok=True)
        with lock.open("a") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            current = Experiments(self.path, self.root)
            if identifier in current.rows:
                raise ValueError("Experiment ID was registered during preparation")
            used = {p for r in current.rows.values() for p in r.get("panels", [])}
            row["panels"] = sorted(set(self.panels(output)) - used)
            current.document["experiments"].append(row)
            write(self.path, current.document)
            self.document, self.rows = current.document, {**current.rows, identifier: row}
        return {"id": identifier, **upload, "jobs_submitted": 0}

    def hpc_script(self, identifier, output=None):
        row = self.get(identifier)
        output = (
            self.path_for(output)
            if output
            else (self.root / "data/processed/experiments" / identifier / "controls")
        )
        if any(
            (p / marker).is_file()
            for p in [output, *output.parents]
            for marker in ("suite.json", "execution.json")
        ):
            raise ValueError("Write controls outside the frozen workspace")
        output.mkdir(parents=True, exist_ok=True)
        script = output / "experiment.sh"
        script.write_text(HPC_SCRIPT)
        script.chmod(0o755)
        shutil.copyfile(
            self.root / "scripts/hpc/recover_full_suite_paths.sh", output / "path_recovery.sh"
        )
        upload = self.upload_alias(identifier, self.path_for(row["prepared"]))
        return {
            "id": identifier,
            **upload,
            "upload_controls": str(output),
            "usage": "bash experiment.sh --root PATH setup|submit TRACK|export",
        }


HPC_SCRIPT = r"""#!/bin/bash
# Generic controls over the existing frozen runners. No host Python is required.
set -Eeuo pipefail
controls="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
[[ "${1:-}" == --root && $# -ge 3 ]] || {
    printf 'Usage: bash experiment.sh --root PATH setup|submit [TRACK] [OPTIONS]|export\n' >&2
    exit 2
}
base="$2"; shift 2
action="$1"; shift
roots=()
for candidate in "$base" "$base"/*; do
    if [[ -f "$candidate/scripts/hpc/setup_evaluation.sh" ||
          -f "$candidate/scripts/hpc/setup_suite.sh" ||
          -f "$candidate/scripts/hpc/setup_full_suite.sh" ||
          -f "$candidate/scripts/hpc/diversity.sh" ]]; then
        roots+=("$candidate")
    fi
done
(( ${#roots[@]} == 1 )) || { printf 'Expected one extracted experiment root.\n' >&2; exit 2; }
root="$(cd "${roots[0]}" && pwd -P)"
cd "$root"
if [[ -f scripts/hpc/diversity.sh ]]; then
    case "$action" in setup|submit|export) exec bash scripts/hpc/diversity.sh "$action" "$@" ;; esac
elif [[ -f scripts/hpc/setup_full_suite.sh ]]; then
    case "$action" in
        setup) exec bash scripts/hpc/setup_full_suite.sh "$@" ;;
        submit) export AGENT_FULL_SUITE_ROOT="$root"; exec bash "$controls/path_recovery.sh" submit "$@" ;;
        export) exec bash scripts/hpc/export_full_suite.sh "$@" ;;
    esac
elif [[ -f scripts/hpc/setup_suite.sh ]]; then
    case "$action" in
        setup) exec bash scripts/hpc/setup_suite.sh "$@" ;;
        submit) exec bash scripts/hpc/submit_suite.sh "$@" ;;
        export) exec bash scripts/hpc/export_suite.sh "$@" ;;
    esac
else
    case "$action" in
        setup) exec bash scripts/hpc/setup_evaluation.sh "$@" ;;
        submit) exec bash scripts/hpc/submit_evaluation.sh "$@" ;;
        export) exec bash scripts/hpc/export_evaluation.sh "$@" ;;
    esac
fi
printf 'Unknown action. Choose setup, submit or export.\n' >&2
exit 2
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=REGISTRY)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("list")
    command = commands.add_parser("collect-frozen", help=argparse.SUPPRESS)
    command.add_argument("--prepared", type=Path, required=True)
    command.add_argument("--returns", type=Path, required=True)
    command.add_argument("--track", required=True)
    for action in ("show", "collect", "hpc-script", "prepare"):
        command = commands.add_parser(action)
        command.add_argument("id")
        if action == "collect":
            command.add_argument("--returns", type=Path, required=True)
            command.add_argument("--track", action="append", default=[])
            command.add_argument("--reuse-returns", type=Path)
        elif action == "hpc-script":
            command.add_argument("--output", type=Path)
        elif action == "prepare":
            command.add_argument("--config", type=Path, required=True)
            command.add_argument("--online", action="store_true")
            command.add_argument("--reuse")
    command = commands.add_parser("publish")
    command.add_argument("--bundle", type=Path, required=True)
    command.add_argument("--target", choices=("hosted", "local-compose"), required=True)
    args = parser.parse_args()
    try:
        if args.action == "collect-frozen":
            print(json.dumps(collect_frozen(args.prepared, args.returns, args.track), indent=2))
            return
        registry = Experiments(args.registry)
        if args.action == "list":
            result = [registry.describe(key) for key in registry.rows]
        elif args.action == "show":
            result = registry.describe(args.id)
        elif args.action == "collect":
            registry.collect(args.id, args.returns, args.track, args.reuse_returns)
            return
        elif args.action == "hpc-script":
            result = registry.hpc_script(args.id, args.output)
        elif args.action == "prepare":
            result = registry.prepare(args.id, args.config, args.online, args.reuse)
        else:
            registry.execute(
                [
                    "src.orchestration.evaluation_flow",
                    "--saved-bundle",
                    registry.path_for(args.bundle),
                    "--target",
                    args.target,
                ]
            )
            return
        print(json.dumps(result, indent=2))
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Experiment operation failed ({type(error).__name__}). {error}\n")


if __name__ == "__main__":
    main()
