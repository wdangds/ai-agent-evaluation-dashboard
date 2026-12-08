"""Navigation contract, component dependency integrity and deployment compatibility."""

import gzip
import json
from copy import deepcopy

from sqlalchemy import create_engine

from src.app import create_app
from src.dashboard.analytics import build_analysis
from src.dashboard.pages import PAGES


def walk(node):
    if isinstance(node, (list, tuple)):
        for child in node:
            yield from walk(child)
    elif hasattr(node, "to_plotly_json"):
        yield node
        yield from walk(getattr(node, "children", None))


def test_exact_five_tabs_landing_page_and_all_callback_ids_exist():
    app = create_app(engine=create_engine("sqlite://"))
    nodes = list(walk(app.layout()))
    navigation = next(n for n in nodes if getattr(n, "id", None) == "view")
    assert navigation.value == "performance"
    assert [(n.label, n.value) for n in navigation.children] == list(PAGES)
    assert len(PAGES) == 5
    ids = [n.id for n in nodes if getattr(n, "id", None)]
    assert len(ids) == len(set(ids))
    assert not {
        "models-page",
        "methodology-page",
        "model-snapshot",
        "overview",
        "perf-model",
        "perf-dataset",
    } & set(ids)
    from src.dashboard.performance import profile_performance

    dynamic_ids = [
        n.id for n in walk(profile_performance({}, "model", set())) if getattr(n, "id", None)
    ]

    def known_id(identifier):
        if isinstance(identifier, str) and identifier.startswith("{"):
            identifier = json.loads(identifier)
        if isinstance(identifier, dict):
            return any(
                identifier.keys() == actual.keys() and identifier["type"] == actual["type"]
                for actual in dynamic_ids
            )
        return identifier in ids

    for callback in app.callback_map.values():
        for component in callback["inputs"] + callback["state"]:
            assert known_id(component["id"])
        outputs = (
            callback["output"] if isinstance(callback["output"], list) else [callback["output"]]
        )
        assert all(known_id(o.component_id) for o in outputs)
    page = next(node for node in nodes if getattr(node, "id", None) == "catalog-page")
    assert page.children[0].id == "model-overview-charts"
    assert page.children[1].children == "Model Profiles"
    assert page.children[-1].id == "model-profile-detail"
    for path in ("/", "/_dash-layout", "/_dash-dependencies", "/assets/dashboard.css", "/healthz"):
        assert app.server.test_client().get(path).status_code == 200


def test_saved_real_scores_are_unchanged_and_snapshot_is_not_mutated():
    with gzip.open("tests/fixtures/dashboard_reviewed_2026_12_07.json.gz", "rt") as f:
        data = json.load(f)["sections"]["catalog"]["value"]
    before = deepcopy(data)
    analysis = build_analysis(data)
    assert analysis["summary"] == {"models": 10, "datasets": 1, "capabilities": 4, "records": 2000}
    actual = {r["identity"]: r["evaluation_score"] for r in analysis["models"]}
    assert actual == {
        (e["model_id"], e["model_revision"]): 100 * e["accuracy"] for e in data["coverage"]
    }
    assert data == before


def test_wsgi_entry_point_remains_compatible():
    import app as entry_point

    assert entry_point.server is entry_point.app.server


def test_measurement_chart_keeps_zeroes_and_reconciles_missing_values():
    from src.dashboard.quality_views import availability_figure

    units = [
        {
            "metrics": {
                "rows_seen": 10,
                "duplicate_initial_input_rows": 0,
                "distributions": {"initial_input_tokens": {"p95": 0}},
            }
        },
        {"metrics": {"rows_seen": 5}},
        {"metrics": {}},
    ]
    result = availability_figure(units)
    assert list(next(trace for trace in result.data if trace.name == "Measured").x) == [2, 1, 1]
    assert [sum(trace.x[i] for trace in result.data) for i in range(3)] == [3, 3, 3]


def test_visual_overview_counts_one_version_per_dataset_without_mutation():
    from src.dashboard.datasets import merge_snapshot
    from src.dashboard.quality_views import overview

    with gzip.open("data/sample/dashboard_snapshot.json.gz", "rt") as source:
        sections = json.load(source)["sections"]
    snapshot = merge_snapshot(sections["snapshot"]["value"], sections["catalog"]["value"])
    before = deepcopy(snapshot)
    graphs = [node for node in walk(overview(snapshot)) if node.to_plotly_json()["type"] == "Graph"]
    audit = graphs[1].figure
    assert sum(trace.x[0] for trace in audit.data) == len(
        {row["repository"] for row in snapshot["dataset_records"]}
    )
    assert snapshot == before


def test_website_has_no_downloads_table_exports_or_image_export_controls():
    from src.dashboard.catalog import catalog_charts, model_profile
    from src.dashboard.datasets import merge_snapshot, selected_summary

    with gzip.open("data/sample/dashboard_snapshot.json.gz", "rt") as source:
        sections = json.load(source)["sections"]
    catalog = sections["catalog"]["value"]
    snapshot = merge_snapshot(sections["snapshot"]["value"], catalog)
    app = create_app()
    nodes = list(
        walk(
            [
                app.layout(),
                model_profile(
                    catalog,
                    next(row["entry_id"] for row in catalog["records"] if row["kind"] == "model"),
                ),
                catalog_charts(catalog),
                selected_summary(snapshot, snapshot["dataset_records"][0]["entry_id"]),
            ]
        )
    )
    for node in nodes:
        kind = node.to_plotly_json()["type"]
        assert kind != "Download"
        if kind == "DataTable":
            assert node.export_format == "none"
        if kind == "Graph":
            assert node.config["displayModeBar"] is False
        if kind == "Button":
            assert not any(word in str(node.children).lower() for word in ("download", "export"))
    for key, callback in app.callback_map.items():
        assert "download" not in key.lower()
        assert all("download" not in spec["id"].lower() for spec in callback["inputs"])


def test_compact_sql_reader_preserves_conflicting_repeated_scores():
    from sqlalchemy import select

    from src.catalog.coverage import scored_coverage
    from src.evaluation.result_store import collections, models
    from tests.test_catalog import imported

    engine = create_engine("sqlite://")
    imported(engine, complete=True, collection_id="one")
    with engine.begin() as connection:
        original = dict(connection.execute(select(collections)).mappings().one())
        clone = {**original, "collection_id": "two", "report": deepcopy(original["report"])}
        clone["report"]["collection_id"] = "two"
        connection.execute(collections.insert().values(clone))
        model = dict(connection.execute(select(models)).mappings().one())
        model["summary"] = {**model["summary"], "accuracy": 1.0}
        connection.execute(models.insert().values({**model, "collection_id": "two"}))
    with engine.connect() as connection:
        evidence = scored_coverage(connection, {"evaluation_sources": []})
    assert len(evidence) == 2
    assert {row["accuracy"] for row in evidence} == {0.0, 1.0}
    engine.dispose()


def test_dataset_overview_precedes_selection_without_catalog_tables():
    from src.dashboard.pages import dataset_layout

    page = dataset_layout()
    assert page.children[0].id == "dataset-quality-overview"
    nodes = list(walk(page))
    ids = [getattr(n, "id", None) for n in nodes]
    assert (
        ids.index("comparison-chart")
        < ids.index("dataset-filter")
        < ids.index("dataset-selected-summary")
    )
    assert ids.index("dataset-profile") < ids.index("profile-choice")
    assert not {
        "dataset-catalog-table",
        "profile-comparison-table",
        "purpose-filter",
        "status-filter",
        "sort",
    } & set(ids)


def test_row_distribution_uses_numeric_values_and_keeps_scan_scopes_separate():
    from src.dashboard.views import comparison_figure
    from tests.test_dashboard import unit

    profiles = [unit(str(i), "data", rows) for i, rows in enumerate([0, 10, 10, None])]
    sample = unit("sample", "other", 1000)
    sample["coverage"] = "Nonrandom content sample"
    chart = comparison_figure([*profiles, sample], "rows")
    full = next(t for t in chart.data if t.name == "Selected complete files")
    assert chart.layout.xaxis.type == "log" and all(t.type == "scatter" for t in chart.data)
    assert list(full.x) == [10, 10]
    assert list(full.y) == [100, 100]
    assert "Zero-row profiles: 1" in chart.layout.annotations[0].text
    assert list(next(t for t in chart.data if t.name == "Nonrandom content sample").x) == [1000]
    assert chart.layout.meta["measured_profiles"] == 4
    assert chart.layout.meta["missing_profiles"] == 1


def test_audit_applicability_counts_reconcile_and_findings_stay_distinct():
    from src.dashboard.quality_views import applicability_figure, audit_figure, findings_overview

    rows = [
        {
            "quality_audit": {
                "audit_status": "complete",
                "audited_files": 1,
                "counts": {"rows": 5},
                "issues": {"reference_arguments_fail_schema": 1},
            }
        },
        {
            "quality_audit": {
                "audit_status": "complete",
                "audited_files": 1,
                "counts": {"rows": 5},
                "issues": {"schema_reference_unsupported": 2},
            }
        },
        {},
    ]
    before = deepcopy(rows)
    chart = applicability_figure(rows)
    assert [sum(t.x[i] for t in chart.data) for i in range(5)] == [3] * 5
    findings = findings_overview(rows)
    counts = {trace.y[0]: trace.x[0] for trace in findings.data}
    assert counts["Data findings"] == counts["Unsupported checks"] == 1
    assert audit_figure(rows).data[0].x[0] == 2  # Completed audits can include findings.
    assert rows == before
