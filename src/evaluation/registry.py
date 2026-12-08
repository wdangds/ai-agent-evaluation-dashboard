"""Reviewed dataset adapters, configurable cohorts and source access for new suites.

Counts and repository names belong to configuration. A source format or scorer
must still be reviewed explicitly; discovery alone never approves evaluation.
"""

import re
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from src.config import PROJECT_ROOT
from src.datasets.artifacts import ArtifactCache
from src.datasets.profiling import iter_rows
from src.datasets.sources import DatasetBundle
from src.evaluation.execution_bundle import read_json, read_rows, sha256
from src.evaluation.prepare import source_pool
from src.evaluation.suite_datasets import candidate

KEY = re.compile(r"[a-z][a-z0-9_]*")
REVISION = re.compile(r"[a-f0-9]{40}")


@dataclass(frozen=True)
class DatasetAdapter:
    name: str
    scorer_id: str
    metric: str

    def normalize(self, row, position):
        return candidate(self.name, row, position)


class DatasetRegistry:
    """One adapter registration per reviewed schema, reusable across repositories."""

    def __init__(self, adapters=None):
        reference = "training-reference-call-multiset-v1"
        defaults = [
            DatasetAdapter(
                "bfcl", "bfcl-python-ast-strict-json-abstention-v1", "bfcl_ast_strict_json"
            ),
            *(
                DatasetAdapter(k, reference, "exact_reference_call_multiset")
                for k in ("glaive", "toolace", "apigen")
            ),
            DatasetAdapter(
                "when2call", "when2call-mcq-generated-json-v1", "mcq_action_accuracy_strict_json"
            ),
        ]
        self.adapters = {}
        for adapter in defaults if adapters is None else adapters:
            self.register(adapter)

    def register(self, adapter):
        if not KEY.fullmatch(adapter.name) or adapter.name in self.adapters:
            raise ValueError("Adapter names must be unique simple keys")
        self.adapters[adapter.name] = adapter

    def resolve(self, spec):
        name = spec.get("adapter", spec["key"])
        if name not in self.adapters:
            raise ValueError(f"Unreviewed dataset adapter: {name}")
        adapter = self.adapters[name]
        if spec.get("metric") != adapter.metric:
            raise ValueError("Dataset metric differs from the reviewed adapter")
        expected_purpose = (
            "training_reference_diagnostic"
            if adapter.scorer_id == "training-reference-call-multiset-v1"
            else "evaluation"
        )
        if spec.get("purpose") != expected_purpose:
            raise ValueError("Dataset purpose differs from its reviewed scoring track")
        if adapter.name == "bfcl" and spec["key"] != "bfcl":
            raise ValueError("The BFCL checker is bound to the reviewed BFCL source")
        return adapter

    def validate(self, config):
        specs = config.get("datasets", [])
        keys = [s["key"] for s in specs]
        if not keys or len(keys) != len(set(keys)) or any(not KEY.fullmatch(k) for k in keys):
            raise ValueError("Dataset keys must be nonempty, unique simple keys")
        if type(config.get("sample_seed")) is not int:
            raise ValueError("sample_seed must be an integer")
        for spec in specs:
            self.resolve(spec)
            if not REVISION.fullmatch(spec["revision"]):
                raise ValueError("Dataset revisions must be pinned")
        return tuple(keys)


@dataclass(frozen=True)
class ModelCohort:
    config: dict
    root: Path = PROJECT_ROOT

    def load(self):
        parent = read_json(self.root / self.config["parent_frozen"] / "manifest.json")
        paths = self.config.get("model_manifests")
        if paths is None:
            # Compatibility for the already submitted, versioned experiment configs.
            paths = [str(self.root / self.config["parent_frozen"] / "manifest.json")]
            for key, pattern in (
                ("hermes_execution", "extensions/*/manifest.json"),
                ("added_models", "*/manifest.json"),
            ):
                matches = sorted((self.root / self.config[key]).glob(pattern))
                if len(matches) != 1:
                    raise ValueError(
                        "Declare exact model_manifests; a legacy reference is ambiguous"
                    )
                paths.append(str(matches[0]))
        models = []
        for path in paths:
            manifest = read_json(self.root / path)
            models.extend(
                deepcopy(manifest["models"] if "models" in manifest else [manifest["model"]])
            )
        all_keys = [m["key"] for m in models]
        all_identities = [(m["model_id"], m["revision"]) for m in models]
        if len(all_keys) != len(set(all_keys)) or len(all_identities) != len(set(all_identities)):
            raise ValueError("Model manifests overlap; declare each checkpoint once")
        chosen = self.config.get("model_keys")
        if chosen is not None:
            if not chosen or len(chosen) != len(set(chosen)):
                raise ValueError("model_keys must be unique and nonempty")
            available = {m["key"]: m for m in models}
            if set(chosen) - available.keys():
                raise ValueError("Unknown configured model key")
            models = [available[key] for key in chosen]
        keys, identities = set(), set()
        for model in models:
            identity = model["model_id"], model["revision"]
            if (
                not KEY.fullmatch(model["key"])
                or not REVISION.fullmatch(model["revision"])
                or model["key"] in keys
                or identity in identities
                or not model.get("files")
                or "config.json" not in model["files"]
                or type(model.get("parameters")) is not int
                or model["parameters"] <= 0
                or not re.fullmatch(r"[a-f0-9]{64}", model.get("chat_template_sha256", ""))
                or not isinstance(model.get("template_kwargs", {}), dict)
            ):
                raise ValueError(
                    "Model manifests require unique keys/revisions, parameter counts, chat-template hashes and pinned config/tokenizer files"
                )
            for filename, checksum in model["files"].items():
                path = PurePosixPath(filename)
                if (
                    path.is_absolute()
                    or ".." in path.parts
                    or path.suffix in {".safetensors", ".bin", ".pt", ".pth", ".ckpt", ".py"}
                    or not re.fullmatch(r"[a-f0-9]{64}", checksum)
                ):
                    raise ValueError("Tokenizer files require safe paths and SHA-256 checksums")
            keys.add(model["key"])
            identities.add(identity)
            model.pop("tokenization_sha256", None)
            model.setdefault("template_kwargs", {})
        if not models:
            raise ValueError("No models declared")
        if self.config.get("model_collection"):
            evidence = read_json(self.root / self.config["model_collection"])["report"]
            observed = [(m["model_key"], m["model_id"], m["revision"]) for m in evidence["models"]]
            expected = [(m["key"], m["model_id"], m["revision"]) for m in models]
            if chosen is not None:
                observed = [next((m for m in observed if m[0] == k), None) for k in chosen]
            if not evidence["complete"] or observed != expected:
                raise ValueError("Model cohort differs from its declared completed evidence")
        return parent, models


class DatasetSources:
    """Load a pinned source using explicit access policy and a registered schema."""

    def __init__(self, root=PROJECT_ROOT, registry=None):
        self.root = Path(root)
        self.registry = registry or DatasetRegistry()

    def candidates(self, spec, parent, config):
        adapter = self.registry.resolve(spec)
        access = spec.get("source", {})
        kind = access.get("kind")
        cache = ArtifactCache(self.root / "data/raw/dataset_profiles/cache", offline=True)
        if kind == "reviewed_bundle":
            bundle = DatasetBundle.load(
                self.root / access.get("bundle", "config/dataset_bundle.json")
            ).reviewed()
            source = next(s for s in bundle["sources"] if s["source_key"] == access["source_key"])
            if source["revision"] != spec["revision"]:
                raise ValueError("Reviewed source revision differs from evaluation configuration")
            if not source.get("content_download_allowed"):
                raise ValueError("Reviewed source does not allow content access")
            if adapter.name == "bfcl":
                rows, rejected, provenance = source_pool(source, parent["protocol"], cache)
                prior = (
                    {
                        r["input_fingerprint"]
                        for r in read_rows(self.root / config["parent_frozen"] / "items.jsonl")
                    }
                    if access.get("exclude_parent_sample")
                    else set()
                )
                return (
                    [r for r in rows if r["input_fingerprint"] not in prior],
                    Counter(structural=len(rejected), previous_sample=len(prior)),
                    provenance,
                )
            unit = source["units"][access.get("unit_index", 0)]
            path, evidence = cache.get(unit["url"])
            provenance = {
                "url": unit["url"],
                "sha256": evidence["sha256"],
                "license_url": source["license_evidence"]["url"],
                "license_sha256": source["license_evidence"]["sha256"],
            }
            file_format = unit["format"]
        elif kind == "cached_huggingface":
            path = self.root / access["path"]
            meta_path, card = self.root / access["metadata"], self.root / access["card"]
            meta = read_json(meta_path)
            if meta["sha"] != spec["revision"] or meta.get("gated"):
                raise ValueError("Source pin/access mismatch")
            if f"license: {spec['license'].lower()}" not in card.read_text():
                raise ValueError("Source license needs review")
            url = f"https://huggingface.co/datasets/{spec['repository']}"
            provenance = {
                "url": f"{url}/resolve/{spec['revision']}/{spec['file']}",
                "sha256": sha256(path),
                "license_url": f"{url}/blob/{spec['revision']}/README.md",
                "license_sha256": sha256(card),
                "metadata_sha256": sha256(meta_path),
            }
            file_format = spec["format"]
        else:
            raise ValueError("Declare source.kind as reviewed_bundle or cached_huggingface")
        rows, rejected = [], Counter()
        for position, row, error in iter_rows(path, file_format):
            try:
                if error:
                    raise ValueError("source_parse_error")
                rows.append(adapter.normalize(row, position))
            except (ValueError, TypeError, KeyError, SyntaxError, RecursionError) as problem:
                rejected[
                    str(problem)
                    if isinstance(problem, ValueError) and len(str(problem)) < 60
                    else type(problem).__name__
                ] += 1
        return rows, rejected, provenance
