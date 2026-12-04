"""Analytical placeholders and synthetic future results; nothing is published to Supabase."""

from copy import deepcopy

from sqlalchemy import create_engine, select

from src.catalog.coverage import scored_coverage
from src.catalog.discovery import entry
from src.dashboard.performance import (
    artifact_id,
    matrix_figure,
    measurement_rows,
    options_for,
    point_details,
    rank_rows,
    ranking_table,
    scatter_figure,
)
from src.evaluation.result_store import collections, models
from tests.test_catalog import imported
from tests.test_dashboard import encoded, post_callback

REV = "a" * 40


def scored(
    model="org/model-a", dataset="org/dataset-a", *, offset=0, protocol="p" * 64, freeze="f" * 64
):
    expected = [10, 20, 30, 40]
    passed = [min(n, offset) for n in expected]
    categories = dict(
        zip(
            ("simple_python", "multiple", "parallel", "irrelevance"),
            [
                {"expected": n, "captured": n, "passed": p}
                for n, p in zip(expected, passed, strict=True)
            ],
            strict=True,
        )
    )
    return {
        "model_id": model,
        "model_revision": REV,
        "dataset_id": dataset,
        "dataset_revision": REV,
        "complete": True,
        "captured_cases": 100,
        "accuracy": sum(passed) / 100,
        "category_metrics": categories,
        "categories": list(categories),
        "protocol_id": protocol,
        "protocol_verified": True,
        "freeze_id": freeze,
        "scorer_id": "synthetic-scorer",
        "collection_id": model + dataset + freeze + protocol,
    }


def snapshot(*edges):
    records = {}
    for edge in edges:
        for kind in ("model", "dataset"):
            repository, sha = edge[f"{kind}_id"], edge[f"{kind}_revision"]
            record = entry(
                kind,
                repository,
                sha,
                origin="reviewed_pin" if kind == "model" else "profile_pin",
                source_url=f"https://huggingface.co/{repository}",
                purpose="evaluation",
                profile_status="profiled",
                scope="Synthetic dataset description",
            )
            records[record["entry_id"]] = record
    return {
        "state": "ready",
        "evaluation_evidence_state": "ready",
        "records": list(records.values()),
        "coverage": list(edges),
    }


def key(kind, repository):
    return artifact_id(kind, repository, REV)


def test_empty_placeholders_have_no_fake_points_scores_or_ranks():
    data = snapshot(scored())
    data["coverage"] = []
    assert measurement_rows(data) == []
    for kind, repository in (("model", "org/model-a"), ("dataset", "org/dataset-a")):
        figure = scatter_figure(data, kind, key(kind, repository))
        assert len(figure.data) == 0
        assert "No performance values plotted" in figure.layout.annotations[0].text
        assert figure.layout.yaxis.range == (-3, 103)
    matrix = matrix_figure(data, [key("model", "org/model-a")], [key("dataset", "org/dataset-a")])
    assert len(matrix.data) == 0
    assert matrix.layout.xaxis.ticktext == ("org/dataset-a · aaaaaaaaaaaa",)
    assert "No task ranking" in encoded(ranking_table(data, [], [], "overall", "all"))
    unavailable = deepcopy(data)
    unavailable["evaluation_evidence_state"] = "unavailable"
    assert "unavailable" in scatter_figure(unavailable, "model", None).layout.annotations[0].text


def test_measurements_weight_denominators_preserve_zero_and_task_categories():
    data = snapshot(scored(offset=10))
    assert measurement_rows(data)[0]["score"] == 0.4
    calls = measurement_rows(data, "function_calling")[0]
    assert calls["passed"] == 30 and calls["total"] == 60 and calls["score"] == 0.5
    assert measurement_rows(data, "simple_python")[0]["score"] == 1.0
    assert measurement_rows(data, "irrelevance")[0]["score"] == 0.25
    assert measurement_rows(data, "unsupported-agent-task") == []
    zero = measurement_rows(snapshot(scored()))[0]
    assert zero["score"] == 0
    assert zero["interval"][0] == 0 and zero["interval"][1] > 0
    assert measurement_rows(data, protocol="another-protocol") == []


def test_partial_unknown_and_invalid_denominators_are_withheld():
    for mutate in (
        lambda e: e.update(complete=False),
        lambda e: e.update(protocol_verified=False),
        lambda e: e.update(category_metrics={}),
        lambda e: e["category_metrics"]["parallel"].update(captured=29),
        lambda e: e["category_metrics"]["parallel"].update(expected=0),
        lambda e: e["category_metrics"]["parallel"].update(passed=100),
        lambda e: e.update(accuracy=0.9),
    ):
        edge = scored(offset=10)
        mutate(edge)
        assert measurement_rows(snapshot(edge)) == []
    edge = scored(offset=10)
    del edge["category_metrics"]["parallel"]
    assert measurement_rows(snapshot(edge), "function_calling") == []


def test_ranks_keep_ties_and_separate_samples_datasets_and_protocols():
    data = snapshot(
        scored(offset=10),
        scored("org/model-b", offset=10),
        scored("org/model-c", offset=0),
        scored("org/model-c", freeze="other-sample", offset=20),
        scored("org/model-c", protocol="other-protocol", offset=20),
        scored("org/model-c", dataset="org/dataset-b", offset=20),
    )
    rows = rank_rows(measurement_rows(data))
    group = [
        r
        for r in rows
        if r["freeze_id"] == "f" * 64
        and r["protocol_id"] == "p" * 64
        and r["dataset_id"] == "org/dataset-a"
    ]
    assert [r["rank"] for r in group] == [1, 1, 3]
    assert all(r["peers"] == 3 for r in group)
    assert all(r["rank"] == 1 and r["peers"] == 1 for r in rows if r not in group)


def test_matrix_preserves_missing_pairs_and_zero_and_click_details():
    data = snapshot(scored(), scored("org/model-b", dataset="org/dataset-b", offset=10))
    data["records"].append(entry("model", "org/unevaluated", REV, origin="weekly_search"))
    data["records"].append(entry("dataset", "org/unmeasured", REV, origin="weekly_search"))
    models = [key("model", r) for r in ("org/model-a", "org/model-b", "org/unevaluated")]
    datasets = [key("dataset", r) for r in ("org/dataset-a", "org/dataset-b", "org/unmeasured")]
    figure = matrix_figure(data, models, datasets)
    assert figure.data[0].z[0][0] == 0.0
    assert figure.data[0].z[0][1] is None
    assert len(figure.data[0].z) == 3 and len(figure.data[0].z[0]) == 3
    assert all(value is None for value in figure.data[0].z[2])
    assert figure.data[0].zmin == 0 and figure.data[0].zmax == 100
    click = {"points": [{"customdata": list(figure.data[0].customdata[0][0])}]}
    detail = encoded(point_details(click, figure.to_dict(), data))
    assert "org/dataset-a" in detail and "Synthetic dataset description" in detail
    assert "0.0%" in detail and "Dataset revision" in detail and "synthetic-scorer" in detail
    gap = {"points": [{"customdata": [None, "overall"]}]}
    assert "unmeasured or no longer visible" in encoded(point_details(gap, figure.to_dict(), data))


def test_scatter_both_directions_error_bars_and_stale_selection():
    data = snapshot(
        scored(offset=10),
        scored(dataset="org/dataset-b", offset=20),
        scored("org/model-b", offset=5),
    )
    model = scatter_figure(data, "model", key("model", "org/model-a"))
    assert sum(len(trace.y) for trace in model.data) == 2
    dataset = scatter_figure(data, "dataset", key("dataset", "org/dataset-a"))
    assert sum(len(trace.y) for trace in dataset.data) == 2
    assert all(trace.mode == "markers" and trace.error_y.symmetric is False for trace in model.data)
    click = {"points": [{"customdata": list(model.data[0].customdata[0])}]}
    filtered = scatter_figure(data, "model", key("model", "org/model-b"))
    assert "no longer visible" in encoded(point_details(click, filtered.to_dict(), data))
    for invalid in (None, {}, {"points": []}, {"points": [{"customdata": "malformed"}]}):
        assert "Inspect a scored point" in encoded(point_details(invalid, model.to_dict(), data))


def test_database_coverage_exposes_metrics_and_separates_generation_protocols():
    engine = create_engine("sqlite://")
    try:
        imported(engine, complete=True, collection_id="complete")
        with engine.begin() as connection:
            report = connection.scalar(select(collections.c.report))
            report.update(scoring_code_sha256="c" * 64, common_runtime={"gpu": "synthetic"})
            report["sample"].update(
                generation={"max_new_tokens": 512}, scorer_bindings={"scorer": "s" * 64}
            )
            connection.execute(collections.update().values(report=report))
        with engine.connect() as connection:
            first = scored_coverage(connection, {"evaluation_sources": []})[0]
        assert first["protocol_verified"]
        assert "category_metrics" in first
        with engine.begin() as connection:
            alternate = dict(connection.execute(select(collections)).mappings().one())
            alternate["collection_id"] = "alternate"
            alternate["report"] = deepcopy(report)
            alternate["report"]["collection_id"] = "alternate"
            alternate["report"]["sample"]["generation"]["max_new_tokens"] = 128
            connection.execute(collections.insert().values(alternate))
            model = dict(connection.execute(select(models)).mappings().one())
            connection.execute(models.insert().values({**model, "collection_id": "alternate"}))
        with engine.connect() as connection:
            variants = scored_coverage(connection, {"evaluation_sources": []})
        assert len(variants) == 2
        assert first["protocol_id"] in {row["protocol_id"] for row in variants}
        assert len({row["protocol_id"] for row in variants}) == 2
    finally:
        engine.dispose()


def test_real_dash_callbacks_select_plot_and_inspect_future_data():
    from src.app import create_app

    data = snapshot(scored(offset=10), scored("org/model-b", offset=5))
    app = create_app(engine=create_engine("sqlite://"))
    assert app.server.test_client().get("/_dash-layout").status_code == 200
    choices = post_callback(app, "catalog-snapshot", [data], [None, None, "all", None, None])
    model = choices["perf-model"]["value"]
    dataset = choices["perf-dataset"]["value"]
    models = choices["perf-matrix-models"]["value"]
    datasets = choices["perf-matrix-datasets"]["value"]
    assert model in {o["value"] for o in options_for(data, "model")}
    rendered = post_callback(
        app, "perf-task", [data, model, dataset, "overall", "all", models, datasets]
    )
    figure = rendered["perf-model-chart"]["figure"]
    assert figure["data"][0]["y"] == [40.0]
    click = {"points": [{"customdata": figure["data"][0]["customdata"][0]}]}
    detail = post_callback(app, "perf-model-chart", [click, figure], [data])
    assert "org/dataset-a" in encoded(detail)
    choices = post_callback(app, "catalog-snapshot", [data], [model, dataset, "all", [], []])
    assert choices["perf-matrix-models"]["value"] == []
    styles = post_callback(app, "view", ["performance"])
    assert styles["performance-page"]["style"]["display"] == "block"
    assert styles["catalog-page"]["style"]["display"] == "none"
