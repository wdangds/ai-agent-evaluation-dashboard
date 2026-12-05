"""Focused chunk/union/resume checks; no downloads, models, GPU or hosted database."""

from copy import deepcopy

import pytest

from src.evaluation.checkpoints import Journal
from src.evaluation.full_suite_bundle import partition
from src.evaluation.full_suite_collect import empty_cases, merge_cases, summarize
from src.evaluation.full_suite_control import task_state
from src.evaluation.scored_runner import request_binding


def test_partition_keeps_every_record_once_including_short_last_chunk():
    rows = list(range(243))
    chunks = list(partition(rows, 100))
    assert [len(c) for c in chunks] == [100, 100, 43]
    assert [r for c in chunks for r in c] == rows
    with pytest.raises(ValueError):
        list(partition(rows, 0))


def test_pilot_chunk_union_rejects_overlap_and_does_not_score_missing_as_wrong():
    coverage = {
        "items": [{"id": f"i{i}", "category": "c"} for i in range(4)],
        "models": [{"key": "m"}],
    }
    pilot = empty_cases(coverage["items"][:2], "m")
    for row in pilot:
        row.update(state="completed", passed=True, parseable=True)
    parts = [{"cases": pilot}]
    rows = merge_cases(coverage, parts)
    summary = summarize(rows, {"c": 4}, None)
    assert summary["coverage"] == 0.5
    assert summary["accuracy"] is None
    assert summary["categories"]["c"]["passed"] == 2
    assert summary["categories"]["c"]["accuracy"] is None
    with pytest.raises(ValueError, match="Overlapping"):
        merge_cases(coverage, parts + parts)
    wrong = deepcopy(pilot)
    wrong[0]["category"] = "different"
    with pytest.raises(ValueError, match="Unknown"):
        merge_cases(coverage, [{"cases": wrong}])


def test_complete_union_scores_by_examples_not_average_of_chunk_percentages():
    items = [{"id": f"i{i}", "category": "c"} for i in range(4)]
    rows = empty_cases(items, "m")
    for i, row in enumerate(rows):
        row.update(state="completed", passed=i == 0, parseable=True)
    assert summarize(rows, {"c": 4}, None)["accuracy"] == 0.25


def test_planning_is_read_only_and_captured_outcomes_are_not_resubmitted(tmp_path):
    execution = {"execution_id": "execution"}
    manifest = {"freeze_id": "frozen", "selected_ids": ["a"], "protocol": {"generation": {}}}
    model = {"key": "m", "model_id": "publisher/m", "revision": "pinned"}
    gate = {"validated": True}
    output = tmp_path / "m"
    assert task_state(output, execution, manifest, model, gate) == "pending"
    assert not output.exists()
    journal = Journal(output, request_binding(execution, manifest, model, gate), ["a"])
    for _ in range(3):
        journal.start("a", "runtime", "job")
        journal.finish("a", {"state": "infrastructure_failure"})
    assert task_state(output, execution, manifest, model, gate) == "exhausted"
    other = tmp_path / "captured"
    journal = Journal(other, request_binding(execution, manifest, model, gate), ["a"])
    journal.start("a", "runtime", "job")
    journal.finish("a", {"state": "truncated"})
    assert task_state(other, execution, manifest, model, gate) == "complete"


def test_full_collection_accepts_actual_counts_instead_of_fixed_500():
    from src.evaluation.execution_bundle import digest
    from src.evaluation.result_store import validate

    items = [{"id": f"i{i}", "category": "c"} for i in range(3)]
    cases = empty_cases(items, "m")
    for row in cases:
        row.update(
            state="completed",
            passed=False,
            parseable=True,
            attempt_count=1,
            record_sha256="a" * 64,
            output_sha256="b" * 64,
            input_tokens=10,
            output_tokens=10,
            generation_seconds=1.0,
        )
    report = {
        "schema": "agent-scored-collection-v1",
        "sample": {
            "design": "full-eligible-ten-checkpoint-v2",
            "categories": ["c"],
            "category_counts": {"c": 3},
            "selected_ids_sha256": digest([i["id"] for i in items]),
            "selected_categories_sha256": digest(items),
        },
        "scorer_id": "training-reference-call-multiset-v1",
        "models": [
            {
                "model_key": "m",
                "execution_id": "aggregate",
                "summary": summarize(cases, {"c": 3}, None),
            }
        ],
        "sources": [{"execution_id": "aggregate", "model_keys": ["m"]}],
        "expected_cases": 3,
        "captured_cases": 3,
        "complete": True,
        "cases_sha256": digest(cases),
    }
    report["collection_id"] = digest(report)
    assert validate({"report": report, "cases": cases})[0]["expected_cases"] == 3
