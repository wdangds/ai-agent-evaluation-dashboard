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
    for callback in app.callback_map.values():
        for component in callback["inputs"] + callback["state"]:
            assert component["id"] in ids
        outputs = (
            callback["output"] if isinstance(callback["output"], list) else [callback["output"]]
        )
        assert all(o.component_id in ids for o in outputs)
    for path in ("/", "/_dash-layout", "/_dash-dependencies", "/assets/dashboard.css", "/healthz"):
        assert app.server.test_client().get(path).status_code == 200


def test_saved_real_scores_are_unchanged_and_snapshot_is_not_mutated():
    with gzip.open("data/sample/dashboard_snapshot.json.gz", "rt") as f:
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
