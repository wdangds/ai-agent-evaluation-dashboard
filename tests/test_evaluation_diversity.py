"""CPU-only checks for new protocols, complete denominators and resumable returns."""

import json
from copy import deepcopy
from pathlib import Path

import pytest
from sqlalchemy import create_engine

from src.dashboard.analytics import comparison_panels
from src.dashboard.capabilities import DECISION
from src.evaluation import diversity
from src.evaluation.checkpoints import Journal, atomic_json, bind
from src.evaluation.diversity import CHOICE_METRIC, PLAN_METRIC, SCHEMA_METRIC
from src.evaluation.execution_bundle import digest, sha256
from src.evaluation.result_store import initialize, persist
from tests.test_performance import scored


def test_taskbench_recovery_restores_only_hash_bound_source_order(tmp_path):
    from types import SimpleNamespace

    from scripts.hpc.taskbench_recovery import restored_shared

    path = tmp_path / "data_test/tool_desc.json"
    path.parent.mkdir()
    original = [{"id": "search", "desc": "Search", "parameters": {"query": "text"}}]
    path.write_text(json.dumps({"nodes": original}))
    source = {
        "repository": "publisher/benchmark",
        "revision": "pinned",
        "evidence": {
            "units": [
                {
                    "url": "https://huggingface.co/datasets/publisher/benchmark/resolve/pinned/data_test/tool_desc.json",
                    "sha256": sha256(path),
                }
            ]
        },
    }
    experiment = SimpleNamespace(manifest={"tracks": {"taskbench": {"source": source}}})
    stored = json.loads(json.dumps({"test": original}, sort_keys=True))
    result = restored_shared(experiment, tmp_path, stored)
    assert result == stored
    assert list(result["test"][0]) == ["id", "desc", "parameters"]
    assert diversity.messages(
        {"mode": "plan", "domain": "test", "request": "Search"}, result
    ) != diversity.messages({"mode": "plan", "domain": "test", "request": "Search"}, stored)
    with pytest.raises(ValueError, match="change tool values"):
        restored_shared(experiment, tmp_path, {"test": []})
    path.write_text("{}")
    with pytest.raises(ValueError, match="checksum mismatch"):
        restored_shared(experiment, tmp_path, stored)


@pytest.mark.parametrize("text", ['{"a":1,"a":2}', '{"a":NaN}', '{"a":1e999}'])
def test_json_rejects_ambiguous_or_nonfinite_values(text):
    with pytest.raises(ValueError):
        diversity.strict_json(text)


def test_plan_graph_matches_nodes_and_dependencies_without_argument_or_execution_claims():
    item = {"mode": "plan", "domain": "test"}
    shared = {"test": [{"id": "search"}, {"id": "summarize"}]}
    gold = {
        "nodes": ["search", "summarize"],
        "edges": [{"source": "search", "target": "summarize"}],
    }
    outcome = {"state": "completed", "output": json.dumps(gold)}
    assert diversity.assess(item, gold, outcome, PLAN_METRIC, shared)["passed"]
    wrong = {**gold, "edges": [{"source": "summarize", "target": "search"}]}
    outcome["output"] = json.dumps(wrong)
    assert not diversity.assess(item, gold, outcome, PLAN_METRIC, shared)["passed"]


def test_schema_validity_does_not_claim_answer_correctness_and_keeps_boolean_types():
    gold = {"schema": diversity.schema_tasks()["answerable"][1], "answerable": True}
    outcome = {"state": "completed", "output": '{"answerable_question": false}'}
    assert diversity.assess({}, gold, outcome, SCHEMA_METRIC, {})["passed"]
    outcome["output"] = '{"answerable_question": 1}'
    assert diversity.assess({}, gold, outcome, SCHEMA_METRIC, {})["error_type"] == "schema_mismatch"
    outcome["output"] = '```json\n{"answerable_question":true}\n```'
    assert not diversity.assess({}, gold, outcome, SCHEMA_METRIC, {})["parseable"]


def likelihood_outcome():
    value = {
        "choice_index": 1,
        "raw_choice_index": 0,
        "loglikelihood": [-4.0, -6.0, -12.0, -20.0],
        "character_lengths": [1, 3, 4, 5],
    }
    return {
        "state": "completed",
        "output": json.dumps(value),
        "output_token_ids": [],
        "output_tokens": 0,
        "input_tokens": 10,
        "rendered_prompt_sha256": "p" * 64,
        "generation_seconds": 0.1,
        "first_generation_in_process": False,
        "peak_cuda_allocated_bytes": 100,
        "peak_cuda_reserved_bytes": 200,
        "execution_mode": "candidate_loglikelihood_not_generation",
    }


def test_response_selection_scores_full_candidates_by_character_length_not_generated_letters():
    item = {"choices": ["a", "bbb", "cccc", "ddddd"]}
    gold = {"index": 1}
    outcome = likelihood_outcome()
    assert diversity.assess(item, gold, outcome, CHOICE_METRIC, {})["passed"]
    changed = json.loads(outcome["output"])
    changed["choice_index"] = 0
    outcome["output"] = json.dumps(changed)
    assert not diversity.assess(item, gold, outcome, CHOICE_METRIC, {})["passed"]


def test_continuation_boundary_supports_one_bpe_merge_but_never_silently_truncates():
    class Tokenizer:
        def __call__(self, text, **_):
            return {"input_ids": {"prefix": [1, 2, 3], "prefixanswer": [1, 2, 8, 9]}[text]}

    assert diversity.encode_choice(Tokenizer(), "prefix", "answer") == ([1, 2, 8, 9], 2)


@pytest.fixture
def experiment(tmp_path, monkeypatch):
    root = tmp_path / diversity.ROOT_NAME
    copied = tmp_path / "src/evaluation/diversity.py"
    copied.parent.mkdir(parents=True)
    copied.write_bytes(Path(diversity.__file__).read_bytes())
    directory = root / "tracks/native"
    directory.mkdir(parents=True)
    items = [
        {
            "id": str(i),
            "category": "response_selection",
            "mode": "likelihood",
            "request": "Choose next response",
            "tools": [],
            "choices": ["a", "bbb", "cccc", "ddddd"],
        }
        for i in range(3)
    ]
    (directory / "items.jsonl").write_text("".join(json.dumps(i) + "\n" for i in items))
    atomic_json(directory / "shared.json", {})
    gold_path = tmp_path / "answers/native/gold.jsonl"
    gold_path.parent.mkdir(parents=True)
    gold_path.write_text(
        "".join(
            json.dumps({"id": i["id"], "gold": {"index": 1, "label": "tool_call"}}) + "\n"
            for i in items
        )
    )
    model = {
        "key": "test",
        "model_id": "test/model",
        "revision": "a" * 40,
        "parameters": 1_000_000_000,
        "files": {"config.json": "c" * 64},
    }
    atomic_json(
        directory / "prompts-test.json",
        [{"id": i["id"], "rendered_prompt_sha256": "p" * 64, "input_tokens": 10} for i in items],
    )
    generation = {"seed": 42, "max_new_tokens": 512}
    sample = {
        "design": "configured-full-evaluation-v3",
        "categories": ["response_selection"],
        "category_counts": {"response_selection": 3},
        "selected_ids_sha256": digest([r["id"] for r in items]),
        "selected_categories_sha256": digest(
            [{"id": r["id"], "category": r["category"]} for r in items]
        ),
        "generation": generation,
        "source": {
            "repository": "nvidia/When2Call",
            "revision": "b" * 40,
            "purpose": "evaluation",
            "units": [
                {
                    "url": "https://huggingface.co/datasets/nvidia/When2Call/resolve/"
                    + "b" * 40
                    + "/test.jsonl"
                }
            ],
        },
        "scorer_bindings": {"src/evaluation/diversity.py": sha256(diversity.__file__)},
    }
    track = {
        "model_keys": ["test"],
        "chunks": 2,
        "category_counts": {"response_selection": 3},
        "sample": sample,
        "freeze_id": digest(sample),
        "scorer_id": CHOICE_METRIC,
        "gold_sha256": sha256(gold_path),
        "scoring_code_sha256": digest(sample["scorer_bindings"]),
    }
    manifest = {
        "schema": diversity.SCHEMA,
        "models": [model],
        "tracks": {"native": track},
        "chunk_size": 2,
        "configuration_sha256": "d" * 64,
        "protocol": {
            "generation": generation,
            "expected_container_sha256": "e" * 64,
            "hpc_target": {"observed_preflight_versions": {}},
        },
        "files": {},
    }
    manifest["suite_sha256"] = digest(manifest)
    atomic_json(root / "suite.json", manifest)
    (root / "SUITE_ID").write_text(manifest["suite_sha256"])
    atomic_json(root / "configuration.json", {"interpretation": "Synthetic test"})
    monkeypatch.setattr(diversity, "PROJECT_ROOT", tmp_path)
    return diversity.Experiment(root), tmp_path


def returned(experiment, tmp_path, *, omit_last=False):
    output = tmp_path / "results"
    runtime = {
        "container_sha256": "e" * 64,
        "versions": {"safetensors": "0.8.0", "jinja2": "3.1.6"},
        "weights_sha256": {"config.json": "c" * 64, "model.safetensors": "f" * 64},
        "gpu": "NVIDIA RTX A6000",
        "dtype": "bfloat16",
        "attention_implementation": "eager",
        "seed_per_item": 42,
        "generation_config": {
            "do_sample": False,
            "num_beams": 1,
            "max_new_tokens": 512,
            "num_return_sequences": 1,
        },
    }
    bind(
        output / experiment.identifier / "smoke/test/runtime.json",
        {"suite_sha256": experiment.identifier, "status": "gpu_infrastructure_pass"},
    )
    for chunk in range(2):
        items, _ = experiment.inputs("native", "test", chunk)
        destination = experiment.result(output, "native", "test", chunk)
        journal = Journal(
            destination, experiment.request("native", "test", chunk), [i["id"] for i in items]
        )
        runtime_hash = bind(destination / "runtime.json", runtime)
        for item in items:
            if omit_last and item["id"] == "2":
                continue
            journal.start(item["id"], runtime_hash, "fake_job")
            journal.finish(item["id"], likelihood_outcome())
    return output


@pytest.mark.parametrize("partial", [False, True])
def test_bounded_return_collection_preserves_full_denominators_and_database_shape(
    experiment, partial
):
    exp, tmp = experiment
    output = returned(exp, tmp, omit_last=partial)
    destination = tmp / "returns"
    diversity.export(exp, output, destination)
    result = diversity.collect(exp, tmp, destination, "native")
    bundle = json.loads(Path(result["bundle"]).read_text())
    assert result["complete"] is (not partial)
    assert result["expected_cases"] == 3
    assert result["captured_cases"] == (2 if partial else 3)
    assert bundle["report"]["models"][0]["summary"]["accuracy"] == (None if partial else 1.0)
    engine = create_engine("sqlite://")
    initialize(engine)
    assert persist(engine, bundle)["captured_cases"] == result["captured_cases"]
    pending = Path(diversity.plan(exp, output, "native", 100)).read_text().splitlines()
    assert len(pending) == int(partial)
    assert diversity.plan(exp, output, "smoke", 100)


def test_reviewed_protocol_preference_never_uses_accuracy_or_discards_history_early():
    old = scored()
    old.update(
        scorer_id=DECISION,
        categories=["decision_tool_call"],
        category_metrics={"decision_tool_call": {"expected": 100, "captured": 100, "passed": 100}},
        accuracy=1.0,
    )
    new = deepcopy(old)
    new.update(
        scorer_id=CHOICE_METRIC,
        freeze_id="n" * 64,
        accuracy=0.0,
        categories=["response_selection"],
        category_metrics={"response_selection": {"expected": 100, "captured": 100, "passed": 0}},
    )
    assert comparison_panels([old, new]) == [new]
    second = deepcopy(old)
    second["model_id"] = "test/another"
    assert len(comparison_panels([old, second, new])) == 3
