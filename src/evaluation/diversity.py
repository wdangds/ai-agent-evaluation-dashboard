"""Full, frozen evaluation expansion; existing submitted experiments stay unchanged.

One CLI owns preparation, runtime gates, resumable GPU work, bounded returns and
collection. Imports never load GPU libraries, credentials or a database.
"""

import argparse
import hashlib
import json
import math
import os
import shutil
import signal
import tarfile
import tempfile
import time
from collections import Counter
from copy import deepcopy
from functools import lru_cache
from pathlib import Path

from src.config import PROJECT_ROOT
from src.evaluation.checkpoints import OUTCOMES, Journal, atomic_json, bind, exclusive, read_record
from src.evaluation.execution_bundle import digest, read_json, read_rows, safe_path, sha256

CONFIG = PROJECT_ROOT / "config/evaluation_diversity.json"
OUTPUT = PROJECT_ROOT / "data/processed/evaluation/diversity"
ROOT_NAME = "agent-diversity-evaluation"
SCHEMA = "agent-full-diversity-v1"
FILES = (
    "src/config.py",
    "src/evaluation/__init__.py",
    "src/evaluation/diversity.py",
    "src/evaluation/checkpoints.py",
    "src/evaluation/execution_bundle.py",
    "src/evaluation/gpu_backend.py",
    "src/evaluation/adapter.py",
    "src/evaluation/template_rendering.py",
    "src/evaluation/scored_runner.py",
    "scripts/hpc/diversity.sh",
    "scripts/hpc/diversity.slurm",
)
LABELS = ("direct", "tool_call", "request_for_info", "cannot_answer")
PLAN_METRIC = "taskbench-plan-graph-exact-v1"
SCHEMA_METRIC = "wikiquestions-json-schema-v1"
CHOICE_METRIC = "when2call-answer-likelihood-char-v1"


def rows(path):
    """Publisher .json files can contain either arrays or JSONL; never execute code."""
    text = Path(path).read_text()
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        value = [json.loads(line) for line in text.splitlines() if line.strip()]
    if not isinstance(value, list):
        raise ValueError("Expected a JSON array or JSONL records")
    return value


def strict_json(text):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result

    def invalid(value):
        raise ValueError("Nonfinite JSON: " + value)

    result = json.loads(text, object_pairs_hook=pairs, parse_constant=invalid)
    json.dumps(result, allow_nan=False)
    return result


def schema_tasks():
    string = {"type": "string"}
    score = {"type": "integer", "minimum": 1, "maximum": 5}

    def obj(properties):
        return {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        }

    confidence = obj({"answer": string, "confidence": score})
    return {
        "answer": ("Answer the question using the supplied context.", obj({"answer": string})),
        "context_score": (
            "Rate how useful the context is for the question, from 1 to 5.",
            obj({"context_score": score}),
        ),
        "answerable": (
            "Determine whether the supplied context answers the question.",
            obj({"answerable_question": {"type": "boolean"}}),
        ),
        "paraphrases": (
            "Provide three paraphrases of the question.",
            obj(
                {
                    "paraphrased_questions": {
                        "type": "array",
                        "items": string,
                        "minItems": 3,
                        "maxItems": 3,
                    }
                }
            ),
        ),
        "answer_confidence": ("Answer the question and rate confidence from 1 to 5.", confidence),
        "answers_confidence": (
            "Provide one or more candidate answers with confidence from 1 to 5.",
            {"type": "array", "items": confidence, "minItems": 1, "maxItems": 5},
        ),
        "ragas": (
            "Rate faithfulness, answer relevance and context relevance from 1 to 5.",
            obj(
                {
                    k: {"type": "number", "minimum": 1, "maximum": 5}
                    for k in (
                        "faithfulness_score",
                        "answer_relevance_score",
                        "context_relevance_score",
                    )
                }
            ),
        ),
    }


def messages(item, shared):
    if item["mode"] == "calls":
        from src.evaluation.adapter import messages_for

        return messages_for(item)
    if item["mode"] == "likelihood":
        system = (
            "You are a helpful assistant. Use a tool only when it directly answers the question. "
            "Ask for clarification when required information is missing, or explain when no tool applies. "
            'For a tool call use a JSON object with "name" and "arguments". Available tools:\n'
            + json.dumps(item["tools"], ensure_ascii=False)
        )
    elif item["mode"] == "plan":
        system = (
            'Plan the tools needed for the request. Return only JSON: {"nodes": ["exact tool name"], '
            '"edges": [{"source": "prerequisite tool", "target": "dependent tool"}]}. '
            "Include every required tool and direct dependency. Do not execute tools or add arguments. "
            "Available tool descriptions:\n"
            + json.dumps(shared[item["domain"]], ensure_ascii=False)
        )
    else:
        instruction, schema = schema_tasks()[item["category"]]
        system = instruction + " Return only JSON matching this schema:\n" + json.dumps(schema)
    return [{"role": "system", "content": system}, {"role": "user", "content": item["request"]}]


def encode_choice(tokenizer, prompt, choice):
    """Score continuation tokens, handling the usual one-token BPE boundary merge."""
    context = tokenizer(prompt, add_special_tokens=False)["input_ids"]
    full = tokenizer(prompt + choice, add_special_tokens=False)["input_ids"]
    boundary = len(context)
    if full[:boundary] != context:
        boundary -= 1
    if boundary < 1 or full[:boundary] != context[:boundary] or len(full) <= boundary:
        raise ValueError("Ambiguous context/continuation token boundary")
    return full, boundary


def render(tokenizer, model, item, shared):
    from src.evaluation.template_rendering import render_chat

    conversation = messages(item, shared)
    # Preserve the already approved baseline renderer. Granite's unused default
    # system-message branch contains a clock; every track supplies a system turn.
    text = (
        render_chat(tokenizer, conversation, model)
        if model.get("render_clock")
        else tokenizer.apply_chat_template(
            conversation, tokenize=False, add_generation_prompt=True, **model["template_kwargs"]
        )
    )
    ids = tokenizer(text, add_special_tokens=False)["input_ids"]
    extra = []
    if item["mode"] == "likelihood":
        extra = [encode_choice(tokenizer, text, choice) for choice in item["choices"]]
    return {
        "id": item["id"],
        "rendered_prompt": text,
        "rendered_prompt_sha256": hashlib.sha256(text.encode()).hexdigest(),
        "input_tokens": len(ids),
        "token_ids_sha256": digest(ids),
        "choice_token_ids_sha256": digest(extra) if extra else None,
        "total_tokens": max((len(v[0]) for v in extra), default=len(ids) + 512),
    }


def source_definition(source):
    evidence = source["evidence"]
    if str(source["repository"]).startswith("github:"):
        return evidence
    units = evidence.get("units") or [{"url": evidence["url"]}]
    return {
        "revision": source["revision"],
        "repository": source["repository"],
        "purpose": source["purpose"],
        "units": units,
        "license": source["license"],
    }


class Preparation:
    def __init__(self, config, output, online):
        self.config, self.output, self.online = config, Path(output), online
        if type(config["chunk_size"]) is not int or not 1 <= config["chunk_size"] <= 100:
            raise ValueError("Chunk size must be between 1 and 100")
        if config["context_tokens"] != 8192:
            raise ValueError("This extension retains the original 8,192-token budget")
        self.root = self.output / ROOT_NAME
        if self.root.exists():
            raise ValueError("Choose a new output directory; frozen experiments cannot be replaced")
        self.root.mkdir(parents=True)

    def source_file(self, spec, name):
        path = (
            PROJECT_ROOT
            / "data/raw/diversity_sources"
            / spec["repository"]
            / spec["revision"]
            / name
        )
        if self.online:
            from huggingface_hub import hf_hub_download

            downloaded = hf_hub_download(
                spec["repository"],
                name,
                repo_type="dataset",
                revision=spec["revision"],
                token=False,
            )
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(downloaded, path)
        if not path.is_file():
            raise ValueError("Missing pinned source; prepare with --online")
        return path

    def models(self):
        from huggingface_hub import HfApi, snapshot_download
        from transformers import AutoConfig, AutoTokenizer

        from src.evaluation.registry import ModelCohort
        from src.models.exploration import PATTERNS

        baseline = read_json(PROJECT_ROOT / self.config["baseline_config"])
        parent, models = ModelCohort(baseline).load()
        baseline_keys = [m["key"] for m in models]
        for specification in self.config["new_models"]:
            model = deepcopy(specification)
            path = (
                PROJECT_ROOT / "data/raw/evaluation_tokenizers" / model["key"] / model["revision"]
            )
            if self.online:
                info = HfApi().model_info(
                    model["model_id"], revision=model["revision"], token=False
                )
                if info.sha != model["revision"] or info.private or info.gated:
                    raise ValueError("New checkpoint must be public and pinned")
                if info.safetensors.total != model["parameters"]:
                    raise ValueError("Pinned parameter declaration changed")
                declared = info.card_data.to_dict().get("license")
                if declared != model["license"]:
                    raise ValueError("Pinned model license declaration changed")
                snapshot_download(
                    model["model_id"],
                    revision=model["revision"],
                    local_dir=path,
                    allow_patterns=PATTERNS,
                    token=False,
                    max_workers=2,
                )
            native = AutoConfig.from_pretrained(
                path, trust_remote_code=False, local_files_only=True
            )
            if not native.__class__.__module__.startswith("transformers.models."):
                raise ValueError("Native Transformers architecture required")
            raw = read_json(path / "config.json")
            if (
                raw.get("quantization_config")
                or raw.get("vision_config")
                or raw.get("audio_config")
            ):
                raise ValueError("Unquantized text-only checkpoints required")
            tokenizer = AutoTokenizer.from_pretrained(
                path, local_files_only=True, trust_remote_code=False
            )
            model["chat_template_sha256"] = hashlib.sha256(
                tokenizer.get_chat_template().encode()
            ).hexdigest()
            model["files"] = {
                p.relative_to(path).as_posix(): sha256(p)
                for p in sorted(path.rglob("*"))
                if p.is_file() and ".cache" not in p.relative_to(path).parts
            }
            if any(n.endswith((".safetensors", ".bin", ".py")) for n in model["files"]):
                raise ValueError("Preparation must not download model weights or repository code")
            if not 500_000_000 <= model["parameters"] <= 8_000_000_000:
                raise ValueError("Checkpoint outside the moderate-size policy")
            model["admission"] = "CPU metadata ready; GPU infrastructure smoke required"
            models.append(model)
        tokenizers = {}
        for model in models:
            base = Path("tokenizers") / model["key"] / model["revision"]
            cache = (
                PROJECT_ROOT / "data/raw/evaluation_tokenizers" / model["key"] / model["revision"]
            )
            for name, expected in model["files"].items():
                if sha256(cache / name) != expected:
                    raise ValueError("Tokenizer/configuration changed")
                target = self.root / base / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(cache / name, target)
            tokenizers[model["key"]] = AutoTokenizer.from_pretrained(
                self.root / base, local_files_only=True, trust_remote_code=False
            )
        self.parent, self.baseline, self.baseline_keys = parent, baseline, baseline_keys
        self.model_map, self.tokenizers = {m["key"]: m for m in models}, tokenizers
        return models

    def new_tracks(self):
        result = []
        for key, source in self.config["new_sources"].items():
            shared, items, gold, units = {}, [], [], []
            source = deepcopy(source)
            if key == "taskbench":
                for domain in source["domains"]:
                    path = self.source_file(source, f"data_{domain}/data.json")
                    tool_path = self.source_file(source, f"data_{domain}/tool_desc.json")
                    shared[domain] = read_json(tool_path)["nodes"]
                    names = {t["id"] for t in shared[domain]}
                    units.extend(
                        [
                            {
                                "url": f"https://huggingface.co/datasets/{source['repository']}/resolve/{source['revision']}/{p.relative_to(path.parent.parent).as_posix()}",
                                "sha256": sha256(p),
                            }
                            for p in (path, tool_path)
                        ]
                    )
                    for i, record in enumerate(rows(path)):
                        nodes = [n["task"] for n in record["task_nodes"]]
                        edges = [
                            {"source": e["source"], "target": e["target"]}
                            for e in record["task_links"]
                        ]
                        if not set(nodes) <= names or any(
                            e[k] not in nodes for e in edges for k in ("source", "target")
                        ):
                            raise ValueError(
                                "TaskBench reference graph requires review; no silent row exclusions"
                            )
                        identifier = f"{domain}:{i}:{record['id']}"
                        category = "planning_" + record["type"]
                        items.append(
                            {
                                "id": identifier,
                                "category": category,
                                "mode": "plan",
                                "domain": domain,
                                "request": record["user_request"],
                            }
                        )
                        gold.append({"id": identifier, "gold": {"nodes": nodes, "edges": edges}})
            elif key == "structured_rag":
                path = self.source_file(source, source["file"])
                units.append(
                    {
                        "url": f"https://huggingface.co/datasets/{source['repository']}/resolve/{source['revision']}/{source['file']}",
                        "sha256": sha256(path),
                    }
                )
                for i, record in enumerate(rows(path)):
                    for task in schema_tasks():
                        identifier = f"wiki:{i}:{task}"
                        items.append(
                            {
                                "id": identifier,
                                "category": task,
                                "mode": "schema",
                                "request": json.dumps(
                                    {k: record[k] for k in ("context", "question")},
                                    ensure_ascii=False,
                                ),
                            }
                        )
                        gold.append(
                            {
                                "id": identifier,
                                "gold": {
                                    "schema": schema_tasks()[task][1],
                                    "answerable": record["answerable"],
                                },
                            }
                        )
                source["source_records"] = len(rows(path))
            else:
                path = PROJECT_ROOT / source["local_path"]
                if read_json(PROJECT_ROOT / source["local_metadata"])["sha"] != source["revision"]:
                    raise ValueError("When2Call source revision mismatch")
                units.append(
                    {
                        "url": f"https://huggingface.co/datasets/{source['repository']}/resolve/{source['revision']}/{source['file']}",
                        "sha256": sha256(path),
                    }
                )
                for record in rows(path):
                    if (
                        set(record["answers"]) != set(LABELS)
                        or record["correct_answer"] not in LABELS
                    ):
                        raise ValueError("Unexpected When2Call labels")
                    identifier = "when2call:" + record["uuid"]
                    tools = [json.loads(t) if isinstance(t, str) else t for t in record["tools"]]
                    items.append(
                        {
                            "id": identifier,
                            "category": "response_selection",
                            "mode": "likelihood",
                            "request": record["question"],
                            "tools": tools,
                            "choices": [record["answers"][name] for name in LABELS],
                        }
                    )
                    gold.append(
                        {
                            "id": identifier,
                            "gold": {
                                "label": record["correct_answer"],
                                "index": LABELS.index(record["correct_answer"]),
                            },
                        }
                    )
            source["evidence"] = {"units": units}
            result.append((key, source, items, gold, shared, list(self.model_map), None))
        return result

    def bridge_tracks(self):
        """Reuse the exact original frozen input scopes; do not rerun the baseline ten."""
        from src.evaluation.registry import DatasetSources

        new_keys = [m["key"] for m in self.config["new_models"]]
        old_root = PROJECT_ROOT / self.config["baseline_prepared"] / "agent-full-dataset-evaluation"
        tracks = []
        for spec in self.baseline["datasets"]:
            coverage = read_json(old_root / "datasets" / spec["key"] / "coverage.json")
            candidates, _, _ = DatasetSources().candidates(spec, self.parent, self.baseline)
            by_id = {r["id"]: r for r in candidates}
            ordered = [by_id[r["id"]] for r in coverage["items"]]
            items = [
                {**{k: v for k, v in row.items() if k != "gold"}, "mode": "calls"}
                for row in ordered
            ]
            gold = [{"id": r["id"], "gold": r["gold"]} for r in ordered]
            sample = {
                "design": "full-eligible-ten-checkpoint-v2",
                "categories": list(coverage["category_counts"]),
                "category_counts": coverage["category_counts"],
                "selected_ids_sha256": digest([r["id"] for r in coverage["items"]]),
                "selected_categories_sha256": digest(
                    [{"id": r["id"], "category": r["category"]} for r in coverage["items"]]
                ),
                "generation": coverage["protocol"]["generation"],
                "source": source_definition(coverage["source"]),
                "scorer_bindings": coverage["scoring_bindings"],
                "source_records": coverage["source_records"],
                "exclusions": coverage["exclusions"],
            }
            reuse = {
                "freeze_id": coverage["freeze_id"],
                "sample": sample,
                "scorer_id": coverage["protocol"]["scorer_id"],
                "scoring_code_sha256": digest(coverage["scoring_bindings"]),
            }
            tracks.append(
                ("bridge_" + spec["key"], coverage["source"], items, gold, {}, new_keys, reuse)
            )
        old_report = read_json(PROJECT_ROOT / self.baseline["model_collection"])["report"]
        frozen = PROJECT_ROOT / self.baseline["parent_frozen"]
        historical_items = [{**r, "mode": "calls"} for r in read_rows(frozen / "items.jsonl")]
        # The original answers are kept separately from inference inputs.
        answers = read_rows(frozen / "gold.jsonl")
        reuse = {
            k: old_report[k] for k in ("freeze_id", "sample", "scorer_id", "scoring_code_sha256")
        }
        source = deepcopy(tracks[0][1])
        tracks.append(
            ("bridge_bfcl_history", source, historical_items, answers, {}, new_keys, reuse)
        )
        return tracks

    def prepare(self):
        models = self.models()
        tracks = {}
        for key, source, items, gold, shared, keys, reuse in (
            self.new_tracks() + self.bridge_tracks()
        ):
            print(
                f"Freezing {key}: {len(items)} inputs x {len(keys)} models (all eligible inputs)",
                flush=True,
            )
            directory = self.root / "tracks" / key
            directory.mkdir(parents=True)
            # Render the persisted representation: atomic_json sorts nested keys,
            # and tool-description key order becomes text inside plan prompts.
            atomic_json(directory / "shared.json", shared)
            shared = read_json(directory / "shared.json")
            if len({r["id"] for r in items}) != len(items):
                raise ValueError("Duplicate source IDs")
            measurements = {m: [] for m in keys}
            rejected, kept, answer_map = [], [], {r["id"]: r for r in gold}
            for index, item in enumerate(items):
                rendered = {
                    m: render(self.tokenizers[m], self.model_map[m], item, shared) for m in keys
                }
                limiting = [
                    m
                    for m, value in rendered.items()
                    if value["total_tokens"] > self.config["context_tokens"]
                    or value["input_tokens"] > 7680
                ]
                if limiting:
                    if reuse:
                        raise ValueError(
                            f"New model context excludes original frozen input {item['id']}; bridge cannot change its scope"
                        )
                    rejected.append(
                        {"id": item["id"], "reason": "common_context_limit", "models": limiting}
                    )
                    continue
                kept.append(item)
                for model, value in rendered.items():
                    measurements[model].append(
                        {k: v for k, v in value.items() if k != "rendered_prompt"}
                    )
                if index and index % 1000 == 0:
                    print(f"  {key}: scanned {index}/{len(items)}", flush=True)
            if not kept:
                raise ValueError("No eligible inputs; no GPU jobs prepared")
            (directory / "items.jsonl").write_text(
                "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in kept)
            )
            selected_gold = [answer_map[r["id"]] for r in kept]
            local_gold = self.output / "answers" / key / "gold.jsonl"
            local_gold.parent.mkdir(parents=True, exist_ok=True)
            local_gold.write_text(
                "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in selected_gold)
            )
            for model, values in measurements.items():
                atomic_json(directory / f"prompts-{model}.json", values)
            counts = dict(Counter(r["category"] for r in kept))
            sample = (
                reuse["sample"]
                if reuse
                else {
                    "design": "configured-full-evaluation-v3",
                    "categories": list(counts),
                    "category_counts": counts,
                    "selected_ids_sha256": digest([r["id"] for r in kept]),
                    "selected_categories_sha256": digest(
                        [{"id": r["id"], "category": r["category"]} for r in kept]
                    ),
                    "generation": self.parent["protocol"]["generation"],
                    "source": source_definition(source),
                    "scorer_bindings": {"src/evaluation/diversity.py": sha256(Path(__file__))},
                    "source_records": source.get("source_records", len(items)),
                    "exclusions": {"common_context_limit": len(rejected)},
                }
            )
            metric = reuse["scorer_id"] if reuse else source["scorer_id"]
            track = {
                "source": source,
                "model_keys": keys,
                "sample": sample,
                "scorer_id": metric,
                "scoring_code_sha256": reuse["scoring_code_sha256"]
                if reuse
                else digest(sample["scorer_bindings"]),
                "freeze_id": reuse["freeze_id"] if reuse else digest([key, sample]),
                "gold_sha256": sha256(local_gold),
                "source_inputs": len(items),
                "eligible_inputs": len(kept),
                "category_counts": counts,
                "chunks": math.ceil(len(kept) / self.config["chunk_size"]),
                "mode": kept[0]["mode"],
            }
            atomic_json(
                directory / "coverage.json",
                {
                    "track": key,
                    "source_inputs": len(items),
                    "eligible_inputs": len(kept),
                    "excluded_inputs": rejected,
                    "full_scan": True,
                    "sampled": False,
                },
            )
            tracks[key] = track
        for name in FILES:
            destination = self.root / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(PROJECT_ROOT / name, destination)
        atomic_json(self.root / "configuration.json", self.config)
        manifest = {
            "schema": SCHEMA,
            "configuration_sha256": digest(self.config),
            "models": models,
            "baseline_keys": self.baseline_keys,
            "tracks": tracks,
            "chunk_size": self.config["chunk_size"],
            "protocol": {
                **self.parent["protocol"],
                "expected_container_sha256": self.baseline["expected_container_sha256"],
            },
            "files": {
                p.relative_to(self.root).as_posix(): sha256(p)
                for p in sorted(self.root.rglob("*"))
                if p.is_file()
            },
        }
        manifest["suite_sha256"] = digest(manifest)
        atomic_json(self.root / "suite.json", manifest)
        (self.root / "SUITE_ID").write_text(manifest["suite_sha256"] + "\n")
        archive = self.output / "diversity-upload.tar.gz"
        with tarfile.open(archive, "w:gz") as stream:
            stream.add(self.root, arcname=ROOT_NAME)
        archive.with_name(archive.name + ".sha256").write_text(
            f"{sha256(archive)}  {archive.name}\n"
        )
        receipt = {
            "status": "prepared",
            "archive": str(archive),
            "archive_bytes": archive.stat().st_size,
            "models": len(models),
            "baseline_models_reused": len(self.baseline_keys),
            "tracks": {
                k: {
                    "inputs_per_model": v["eligible_inputs"],
                    "models": len(v["model_keys"]),
                    "array_tasks": v["chunks"] * len(v["model_keys"]),
                }
                for k, v in tracks.items()
            },
            "jobs_submitted": 0,
        }
        atomic_json(self.output / "prepared.json", receipt)
        return receipt


class Experiment:
    def __init__(self, root):
        self.root = Path(root)
        self.manifest = read_json(self.root / "suite.json")
        self.identifier = self.manifest["suite_sha256"]
        if (
            self.manifest["schema"] != SCHEMA
            or digest({k: v for k, v in self.manifest.items() if k != "suite_sha256"})
            != self.identifier
        ):
            raise ValueError("Experiment identity changed")
        self.models = {m["key"]: m for m in self.manifest["models"]}
        if (self.root / "SUITE_ID").read_text().strip() != self.identifier:
            raise ValueError("Experiment ID file changed")

    def verify(self):
        for name, expected in self.manifest["files"].items():
            if sha256(safe_path(self.root, name)) != expected:
                raise ValueError("Frozen file changed: " + name)
        if any(p.name == "gold.jsonl" for p in self.root.rglob("*")):
            raise ValueError("Answers are forbidden in the inference upload")

    @lru_cache(maxsize=None)
    def data(self, track):
        directory = self.root / "tracks" / track
        return read_rows(directory / "items.jsonl"), read_json(directory / "shared.json")

    def inputs(self, track, model, chunk):
        definition = self.manifest["tracks"][track]
        if model not in definition["model_keys"] or not 0 <= chunk < definition["chunks"]:
            raise ValueError("Unknown track/model/chunk")
        values, shared = self.data(track)
        size = self.manifest["chunk_size"]
        return values[chunk * size : (chunk + 1) * size], shared

    def request(self, track, model, chunk):
        items, _ = self.inputs(track, model, chunk)
        return {
            "suite_sha256": self.identifier,
            "track": track,
            "model": model,
            "chunk": chunk,
            "selected_ids_sha256": digest([r["id"] for r in items]),
            "model_revision": self.models[model]["revision"],
        }

    def result(self, output, track, model, chunk):
        return Path(output) / self.identifier / track / f"chunk-{chunk:05d}" / model

    def gate(self, image):
        from src.evaluation.gpu_backend import versions

        self.verify()
        protocol = self.manifest["protocol"]
        if (
            str(image) != protocol["hpc_target"]["container"]
            or sha256(image) != protocol["expected_container_sha256"]
        ):
            raise ValueError("Use the previously validated UVA container")
        result = {
            "suite_sha256": self.identifier,
            "container_sha256": sha256(image),
            "versions": versions({"protocol": protocol}),
        }
        bind(self.root / "runtime_gate.json", result)
        return {
            "status": "cpu_runtime_validated",
            "models": len(self.models),
            "model_weights_loaded": False,
        }


class GPUModel:
    """Shared loading checks; generation reuses the established decoding implementation."""

    def __init__(self, experiment, model_key, image, cache):
        import torch
        from huggingface_hub import snapshot_download
        from transformers import AutoModelForCausalLM, AutoTokenizer, GenerationConfig

        from src.evaluation.gpu_backend import versions

        self.experiment, self.model = experiment, experiment.models[model_key]
        gate = read_json(experiment.root / "runtime_gate.json")
        if digest(gate["binding"]) != gate["binding_sha256"]:
            raise ValueError("Runtime gate changed")
        protocol = experiment.manifest["protocol"]
        observed = versions({"protocol": protocol})
        if gate["binding"] != {
            "suite_sha256": experiment.identifier,
            "container_sha256": sha256(image),
            "versions": observed,
        }:
            raise ValueError("Container/runtime differs from setup")
        if (
            not torch.cuda.is_available()
            or torch.cuda.device_count() != 1
            or torch.cuda.get_device_name(0) != "NVIDIA RTX A6000"
            or not torch.cuda.is_bf16_supported()
        ):
            raise ValueError("One BF16-capable RTX A6000 is required")
        self.torch, self.settings, self.first = torch, protocol["generation"], True
        local = experiment.root / "tokenizers" / model_key / self.model["revision"]
        self.tokenizer = AutoTokenizer.from_pretrained(
            local, local_files_only=True, trust_remote_code=False
        )
        if (
            hashlib.sha256(self.tokenizer.get_chat_template().encode()).hexdigest()
            != self.model["chat_template_sha256"]
        ):
            raise ValueError("Tokenizer template changed")
        checkpoint = Path(
            snapshot_download(
                self.model["model_id"],
                revision=self.model["revision"],
                cache_dir=str(cache),
                token=False,
                allow_patterns=[
                    "*.safetensors",
                    "*.safetensors.index.json",
                    "config.json",
                    "generation_config.json",
                ],
                max_workers=2,
            )
        )
        weights = {
            p.name: sha256(p)
            for p in sorted(checkpoint.iterdir())
            if p.is_file()
            and (
                p.name.endswith(".safetensors")
                or p.name
                in {"config.json", "generation_config.json", "model.safetensors.index.json"}
            )
        }
        if weights.get("config.json") != self.model["files"]["config.json"] or not any(
            n.endswith(".safetensors") for n in weights
        ):
            raise ValueError("Pinned checkpoint inventory mismatch")
        if (
            self.model.get("expected_weight_files_sha256")
            and self.model["expected_weight_files_sha256"] != weights
        ):
            raise ValueError("Baseline checkpoint weights changed")
        started = time.monotonic()
        self.network = (
            AutoModelForCausalLM.from_pretrained(
                checkpoint,
                local_files_only=True,
                trust_remote_code=False,
                use_safetensors=True,
                dtype=torch.bfloat16,
                attn_implementation="eager",
            )
            .eval()
            .to("cuda:0")
        )
        if sum(p.numel() for p in self.network.parameters()) != self.model["parameters"]:
            raise ValueError("Actual parameter count differs from frozen metadata")
        native = self.network.generation_config
        eos = native.eos_token_id
        pad = self.tokenizer.pad_token_id
        if pad is None:
            pad = eos[0] if isinstance(eos, list) else eos
        self.generation = GenerationConfig(
            do_sample=False,
            num_beams=1,
            num_return_sequences=1,
            max_new_tokens=self.settings["max_new_tokens"],
            use_cache=True,
            repetition_penalty=1.0,
            length_penalty=1.0,
            bos_token_id=native.bos_token_id,
            eos_token_id=eos,
            pad_token_id=pad,
        )
        self.network.generation_config = self.generation
        self.generation, _ = self.network._prepare_generation_config(self.generation)
        self.network.generation_config = self.generation
        self.load_seconds = time.monotonic() - started
        self.runtime = {
            "container_sha256": gate["binding"]["container_sha256"],
            "versions": observed,
            "weights_sha256": weights,
            "tokenization_sha256": digest(self.model["files"]),
            "gpu": torch.cuda.get_device_name(0),
            "dtype": "bfloat16",
            "attention_implementation": "eager",
            "generation_config": self.generation.to_dict(),
            "seed_per_item": self.settings["seed"],
        }

    def likelihood(self, prompt, choices):
        torch = self.torch
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()
        start, scores, lengths = time.monotonic(), [], []
        for choice in choices:
            if time.monotonic() - start >= self.settings["item_inference_timeout_seconds"]:
                break
            ids, boundary = encode_choice(self.tokenizer, prompt["rendered_prompt"], choice)
            if len(ids) > 8192:
                raise ValueError("Continuation exceeds frozen context; never truncate")
            encoded = torch.tensor([ids], device="cuda:0")
            with torch.inference_mode():
                logits = (
                    self.network(input_ids=encoded, use_cache=False)
                    .logits[0, boundary - 1 : -1]
                    .float()
                )
                targets = encoded[0, boundary:]
                score = logits.log_softmax(-1).gather(-1, targets[:, None]).sum().item()
            if not math.isfinite(score):
                raise ValueError("Nonfinite candidate log likelihood")
            scores.append(score)
            lengths.append(len(choice))
            del logits, encoded
        torch.cuda.synchronize()
        complete = (
            len(scores) == len(choices)
            and time.monotonic() - start < self.settings["item_inference_timeout_seconds"]
        )
        selected = (
            max(range(len(scores)), key=lambda i: scores[i] / lengths[i]) if complete else None
        )
        raw = max(range(len(scores)), key=lambda i: scores[i]) if complete else None
        output = json.dumps(
            {
                "choice_index": selected,
                "raw_choice_index": raw,
                "loglikelihood": scores,
                "character_lengths": lengths,
            }
        )
        result = {
            "state": "completed" if complete else "timeout",
            "output": output,
            "output_token_ids": [],
            "output_tokens": 0,
            "input_tokens": prompt["input_tokens"],
            "rendered_prompt_sha256": prompt["rendered_prompt_sha256"],
            "generation_seconds": time.monotonic() - start,
            "first_generation_in_process": self.first,
            "peak_cuda_allocated_bytes": torch.cuda.max_memory_allocated(),
            "peak_cuda_reserved_bytes": torch.cuda.max_memory_reserved(),
            "execution_mode": "candidate_loglikelihood_not_generation",
        }
        self.first = False
        return result

    def generate(self, prompt):
        from src.evaluation.gpu_backend import Backend

        return (
            self.likelihood(prompt, prompt["choices"])
            if "choices" in prompt
            else Backend.generate(self, prompt)
        )


def verified(path):
    receipt = read_json(path)
    if digest(receipt["binding"]) != receipt["binding_sha256"]:
        raise ValueError("Result provenance changed")
    return receipt


def run(experiment, output, cache, image, track, model, chunk):
    from src.evaluation.scored_runner import run_items

    experiment.verify()
    backend = GPUModel(experiment, model, image, cache)
    if track == "smoke":
        item = {
            "id": "development_only",
            "mode": "likelihood",
            "request": "Reply yes.",
            "tools": [],
            "choices": ["yes", "no"],
        }
        prompt = render(backend.tokenizer, backend.model, item, {})
        backend.likelihood(prompt, item["choices"])
        backend.generate(prompt)
        path = Path(output) / experiment.identifier / "smoke" / model / "runtime.json"
        bind(
            path,
            {
                "suite_sha256": experiment.identifier,
                "model": model,
                "runtime": backend.runtime,
                "status": "gpu_infrastructure_pass",
                "quality_used_for_admission": False,
            },
        )
        return {"status": "gpu_infrastructure_pass", "model": model}, 0
    smoke = verified(Path(output) / experiment.identifier / "smoke" / model / "runtime.json")[
        "binding"
    ]
    if smoke["suite_sha256"] != experiment.identifier or smoke["runtime"] != backend.runtime:
        raise ValueError("GPU runtime differs from infrastructure admission")
    items, shared = experiment.inputs(track, model, chunk)
    directory = experiment.root / "tracks" / track
    expected = {r["id"]: r for r in read_json(directory / f"prompts-{model}.json")}
    prompts = []
    for item in items:
        value = render(backend.tokenizer, backend.model, item, shared)
        if {k: v for k, v in value.items() if k != "rendered_prompt"} != expected[item["id"]]:
            raise ValueError("Worker tokenization differs from CPU preparation")
        if item["mode"] == "likelihood":
            value["choices"] = item["choices"]
        prompts.append(value)
    stopped = [False]
    for signum in (signal.SIGTERM, signal.SIGUSR1, signal.SIGINT):
        signal.signal(signum, lambda *_: stopped.__setitem__(0, True))
    destination = experiment.result(output, track, model, chunk)
    with exclusive(destination):
        journal = Journal(
            destination, experiment.request(track, model, chunk), [r["id"] for r in items]
        )
        runtime = bind(destination / "runtime.json", backend.runtime)
        end = min(
            time.monotonic() + 6900,
            time.monotonic()
            + float(os.environ.get("SLURM_JOB_END_TIME", time.time() + 7200))
            - time.time()
            - 60,
        )
        summary = run_items(
            journal,
            prompts,
            backend,
            runtime,
            os.environ.get("SLURM_JOB_ID", "manual"),
            end,
            lambda: stopped[0],
        )
        return summary, 0 if summary["status"] == "complete" else 3


def plan(experiment, output, track, limit):
    if not 1 <= limit <= 500:
        raise ValueError("Wave size must be between 1 and 500 tasks")
    selected, complete, exhausted, pending = [], 0, 0, 0
    if track == "smoke":
        for key in experiment.models:
            path = Path(output) / experiment.identifier / "smoke" / key / "runtime.json"
            if path.exists():
                saved = verified(path)["binding"]
                if (
                    saved["suite_sha256"] != experiment.identifier
                    or saved["status"] != "gpu_infrastructure_pass"
                ):
                    raise ValueError("Invalid infrastructure smoke")
                complete += 1
            else:
                selected.append(("smoke", key, 0))
    else:
        definition = experiment.manifest["tracks"][track]
        for model in definition["model_keys"]:
            path = Path(output) / experiment.identifier / "smoke" / model / "runtime.json"
            if not path.exists():
                raise ValueError("Finish the smoke array before submitting scored work: " + model)
        for chunk in range(definition["chunks"]):
            for model in definition["model_keys"]:
                items, _ = experiment.inputs(track, model, chunk)
                destination = experiment.result(output, track, model, chunk)
                outcomes, blocked = {}, False
                request = experiment.request(track, model, chunk)
                if (destination / "request.json").exists():
                    if verified(destination / "request.json")["binding"] != request:
                        raise ValueError("Existing request changed")
                    for path in (destination / "cases").glob("*.json"):
                        record = read_record(path, digest(request))
                        if record["id"] not in {r["id"] for r in items}:
                            raise ValueError("Unknown journal item")
                        outcomes[record["id"]] = record["attempts"][-1]["state"]
                        blocked |= (
                            len(record["attempts"]) >= 3 and outcomes[record["id"]] not in OUTCOMES
                        )
                if len(outcomes) == len(items) and all(s in OUTCOMES for s in outcomes.values()):
                    complete += 1
                elif blocked:
                    exhausted += 1
                else:
                    pending += 1
                    if len(selected) < limit:
                        selected.append((track, model, chunk))
    directory = experiment.root / "plans" / track
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{time.time_ns()}.tsv"
    path.write_text("".join(f"{t}\t{m}\t{i}\n" for t, m, i in selected))
    atomic_json(
        path.with_suffix(".json"),
        {
            "suite_sha256": experiment.identifier,
            "plan_sha256": sha256(path),
            "complete_tasks": complete,
            "selected_tasks": len(selected),
            "pending_tasks": pending,
            "exhausted_tasks": exhausted,
        },
    )
    return str(path)


def assess(item, gold, outcome, metric, shared):
    if outcome["state"] not in OUTCOMES:
        return {"passed": None, "parseable": None, "error_type": outcome.get("error_type")}
    if metric not in {PLAN_METRIC, SCHEMA_METRIC, CHOICE_METRIC}:
        from src.evaluation.suite_datasets import score_reference

        return score_reference(
            {**item, "gold": gold},
            outcome["output"],
            "bfcl_ast_strict_json"
            if metric.startswith("bfcl-")
            else "exact_reference_call_multiset",
        )
    try:
        value = strict_json(outcome["output"])
        if metric == CHOICE_METRIC:
            scores, lengths = value["loglikelihood"], value["character_lengths"]
            if (
                len(scores) != 4
                or lengths != [len(c) for c in item["choices"]]
                or any(not math.isfinite(v) for v in scores)
            ):
                raise ValueError("Invalid likelihood evidence")
            chosen = max(range(4), key=lambda i: scores[i] / lengths[i])
            if chosen != value["choice_index"] or value["raw_choice_index"] != max(
                range(4), key=lambda i: scores[i]
            ):
                raise ValueError("Incorrect candidate argmax")
            passed = chosen == gold["index"]
        elif metric == SCHEMA_METRIC:
            from jsonschema import Draft202012Validator

            Draft202012Validator(gold["schema"]).validate(value)
            passed = True
        else:
            if not isinstance(value, dict) or set(value) != {"nodes", "edges"}:
                raise ValueError("Expected a plan graph")
            known = {n["id"] for n in shared[item["domain"]]}
            if not isinstance(value["nodes"], list) or any(
                not isinstance(n, str) or n not in known for n in value["nodes"]
            ):
                raise ValueError("Invalid tool nodes")
            if not isinstance(value["edges"], list) or any(
                not isinstance(e, dict)
                or set(e) != {"source", "target"}
                or any(e[k] not in value["nodes"] for k in e)
                for e in value["edges"]
            ):
                raise ValueError("Invalid plan edges")
            passed = Counter(value["nodes"]) == Counter(gold["nodes"]) and Counter(
                (e["source"], e["target"]) for e in value["edges"]
            ) == Counter((e["source"], e["target"]) for e in gold["edges"])
        return {
            "passed": bool(passed) and outcome["state"] == "completed",
            "parseable": True,
            "error_type": None
            if passed and outcome["state"] == "completed"
            else outcome["state"]
            if outcome["state"] != "completed"
            else "reference_mismatch",
        }
    except (ValueError, TypeError, KeyError, IndexError, RecursionError):
        return {"passed": False, "parseable": False, "error_type": "output_format"}
    except Exception as error:
        if error.__class__.__name__ == "ValidationError":
            return {"passed": False, "parseable": True, "error_type": "schema_mismatch"}
        raise


def export(experiment, output, destination):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    receipts = []
    for track, definition in experiment.manifest["tracks"].items():
        for chunk in range(definition["chunks"]):
            chunk_name = f"chunk-{chunk:05d}"
            result = Path(output) / experiment.identifier / track / chunk_name
            if not result.exists():
                continue
            archive = destination / f"{track}-{chunk_name}-{experiment.identifier}.tar.gz"
            temporary = archive.with_suffix(".partial")
            size = count = 0
            with tarfile.open(temporary, "w:gz") as stream:
                for path in sorted(result.rglob("*.json")):
                    if path.is_symlink():
                        raise ValueError("Result symlinks are forbidden")
                    size += path.stat().st_size
                    count += 1
                    if size > 240 * 1024**2 or count > 9000 or path.stat().st_size > 8 * 1024**2:
                        raise ValueError("Chunk exceeds safe return limits")
                    stream.add(
                        path,
                        arcname=chunk_name + "/" + path.relative_to(result).as_posix(),
                        recursive=False,
                    )
            if temporary.stat().st_size > 128 * 1024**2:
                raise ValueError("Compressed return too large")
            os.replace(temporary, archive)
            archive.with_name(archive.name + ".sha256").write_text(
                f"{sha256(archive)}  {archive.name}\n"
            )
            receipts.append(
                {"track": track, "chunk": chunk, "archive": archive.name, "sha256": sha256(archive)}
            )
    atomic_json(
        destination / "exports.json", {"suite_sha256": experiment.identifier, "archives": receipts}
    )
    return {"folder": str(destination), "exported_chunks": len(receipts), "scores_published": False}


def collect(experiment, prepared, returns, track):
    from src.evaluation.collection import extract_archives, runtime_comparison
    from src.evaluation.full_suite_collect import summarize
    from src.evaluation.result_store import validate
    from src.evaluation.suite_collect import checksum

    definition = experiment.manifest["tracks"][track]
    expected_collector = experiment.manifest["files"].get("src/evaluation/diversity.py")
    if expected_collector and sha256(Path(__file__)) != expected_collector:
        raise ValueError("Collector differs from its frozen experiment")
    for name, expected in definition["sample"]["scorer_bindings"].items():
        if sha256(PROJECT_ROOT / name) != expected:
            raise ValueError("Scoring code differs from its frozen binding")
    directory = experiment.root / "tracks" / track
    gold_path = Path(prepared) / "answers" / track / "gold.jsonl"
    if sha256(gold_path) != definition["gold_sha256"]:
        raise ValueError("Local gold answers changed")
    gold = {r["id"]: r["gold"] for r in read_rows(gold_path)}
    all_items = read_rows(directory / "items.jsonl")
    if list(gold) != [i["id"] for i in all_items]:
        raise ValueError("Gold/input inventory mismatch")
    prompt_maps = {
        m: {p["id"]: p for p in read_json(directory / f"prompts-{m}.json")}
        for m in definition["model_keys"]
    }
    shared = read_json(directory / "shared.json")
    cases, common, archives, runtime_hashes, choices = [], None, [], {}, {}
    expected_versions = {
        **experiment.manifest["protocol"]["hpc_target"]["observed_preflight_versions"],
        "safetensors": "0.8.0",
        "jinja2": "3.1.6",
    }
    for chunk in range(definition["chunks"]):
        chunk_name = f"chunk-{chunk:05d}"
        archive = Path(returns) / f"{track}-{chunk_name}-{experiment.identifier}.tar.gz"
        with tempfile.TemporaryDirectory() as temporary:
            if archive.exists():
                checksum(archive)
                archives.extend(
                    extract_archives([archive], temporary, {chunk_name: definition["model_keys"]})
                )
            for model in definition["model_keys"]:
                items, _ = experiment.inputs(track, model, chunk)
                result = Path(temporary) / chunk_name / model
                records = {}
                if (result / "request.json").exists():
                    request = verified(result / "request.json")
                    if request["binding"] != experiment.request(track, model, chunk):
                        raise ValueError("Returned request mismatch")
                    runtime = verified(result / "runtime.json")
                    observed = runtime_comparison(
                        runtime["binding"],
                        experiment.models[model],
                        experiment.manifest["protocol"]["generation"],
                        expected_versions,
                    )
                    if (
                        observed["container_sha256"]
                        != experiment.manifest["protocol"]["expected_container_sha256"]
                    ):
                        raise ValueError("Unexpected container")
                    if common is not None and common != observed:
                        raise ValueError("Incompatible model runtimes")
                    common = observed
                    runtime_hashes.setdefault(model, []).append(runtime["binding_sha256"])
                    for path in (result / "cases").glob("*.json"):
                        record = read_record(path, request["binding_sha256"])
                        if (
                            path.stem != digest(record["id"])
                            or record["id"] in records
                            or record["id"] not in {i["id"] for i in items}
                            or len(record["attempts"]) > 3
                        ):
                            raise ValueError("Unknown/duplicate returned case")
                        if any(
                            a["runtime_sha256"] != runtime["binding_sha256"]
                            for a in record["attempts"]
                        ):
                            raise ValueError("Case runtime changed")
                        records[record["id"]] = record
                for item in items:
                    record = records.get(item["id"])
                    outcome = record["attempts"][-1] if record else {"state": "unseen"}
                    if outcome["state"] in OUTCOMES:
                        expected = prompt_maps[model][item["id"]]
                        if (
                            outcome["rendered_prompt_sha256"] != expected["rendered_prompt_sha256"]
                            or outcome["input_tokens"] != expected["input_tokens"]
                            or outcome["output_tokens"] != len(outcome["output_token_ids"])
                            or not math.isfinite(outcome["generation_seconds"])
                        ):
                            raise ValueError("Prompt or output measurement changed")
                    assessment = assess(
                        item, gold[item["id"]], outcome, definition["scorer_id"], shared
                    )
                    row = {
                        "model_key": model,
                        "item_id": item["id"],
                        "category": item["category"],
                        "state": outcome["state"],
                        "passed": assessment["passed"],
                        "parseable": assessment["parseable"],
                        "error_type": assessment.get("error_type"),
                        "attempt_count": len(record["attempts"]) if record else 0,
                        "record_sha256": record["record_sha256"] if record else None,
                        "output_sha256": hashlib.sha256(outcome["output"].encode()).hexdigest()
                        if "output" in outcome
                        else None,
                        **{
                            k: outcome.get(k)
                            for k in (
                                "input_tokens",
                                "output_tokens",
                                "generation_seconds",
                                "first_generation_in_process",
                                "peak_cuda_allocated_bytes",
                                "peak_cuda_reserved_bytes",
                            )
                        },
                    }
                    if outcome["state"] in {"timeout", "truncated"}:
                        row.update(passed=False, error_type=outcome["state"])
                    cases.append(row)
                    if definition["scorer_id"] == CHOICE_METRIC and outcome["state"] == "completed":
                        choices.setdefault(model, []).append(
                            (gold[item["id"]]["index"], strict_json(outcome["output"]))
                        )
    # Order is identical for all model rows, including absent chunks.
    order = {r["id"]: i for i, r in enumerate(all_items)}
    model_order = {m: i for i, m in enumerate(definition["model_keys"])}
    cases.sort(key=lambda r: (model_order[r["model_key"]], order[r["item_id"]]))
    aggregate = digest([experiment.identifier, track, "validated-chunk-aggregate"])
    models = [
        {
            "model_key": key,
            "model_id": experiment.models[key]["model_id"],
            "revision": experiment.models[key]["revision"],
            "execution_id": aggregate,
            "summary": summarize(
                [r for r in cases if r["model_key"] == key],
                definition["category_counts"],
                digest(runtime_hashes.get(key, [])),
            ),
        }
        for key in definition["model_keys"]
    ]
    payload = {
        "schema": "agent-scored-collection-v1",
        "cohort_id": SCHEMA + ":" + track,
        "freeze_id": definition["freeze_id"],
        "scorer_id": definition["scorer_id"],
        "scoring_code_sha256": definition["scoring_code_sha256"],
        "collection_code_sha256": sha256(Path(__file__)),
        "configuration_sha256": experiment.manifest["configuration_sha256"],
        "cases_sha256": digest(cases),
        "expected_cases": len(cases),
        "captured_cases": sum(r["state"] in OUTCOMES for r in cases),
        "complete": all(m["summary"]["status"] == "complete" for m in models),
        "sources": [
            {
                "execution_id": aggregate,
                "model_keys": definition["model_keys"],
                "extension_id": None,
            }
        ],
        "archives": archives,
        "sample": definition["sample"],
        "common_runtime": common,
        "models": models,
        "interpretation": read_json(experiment.root / "configuration.json")["interpretation"],
    }
    bundle = {"report": {**payload, "collection_id": digest(payload)}, "cases": cases}
    validate(bundle)
    destination = PROJECT_ROOT / "data/processed/scored_results" / bundle["report"]["collection_id"]
    atomic_json(destination / "bundle.json", bundle)
    if choices:
        labels = Counter(r["gold"]["index"] for r in read_rows(gold_path))
        diagnostics = {
            "uniform_random_accuracy": 0.25,
            "majority_class_accuracy": max(labels.values()) / len(all_items),
            "label_counts": {LABELS[k]: v for k, v in labels.items()},
            "models": {},
        }
        for model, values in choices.items():
            confusion = [[0] * 4 for _ in range(4)]
            for actual, predicted in values:
                confusion[actual][predicted["choice_index"]] += 1
            f1 = []
            for i in range(4):
                denominator = sum(confusion[i]) + sum(r[i] for r in confusion)
                f1.append(2 * confusion[i][i] / denominator if denominator else 0.0)
            complete = len(values) == len(all_items)
            observed_labels = {
                i for i in range(4) if sum(confusion[i]) or sum(r[i] for r in confusion)
            }
            diagnostics["models"][model] = {
                "captured": len(values),
                "complete": complete,
                "raw_accuracy": sum(actual == v["raw_choice_index"] for actual, v in values)
                / len(values)
                if complete
                else None,
                "char_normalized_accuracy": sum(actual == v["choice_index"] for actual, v in values)
                / len(values)
                if complete
                else None,
                "macro_f1_four_classes": sum(f1) / 4 if complete else None,
                "macro_f1_observed_gold_classes": sum(f1[i] for i in labels) / len(labels)
                if complete
                else None,
                "macro_f1_observed_union": sum(f1[i] for i in observed_labels)
                / len(observed_labels)
                if complete
                else None,
                "confusion_matrix": confusion,
                "label_order": LABELS,
            }
        atomic_json(destination / "response_selection_diagnostics.json", diagnostics)
    return {
        "track": track,
        "bundle": str(destination / "bundle.json"),
        "complete": payload["complete"],
        "captured_cases": payload["captured_cases"],
        "expected_cases": len(cases),
        "publication": "not_requested",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=("prepare", "check", "validate", "plan", "worker", "export", "collect")
    )
    parser.add_argument("--config", type=Path, default=CONFIG)
    parser.add_argument("--prepared", type=Path, default=OUTPUT)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--online", action="store_true")
    parser.add_argument("--track")
    parser.add_argument("--model")
    parser.add_argument("--chunk", type=int, default=0)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--task-index", type=int)
    parser.add_argument("--limit-tasks", type=int, default=100)
    parser.add_argument("--returns", type=Path)
    parser.add_argument("--destination", type=Path)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("/scratch") / os.environ.get("USER", "unknown") / "agent-dashboard-diversity",
    )
    parser.add_argument(
        "--cache",
        type=Path,
        default=Path("/scratch")
        / os.environ.get("USER", "unknown")
        / "agent-dashboard-preflight/hub",
    )
    parser.add_argument(
        "--image",
        type=Path,
        default=Path("/share/resources/containers/apptainer/pytorch-2.11.0.sif"),
    )
    args = parser.parse_args()
    if args.action == "prepare":
        result = Preparation(read_json(args.config), args.prepared, args.online).prepare()
    else:
        experiment = Experiment(args.root or args.prepared / ROOT_NAME)
        if args.action == "check":
            experiment.verify()
            result = {
                "status": "verified",
                "models": len(experiment.models),
                "tracks": list(experiment.manifest["tracks"]),
            }
        elif args.action == "validate":
            result = experiment.gate(args.image)
        elif args.action == "plan":
            if not args.track:
                parser.error("--track required")
            print(plan(experiment, args.output, args.track, args.limit_tasks))
            return
        elif args.action == "worker":
            if args.plan:
                args.plan.resolve().relative_to((experiment.root / "plans").resolve())
                receipt = read_json(args.plan.with_suffix(".json"))
                if receipt["suite_sha256"] != experiment.identifier or receipt[
                    "plan_sha256"
                ] != sha256(args.plan):
                    raise ValueError("Task plan changed")
                args.track, args.model, chunk = (
                    args.plan.read_text().splitlines()[args.task_index].split("\t")
                )
                args.chunk = int(chunk)
            if args.model not in experiment.models:
                parser.error("--model required")
            result, code = run(
                experiment, args.output, args.cache, args.image, args.track, args.model, args.chunk
            )
            print(json.dumps(result, indent=2))
            raise SystemExit(code)
        elif args.action == "export":
            result = export(experiment, args.output, args.destination)
        else:
            if not args.returns:
                parser.error("--returns required")
            experiment.verify()
            result = {
                "collections": [
                    collect(experiment, args.prepared, args.returns, key)
                    for key in ([args.track] if args.track else experiment.manifest["tracks"])
                ]
            }
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
