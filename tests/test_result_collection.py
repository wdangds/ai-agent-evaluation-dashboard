"""Synthetic three-model collection, archive isolation and transactional score storage."""

import io
import json
import tarfile
import time
from copy import deepcopy

import pytest
from sqlalchemy import create_engine, event, func, select

from src.evaluation.checkpoints import Journal, bind
from src.evaluation.collection import collect, extract_archives, plan
from src.evaluation.execution_bundle import (
    digest,
    execution_models,
    read_json,
    read_rows,
    verify_execution,
)
from src.evaluation.result_store import (
    cases,
    collections,
    initialize,
    persist,
    read_latest,
    totals,
    validate,
)
from src.evaluation.scored_runner import request_binding, run_items
from tests.test_scored_evaluation import FakeBackend, bundled, extension_archive  # noqa: F401


@pytest.fixture
def cohort(bundled, tmp_path):  # noqa: F811 - imported pytest fixture
    original, frozen, _, _ = bundled
    hermes, _, _ = extension_archive(bundled, tmp_path)
    manifest = read_json(frozen / "manifest.json")
    entries = []
    for root in (original, hermes):
        execution, parent, _ = verify_execution(root)
        entries.append(
            {
                "execution_id": execution["execution_id"],
                "execution_root": str(root),
                "model_keys": [m["key"] for m in execution_models(execution, parent, root)],
            }
        )
    config = {
        "cohort_id": "synthetic-three-model-test",
        "freeze_id": manifest["freeze_id"],
        "frozen_directory": str(frozen),
        "expected_model_keys": ["smollm2", "granite33", "hermes2"],
        "executions": entries,
    }
    path = tmp_path / "collection.json"
    path.write_text(json.dumps(config))
    return path, tmp_path / "returned", (original, hermes)


def generate(root, results, key, *, limit=None, container="c" * 64):
    execution, manifest, directory = verify_execution(root)
    model = next(m for m in execution_models(execution, manifest, root) if m["key"] == key)
    target = results / execution["execution_id"] / key
    versions = {
        **manifest["protocol"]["hpc_target"]["observed_preflight_versions"],
        "safetensors": "0.8.0",
        "jinja2": "3.1.6",
    }
    gate = {
        "execution_id": execution["execution_id"],
        "container_sha256": container,
        "versions": versions,
        "tokenization_sha256": {key: "t" * 64},
    }
    bind(target / "runtime_gate.json", gate)
    journal = Journal(
        target, request_binding(execution, manifest, model, gate), manifest["selected_ids"]
    )
    runtime = {
        "container_sha256": container,
        "versions": versions,
        "tokenization_sha256": "t" * 64,
        "weights_sha256": {
            "config.json": model["files"]["config.json"],
            "model.safetensors": "a" * 64,
        },
        "gpu": "NVIDIA RTX A6000",
        "dtype": "bfloat16",
        "attention_implementation": "eager",
        "seed_per_item": 42,
        "generation_config": {
            "max_new_tokens": 512,
            "do_sample": False,
            "num_beams": 1,
            "num_return_sequences": 1,
            "eos_token_id": 2 if key == "hermes2" else 1,
        },
    }
    runtime_sha = bind(target / "runtime.json", runtime)
    prompts = read_rows(directory / f"prompts-{key}.jsonl")
    run_items(
        journal,
        prompts[:limit],
        FakeBackend(),
        runtime_sha,
        "synthetic_job",
        time.monotonic() + 1000,
        lambda: False,
    )
    return target


@pytest.fixture
def complete(cohort):
    config, results, (original, hermes) = cohort
    for root, key in ((original, "smollm2"), (original, "granite33"), (hermes, "hermes2")):
        generate(root, results, key)
    return collect(config, results=results)


@pytest.fixture
def database():
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def constraints(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

    initialize(engine)
    yield engine
    engine.dispose()


def reseal(bundle):
    bundle["report"]["cases_sha256"] = digest(bundle["cases"])
    bundle["report"]["collection_id"] = digest(
        {k: v for k, v in bundle["report"].items() if k != "collection_id"}
    )
    return bundle


def test_queued_plan_never_creates_scores(cohort):
    config, results, _ = cohort
    summary = plan(config)
    assert summary["planned_cases"] == 600 and summary["scores_published"] is False
    with pytest.raises(ValueError, match="No captured benchmark outcomes"):
        collect(config, results=results)


def test_complete_cohort_has_shared_cases_and_no_raw_text(complete):
    report, rows = validate(complete)
    assert report["complete"] is True and report["captured_cases"] == 600
    assert len(rows) == 600 and all(m["summary"]["accuracy"] == 1 for m in report["models"])
    assert all(m["summary"]["categories"]["parallel"]["expected"] == 50 for m in report["models"])
    assert "rendered_prompt" not in json.dumps(complete)
    assert not any("output" in row or "gold" in row for row in rows)


def test_partial_coverage_keeps_missing_models_and_withholds_accuracy(cohort):
    config, results, (original, _) = cohort
    generate(original, results, "smollm2", limit=7)
    bundle = collect(config, results=results)
    validate(bundle)
    assert bundle["report"]["complete"] is False and bundle["report"]["captured_cases"] == 7
    assert len(bundle["cases"]) == 600
    assert all(m["summary"]["accuracy"] is None for m in bundle["report"]["models"])


def test_incompatible_runtime_is_rejected_before_publication(cohort):
    config, results, (original, hermes) = cohort
    generate(original, results, "smollm2", limit=1)
    generate(hermes, results, "hermes2", limit=1, container="d" * 64)
    with pytest.raises(ValueError, match="incompatible"):
        collect(config, results=results)


@pytest.mark.parametrize(
    "name,kind",
    [
        ("../outside", "file"),
        ("/absolute", "file"),
        ("abc/hermes2/link", "link"),
        ("unknown/model/file", "file"),
    ],
)
def test_archive_extraction_refuses_unsafe_paths_and_links(tmp_path, name, kind):
    archive = tmp_path / "bad.tar.gz"
    with tarfile.open(archive, "w:gz") as stream:
        member = tarfile.TarInfo(name)
        if kind == "link":
            member.type, member.linkname = tarfile.SYMTYPE, "/tmp/outside"
            stream.addfile(member)
        else:
            member.size = 1
            stream.addfile(member, io.BytesIO(b"x"))
    with pytest.raises(ValueError, match="Unsafe"):
        extract_archives([archive], tmp_path / "extract", {"abc": ["hermes2"]})


def test_archive_collection_matches_directory_results(cohort, tmp_path):
    config, results, (original, hermes) = cohort
    generate(original, results, "smollm2", limit=1)
    generate(hermes, results, "hermes2", limit=1)
    archives = []
    for folder in results.iterdir():
        archive = tmp_path / f"{folder.name}.tar.gz"
        with tarfile.open(archive, "w:gz") as stream:
            stream.add(folder, arcname=folder.name)
        archives.append(archive)
    directory = collect(config, results=results)
    returned = collect(config, archives=archives)
    assert directory["cases"] == returned["cases"]
    assert returned["report"]["captured_cases"] == 2
    assert len(returned["report"]["archives"]) == 2
    with pytest.raises(ValueError, match="Duplicate"):
        collect(config, archives=[*archives, archives[0]])


def test_database_replay_checksums_and_fixed_denominators(database, complete):
    receipt = persist(database, complete)
    assert persist(database, complete) == receipt
    assert receipt["stored_totals"] == {
        "evaluation_samples": 1,
        "evaluation_collections": 1,
        "evaluation_model_results": 3,
        "evaluation_case_results": 600,
    }
    broken = deepcopy(complete)
    broken["report"]["models"][0]["summary"]["categories"]["parallel"]["expected"] = 49
    reseal(broken)
    with pytest.raises(ValueError, match="Category summary"):
        persist(database, broken)
    assert totals(database) == receipt["stored_totals"]


def test_finalized_output_cannot_change_in_later_import(database, complete):
    persist(database, complete)
    changed = deepcopy(complete)
    changed["cases"][0]["record_sha256"] = "f" * 64
    reseal(changed)
    with pytest.raises(ValueError, match="finalized output changed"):
        persist(database, changed)
    assert totals(database)["evaluation_collections"] == 1


def test_complete_collection_survives_later_partial_import(database, complete, cohort):
    persist(database, complete)
    config, results, (original, _) = cohort
    execution, _, _ = verify_execution(original)
    model = results / execution["execution_id"] / "smollm2/cases"
    next(model.glob("*.json")).unlink()
    partial = collect(config, results=results)
    persist(database, partial)
    latest = read_latest(database, complete["report"]["cohort_id"])
    assert latest["report"]["collection_id"] == complete["report"]["collection_id"]
    assert totals(database)["evaluation_collections"] == 2
    assert totals(database)["evaluation_case_results"] == 1199
    assert partial["report"]["expected_cases"] == 600


def test_failure_rolls_back_the_entire_import(database, complete):
    @event.listens_for(database, "before_cursor_execute")
    def fail(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO evaluation_case_results"):
            raise RuntimeError("synthetic interruption")

    with pytest.raises(RuntimeError, match="synthetic interruption"):
        persist(database, complete)
    with database.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(collections)) == 0
        assert connection.scalar(select(func.count()).select_from(cases)) == 0


def test_prefect_database_failure_preserves_complete_pointer(monkeypatch, tmp_path, complete):
    from src.orchestration import evaluation_flow as workflow

    for name in ("score_cohort", "promote"):
        monkeypatch.setattr(workflow, name, getattr(workflow, name).fn)
    saved = tmp_path / "bundle.json"
    saved.write_text(json.dumps(complete))
    output = tmp_path / "flow"
    output.mkdir()
    pointer = output / "latest_complete.json"
    pointer.write_text("previous-complete")

    def fail(*args):
        raise RuntimeError("database failed")

    monkeypatch.setattr(workflow, "publish_cohort", fail)
    with pytest.raises(RuntimeError, match="database failed"):
        workflow.evaluation_collection_flow.fn(
            saved_bundle=str(saved), output=str(output), target="hosted"
        )
    assert pointer.read_text() == "previous-complete"


def test_database_errors_are_redacted_and_connections_closed(monkeypatch, tmp_path, complete):
    from src.evaluation import result_pipeline

    class Broken:
        disposed = False

        @property
        def url(self):
            raise RuntimeError("secret-database-password")

        def dispose(self):
            self.disposed = True

    engine = Broken()
    monkeypatch.setattr(result_pipeline, "database", lambda target: engine)
    path = tmp_path / "bundle.json"
    path.write_text(json.dumps(complete))
    with pytest.raises(RuntimeError) as error:
        result_pipeline.publish(path, target="hosted")
    assert "secret-database-password" not in str(error.value)
    assert error.value.__suppress_context__ is True and engine.disposed is True


def test_expanded_cohort_preserves_declared_execution_inventory(database, complete):
    expanded = deepcopy(complete)
    model = deepcopy(expanded["report"]["models"][0])
    original_key = model["model_key"]
    model.update(model_key="added_checkpoint", model_id="test/added", execution_id="d" * 64)
    expanded["report"]["models"].append(model)
    expanded["report"]["sources"].append(
        {"execution_id": "d" * 64, "model_keys": ["added_checkpoint"], "extension_id": None}
    )
    added = [
        {**row, "model_key": "added_checkpoint"}
        for row in expanded["cases"]
        if row["model_key"] == original_key
    ]
    expanded["cases"].extend(added)
    expanded["report"]["expected_cases"] += len(added)
    expanded["report"]["captured_cases"] += len(added)
    reseal(expanded)
    assert persist(database, expanded)["stored_totals"]["evaluation_model_results"] == 4
    assert validate(expanded)[0]["captured_cases"] == 800
    broken = deepcopy(expanded)
    broken["report"]["models"][-1]["execution_id"] = "e" * 64
    reseal(broken)
    with pytest.raises(ValueError, match="declared execution cohort"):
        validate(broken)
