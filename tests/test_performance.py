"""Capability semantics, common-panel aggregation, missingness and real Dash callbacks."""

from copy import deepcopy

from sqlalchemy import create_engine, select

from src.catalog.coverage import scored_coverage
from src.catalog.discovery import entry
from src.dashboard.analytics import build_analysis, filter_models, select_category
from src.dashboard.capabilities import BFCL, DECISION, REFERENCE, capability
from src.dashboard.performance import charts, render
from src.evaluation.result_store import collections
from tests.test_catalog import imported
from tests.test_dashboard import post_callback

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
        "scorer_id": BFCL,
        "collection_id": model + dataset + freeze + protocol,
    }


def snapshot(*edges):
    records = {}
    for edge in edges:
        for kind in ("model", "dataset"):
            repo, sha = edge[f"{kind}_id"], edge[f"{kind}_revision"]
            r = entry(
                kind,
                repo,
                sha,
                origin="test",
                evaluation_status="evaluated",
                completed_counterparts=1,
                parameter_count_reported=1_500_000_000,
                family_group="Test family",
            )
            records[r["entry_id"]] = r
    return {
        "state": "ready",
        "evaluation_evidence_state": "ready",
        "records": list(records.values()),
        "coverage": list(edges),
    }


def test_mapping_requires_reviewed_scorer_and_does_not_invent_argument_or_execution_scores():
    assert capability(BFCL, "multiple") == "tool_selection"
    assert capability(BFCL, "parallel") == "parallel_call"
    assert capability(REFERENCE, "irrelevance") is None
    assert capability("unreviewed", "simple_python") is None
    assert capability(DECISION, "decision_request_for_info") == "response_choice"
    assert capability(BFCL, "multi_step") is None


def test_sample_weighted_accuracy_zero_and_model_score_agree():
    result = build_analysis(snapshot(scored(offset=10)))
    row = result["models"][0]
    assert row["evaluation_score"] == 40
    assert row["scores"] == {
        "single_call": 100.0,
        "tool_selection": 50.0,
        "parallel_call": 100 / 3,
        "abstention": 25.0,
    }
    assert build_analysis(snapshot(scored()))["models"][0]["evaluation_score"] == 0
    assert result["summary"] == {"models": 1, "datasets": 1, "capabilities": 4, "records": 100}


def test_identical_reruns_count_once_and_disagreeing_repeats_are_withheld():
    edge = scored(offset=10)
    result = build_analysis(snapshot(edge, {**edge, "collection_id": "another-import"}))
    assert result["summary"]["records"] == 100
    conflict = {**scored(offset=5), "collection_id": "conflicting"}
    result = build_analysis(snapshot(edge, conflict))
    assert result["summary"]["records"] == 0 and result["conflicts"] == 1


def test_common_panel_prevents_overlapping_samples_and_filters_cannot_cherry_pick_panel():
    a, b = scored(offset=10), scored("org/model-b", offset=5)
    larger = deepcopy(a)
    larger.update(freeze_id="new", collection_id="larger", captured_cases=200)
    for g in larger["category_metrics"].values():
        g["expected"] *= 2
        g["captured"] *= 2
        g["passed"] *= 2
    data = snapshot(a, b, larger)
    result = build_analysis(data)
    assert result["summary"]["records"] == 200  # common two-model 100-item panel wins
    assert len(filter_models(result, search="model-a")) == 1
    assert result["models"][0]["evaluation_score"] == 40
    bigger_b = deepcopy(larger)
    bigger_b.update(model_id="org/model-b", collection_id="larger-b")
    result = build_analysis(snapshot(a, b, larger, bigger_b))
    assert result["summary"]["records"] == 400  # full common panel replaces, never adds


def test_missing_invalid_and_diagnostic_evidence_never_become_zero_benchmark_scores():
    for mutate in (
        lambda e: e.update(complete=False),
        lambda e: e.update(protocol_verified=False),
        lambda e: e["category_metrics"]["parallel"].update(captured=29),
        lambda e: e.update(accuracy=0.99),
        lambda e: e.update(dataset_id="unmapped-source:" + "f" * 64),
    ):
        edge = scored(offset=10)
        mutate(edge)
        assert not build_analysis(snapshot(edge))["models"]
    diagnostic = scored(offset=10)
    diagnostic.update(scorer_id=REFERENCE)
    diagnostic["categories"].remove("irrelevance")
    diagnostic["category_metrics"].pop("irrelevance")
    diagnostic.update(captured_cases=60, accuracy=0.5)
    result = build_analysis(snapshot(diagnostic))
    assert result["models"][0]["completed_datasets"] == 1
    assert result["models"][0]["evaluation_score"] is None
    assert result["summary"]["models"] == 0
    assert filter_models(result) == []


def test_incompatible_datasets_do_not_generate_overall_or_pooled_capability_score():
    result = build_analysis(snapshot(scored(offset=10), scored(dataset="other/dataset", offset=20)))
    row = result["models"][0]
    assert all(v is None for v in row["scores"].values())
    assert row["evaluation_score"] is None


def test_empty_charts_have_no_fake_scores_and_real_figures_use_fixed_score_scale():
    assert not charts([], [])[0].data
    result = build_analysis(snapshot(scored(offset=10)))
    matrix, comparison = charts(result["models"], result["capabilities"])
    assert matrix.data[0].zmin == 0 and matrix.data[0].zmax == 100
    assert comparison.layout.xaxis.range == (0, 100)
    assert "0.0" not in str(render(snapshot())[2])


def test_compact_chart_ticks_keep_distinct_models_full_hover_names_and_scores():
    data = snapshot(
        scored("org/Very-Long-Model-Family-1.5B-Instruct", offset=10),
        scored("org/Very-Long-Model-Family-1.5B-Chat", offset=5),
    )
    analysis = build_analysis(data)
    original = deepcopy(analysis)
    matrix, comparison = charts(analysis["models"], analysis["capabilities"])
    ticks = matrix.layout.yaxis
    assert len(set(ticks.ticktext)) == 2
    assert all(len(label) <= 32 for label in ticks.ticktext)
    assert set(ticks.tickvals) == {r["name"] for r in analysis["models"]}
    assert set(matrix.data[0].y) == set(ticks.tickvals)
    assert matrix.layout.xaxis.tickangle == 0
    assert comparison.layout.legend.x > 1
    assert comparison.layout.scattermode == "group"
    assert all(trace.orientation == "h" for trace in comparison.data)
    assert analysis == original


def test_database_projection_keeps_protocol_identity_without_transferring_full_report():
    engine = create_engine("sqlite://")
    imported(engine, complete=True, collection_id="complete")
    with engine.begin() as c:
        report = c.scalar(select(collections.c.report))
        report.update(
            scoring_code_sha256="c" * 64,
            common_runtime={"gpu": "synthetic"},
            unneeded_large_history="x" * 100000,
        )
        report["sample"].update(
            generation={"max_new_tokens": 512}, scorer_bindings={"scorer": "s" * 64}
        )
        c.execute(collections.update().values(report=report))
    with engine.connect() as c:
        edge = scored_coverage(c, {"evaluation_sources": []})[0]
    assert edge["protocol_verified"] and "category_metrics" in edge
    assert "unneeded_large_history" not in str(edge)
    engine.dispose()


def test_real_callback_renders_capabilities_and_navigation():
    from src.app import create_app

    app = create_app(engine=create_engine("sqlite://"))
    data = snapshot(scored(offset=10))
    result = post_callback(app, "performance-family", [data, "all", "all", "", None, "all"])
    assert result["capability-leaderboard"]["data"][0]["tool_selection"] == 50.0
    assert len(result["capability-heatmap"]["figure"]["data"]) == 1
    styles = post_callback(app, "view", ["performance"])
    assert styles["performance-page"]["style"]["display"] == "block"
    assert styles["catalog-page"]["style"]["display"] == "none"


def test_response_choice_combines_disjoint_counts_and_coverage_remains_partial():
    choice = scored("org/decision-model", dataset="nvidia/When2Call")
    choice.update(
        scorer_id=DECISION,
        categories=["decision_tool_call", "decision_cannot_answer"],
        category_metrics={
            "decision_tool_call": {"expected": 10, "captured": 10, "passed": 10},
            "decision_cannot_answer": {"expected": 30, "captured": 30, "passed": 0},
        },
        captured_cases=40,
        accuracy=0.25,
    )
    analysis = build_analysis(snapshot(scored(offset=10), choice))
    row = next(r for r in analysis["models"] if r["identity"][0] == "org/decision-model")
    assert row["scores"]["response_choice"] == 25
    assert row["scores"]["single_call"] is None
    assert row["coverage"] == "1 / 5" and not row["complete_coverage"]
    assert row["evaluation_score"] is None


def test_unavailable_evidence_is_unknown_rather_than_zero_evaluated_models():
    from tests.test_dashboard import encoded

    data = snapshot(scored())
    data["evaluation_evidence_state"] = "unavailable"
    output = render(data)
    assert "N/A" in encoded(output[0])
    assert output[2] == []
    assert not output[3].data and not output[4].data


def test_category_filter_keeps_task_scores_and_counts_in_their_original_scope():
    analysis = build_analysis(snapshot(scored(offset=10)))
    before = deepcopy(analysis)
    calls = select_category(analysis, "function_calling")
    assert calls["capabilities"] == ["single_call", "tool_selection", "parallel_call"]
    assert calls["models"][0]["scores"] == {
        key: analysis["models"][0]["scores"][key] for key in calls["capabilities"]
    }
    assert calls["models"][0]["coverage"] == "3 / 3"
    assert calls["summary"]["records"] == 60
    decisions = select_category(analysis, "tool_use_decisions")
    assert decisions["models"][0]["scores"] == {"abstention": 25.0}
    assert decisions["summary"]["records"] == 40
    assert analysis == before


def test_dataset_category_tags_do_not_create_unmeasured_model_scores():
    data = snapshot(scored(offset=10))
    row = next(record for record in data["records"] if record["kind"] == "dataset")
    row["documentation_review"] = {
        "repository": row["repository"],
        "revision": row["revision"],
        "capability_mapping": {
            "status": "mapped",
            "capabilities": ["coding_agent"],
            "scope": "recorded_tasks",
        },
    }
    output = render(data, category="coding")
    assert output[2] == []
    assert not output[3].data
    assert "No scores available" in output[3].layout.annotations[0].text
    assert build_analysis(data)["models"][0]["scores"]["single_call"] == 100.0


def test_shared_taxonomy_label_drives_profiles_filters_tables_and_charts(monkeypatch):
    from src.catalog.dataset_metadata import dataset_taxonomy
    from src.dashboard.capabilities import dataset_category_text
    from src.dashboard.performance import layout
    from tests.test_dashboard import encoded
    from tests.test_dashboard_redesign import walk

    taxonomy = dataset_taxonomy()
    monkeypatch.setitem(taxonomy.categories["function_calling"], "label", "Shared tool category")
    data = snapshot(scored(offset=10))
    row = next(record for record in data["records"] if record["kind"] == "dataset")
    row["documentation_review"] = {
        "repository": row["repository"],
        "revision": row["revision"],
        "capability_mapping": {
            "status": "mapped",
            "capabilities": ["single_call"],
            "scope": "recorded_tasks",
        },
    }
    assert dataset_category_text(row) == "Shared tool category"
    control = next(
        node for node in walk(layout()) if getattr(node, "id", None) == "performance-category"
    )
    assert control.options[1] == {"label": "Shared tool category", "value": "function_calling"}
    assert len(control.options) == len(taxonomy.categories) + 1
    output = render(data)
    assert (
        next(c for c in output[1] if c["id"] == "single_call")["name"][0] == "Shared tool category"
    )
    assert "Shared tool category" in encoded(output[3])


def test_missing_score_markers_use_the_same_grouped_chart_axis():
    analysis = build_analysis(
        snapshot(scored(offset=10), scored(dataset="other/dataset", offset=20))
    )
    matrix, _ = charts(analysis["models"], analysis["capabilities"])
    assert set(matrix.data[1].x) <= set(matrix.data[0].x)


def profile_figure(data, kind, identities):
    from src.dashboard.performance import profile_performance
    from tests.test_dashboard_redesign import walk

    return next(
        node.figure
        for node in walk(profile_performance(data, kind, identities))
        if node.to_plotly_json()["type"] == "Graph"
    )


def test_profile_plots_keep_exact_versions_genuine_zeroes_and_separate_datasets():
    a, b = scored(), scored(dataset="other/dataset", offset=10)
    data = snapshot(a, b)
    before = deepcopy(data)
    model = profile_figure(data, "model", {("org/model-a", REV)})
    assert model.layout.showlegend is False
    assert sorted(value for trace in model.data for value in trace.x) == [0.0, 40.0]
    dataset = profile_figure(data, "dataset", {("org/dataset-a", REV)})
    assert list(dataset.data[0].x) == [0.0]
    other_revision = profile_figure(data, "model", {("org/model-a", "b" * 40)})
    assert not other_revision.data
    assert "not been evaluated" in other_revision.layout.annotations[0].text
    assert data == before


def test_profile_point_click_shows_persistent_details_through_dash_callback():
    import json

    from src.app import create_app
    from src.dashboard.catalog import model_profile
    from src.dashboard.performance import profile_performance
    from tests.test_dashboard import encoded
    from tests.test_dashboard_redesign import walk

    data = snapshot(scored(offset=10))
    app = create_app(engine=create_engine("sqlite://"))
    graph = next(
        node
        for node in walk(profile_performance(data, "model", {("org/model-a", REV)}))
        if node.to_plotly_json()["type"] == "Graph"
    )
    key = next(key for key in app.callback_map if '"type":"profile-performance-detail"' in key)
    target = {**graph.id, "type": "profile-performance-detail"}
    source = json.dumps(graph.id, sort_keys=True, separators=(",", ":"))
    response = app.server.test_client().post(
        "/_dash-update-component",
        json={
            "output": key,
            "outputs": {"id": target, "property": "children"},
            "inputs": [
                {
                    "id": source,
                    "property": "clickData",
                    "value": {
                        "points": [
                            {
                                "x": graph.figure.data[0].x[0],
                                "customdata": graph.figure.data[0].customdata[0],
                            }
                        ]
                    },
                }
            ],
            "state": [],
            "changedPropIds": [source + ".clickData"],
        },
    )
    assert response.status_code == 200
    assert "40.0% accuracy" in encoded(response.json)
    assert "dataset-a" in encoded(response.json) and "model-a" in encoded(response.json)
    selected = next(row["entry_id"] for row in data["records"] if row["kind"] == "model")
    assert model_profile(data, selected).children[-1].className == "profile-performance"


def test_profile_empty_states_distinguish_unavailable_and_incomplete_evidence():
    data = snapshot()
    blank = profile_figure(data, "dataset", {("org/dataset-a", REV)})
    assert not blank.data and "not been evaluated" in blank.layout.annotations[0].text
    data["evaluation_evidence_state"] = "unavailable"
    unavailable = profile_figure(data, "dataset", {("org/dataset-a", REV)})
    assert "currently unavailable" in unavailable.layout.annotations[0].text
    incomplete = scored()
    incomplete["complete"] = False
    partial = profile_figure(snapshot(incomplete), "dataset", {("org/dataset-a", REV)})
    assert not partial.data and "No complete, verified" in partial.layout.annotations[0].text


def test_profile_diagnostics_and_multiple_samples_are_preserved_without_averaging():
    a = scored(offset=10)
    b = scored(offset=20, freeze="new-sample")
    figure = profile_figure(snapshot(a, b), "dataset", {("org/dataset-a", REV)})
    assert len(figure.data) == 2
    assert sorted(trace.x[0] for trace in figure.data) == [40.0, 70.0]
    diagnostic = scored(offset=10)
    diagnostic.update(scorer_id=REFERENCE, captured_cases=60, accuracy=0.5)
    diagnostic["categories"].remove("irrelevance")
    diagnostic["category_metrics"].pop("irrelevance")
    figure = profile_figure(snapshot(diagnostic), "dataset", {("org/dataset-a", REV)})
    assert "training-reference diagnostic" in figure.data[0].name
    assert figure.data[0].marker.symbol == "diamond-open"
    conflict = profile_figure(snapshot(a, scored(offset=5)), "dataset", {("org/dataset-a", REV)})
    assert not conflict.data


def test_model_profile_selection_and_details_work_through_dash_callbacks():
    from src.app import create_app
    from tests.test_dashboard import encoded

    data = snapshot(scored())
    app = create_app(engine=create_engine("sqlite://"))
    # The catalog and selection callbacks share inputs; identify selection by output.
    key, callback = next(
        (key, callback)
        for key, callback in app.callback_map.items()
        if "model-profile-select.options" in key
    )
    response = app.server.test_client().post(
        "/_dash-update-component",
        json={
            "output": key,
            "outputs": [output.to_dict() for output in callback["output"]],
            "inputs": [
                dict(item, value=value)
                for item, value in zip(callback["inputs"], [data, "all", None], strict=True)
            ],
            "state": [dict(item, value=None) for item in callback["state"]],
            "changedPropIds": ["catalog-snapshot.data"],
        },
    )
    assert response.status_code == 200
    selected = response.json["response"]["model-profile-select"]["value"]
    detail = post_callback(app, "model-profile-select", [data, selected])
    assert "Performance across datasets" in encoded(detail)


def test_model_links_select_exact_revision_and_allow_later_manual_selection():
    from urllib.parse import parse_qs

    from src.app import create_app
    from src.dashboard.callbacks import requested_model

    first = scored("org/shared-model", offset=10)
    second = deepcopy(first)
    second["model_revision"] = "b" * 40
    data = snapshot(first, second)
    columns, rows = render(data)[1:3]
    assert columns[0]["presentation"] == "markdown"
    targets = [parse_qs(row["name"].split("?", 1)[1].rstrip(")"))["model"][0] for row in rows]
    assert len(set(targets)) == 2
    assert set(targets) == {row["entry_id"] for row in data["records"] if row["kind"] == "model"}
    app = create_app(engine=create_engine("sqlite://"))
    search = "?model=" + targets[1]
    navigation = post_callback(app, "profile-location", [search])
    assert navigation["view"]["value"] == "catalog"
    assert navigation["catalog-status"]["value"] == "all"
    # A restrictive filter and either callback finishing first must not lose the link.
    selected = post_callback(
        app, "catalog-status", [data, "not_evaluated", search], [targets[0], None]
    )
    assert selected["model-profile-select"]["value"] == targets[1]
    assert targets[1] in {option["value"] for option in selected["model-profile-select"]["options"]}
    # Snapshot/filter updates must not undo a later manual checkpoint selection.
    selected = post_callback(app, "catalog-status", [data, "all", search], [targets[0], targets[1]])
    assert selected["model-profile-select"]["value"] == targets[0]
    assert requested_model("?model=javascript:bad") is None
    assert requested_model(search + "&model=" + targets[0]) is None
