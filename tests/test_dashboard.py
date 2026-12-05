"""Bundle isolation, truthful presentation, and real Dash callback responses."""

import csv
import io
import json
from copy import deepcopy

import pytest
from plotly.utils import PlotlyJSONEncoder
from sqlalchemy import create_engine, event

from src.app import comparison_csv, create_app
from src.dashboard.data import filtered_units, load_snapshot, read_snapshot, summary
from src.dashboard.views import comparison_figure, profile_details, source_inventory
from src.datasets.profile_store import initialize, persist


def unit(key, dataset, rows, *, training=False, tokens=None):
    return {
        "profile_id": f"profile-{key}",
        "canonical_id": dataset,
        "unit_key": key,
        "purpose": "training" if training else "evaluation",
        "status": "needs_review" if training else "validated",
        "coverage": "complete_selected_file",
        "spec": {
            "category": key,
            "source_key": dataset,
            "revision": "pinned",
            "reference_kind": "training_assistant_response"
            if training
            else "upstream_gold_alternatives",
        },
        "metrics": {
            "rows_seen": rows,
            "valid_rows": rows,
            "invalid_rows": 0,
            "duplicate_initial_input_rows": 2 if training else 0,
            "reference_present_rows": rows,
            "reference_coverage": 1,
            "issues": {},
            "distributions": {"initial_input_tokens": {"n": rows, "p95": tokens}},
        },
        "input_sha256": key,
        "gold_sha256": None,
    }


def report(run_id, units, status="completed_with_findings"):
    return {
        "run_id": run_id,
        "status": status,
        "units": units,
        "artifact_directory": "/private/path",
        "sources": [
            {
                "source_key": "xlam",
                "canonical_id": "xlam",
                "status": "metadata_only",
                "reason": "Gated content not downloaded",
                "revision": "pin",
                "metadata_url": "https://example.org/source",
                "metadata_artifact": {"path": "/private/cache"},
            }
        ],
    }


@pytest.fixture
def database():
    engine = create_engine("sqlite://")
    initialize(engine)
    persist(engine, report("20261201T000000Z", [unit("old", "older", 9000)]))
    persist(
        engine,
        report(
            "20261202T000000Z",
            [unit("a", "bfcl", 10, tokens=200), unit("b", "toolace", 20, training=True)],
        ),
    )
    persist(engine, report("20261203T000000Z", [], "failed"))
    yield engine
    engine.dispose()


def encoded(component):
    return json.dumps(component, cls=PlotlyJSONEncoder)


def test_latest_complete_run_has_only_its_linked_profiles_and_no_writes(database):
    statements = []
    event.listen(
        database,
        "before_cursor_execute",
        lambda conn, cursor, statement, params, context, many: statements.append(statement),
    )
    snapshot = read_snapshot(database)
    assert snapshot["run_id"] == "20261202T000000Z"
    assert {u["unit_key"] for u in snapshot["units"]} == {"a", "b"}
    assert snapshot["history"][0]["status"] == "failed"
    assert summary(snapshot) == {"datasets": 2, "files": 2, "rows": 30, "review": 1}
    assert all(statement.lstrip().startswith("SELECT") for statement in statements)
    assert "/private/" not in json.dumps(snapshot)


def test_missing_links_fail_visibly_instead_of_showing_partial_bundle(database):
    from src.datasets.profile_store import links

    with database.begin() as connection:
        connection.execute(links.delete().where(links.c.run_id == "20261202T000000Z"))
    assert load_snapshot(database)["state"] == "unavailable"


def test_empty_schema_and_missing_database_have_distinct_states():
    engine = create_engine("sqlite://")
    assert load_snapshot(engine)["state"] == "unavailable"
    initialize(engine)
    assert read_snapshot(engine) == {"state": "empty"}
    engine.dispose()


def test_filters_unknown_tokens_and_reference_semantics(database):
    snapshot = read_snapshot(database)
    units = filtered_units(snapshot, purpose="training", status="needs_review")
    assert len(units) == 1 and units[0]["canonical_id"] == "toolace"
    assert filtered_units(snapshot, dataset="bfcl", purpose="training") == []
    assert filtered_units(snapshot, sort="rows")[0]["unit_key"] == "b"
    figure = comparison_figure(units, "tokens")
    assert not figure.data and "did not measure" in figure.layout.annotations[0].text
    assert "does not verify answer correctness" in encoded(profile_details(snapshot, "b"))
    assert "Metadata only" in encoded(source_inventory(snapshot))
    assert "Gated content not downloaded" in encoded(source_inventory(snapshot))
    rows = list(csv.DictReader(io.StringIO(comparison_csv(units))))
    assert rows[0]["initial_input_tokens_p95"] == ""
    assert rows[0]["purpose"] == "training"


def post_callback(app, output_id, values, states=()):
    key, config = next(
        (key, config)
        for key, config in app.callback_map.items()
        if any(part["id"] == output_id for part in config["inputs"])
    )
    outputs = config["output"]
    if not states:
        states = [None] * len(config["state"])
    outputs = [o.to_dict() for o in outputs] if isinstance(outputs, list) else outputs.to_dict()
    response = app.server.test_client().post(
        "/_dash-update-component",
        json={
            "output": key,
            "outputs": outputs,
            "inputs": [
                dict(spec, value=value)
                for spec, value in zip(config["inputs"], values, strict=True)
            ],
            "state": [
                dict(spec, value=value) for spec, value in zip(config["state"], states, strict=True)
            ],
            "changedPropIds": [f"{output_id}.{config['inputs'][0]['property']}"],
        },
    )
    assert response.status_code == 200, response.get_data(as_text=True)
    return response.get_json()["response"]


def test_dash_endpoints_refresh_filter_details_and_csv(database):
    app = create_app(engine=database)
    client = app.server.test_client()
    for path in ("/", "/_dash-layout", "/_dash-dependencies", "/assets/dashboard.css", "/healthz"):
        assert client.get(path).status_code == 200
    snapshot = post_callback(app, "poll", [0, 0])["snapshot"]["data"]
    rendered = post_callback(app, "snapshot", [snapshot])
    assert len(rendered["dataset-filter"]["options"]) == 5
    # Target the comparison callback via its unique dataset-filter input.
    comparison = post_callback(
        app, "dataset-filter", [snapshot, "toolace", "all", "all", "rows", "tokens"], ["a"]
    )
    assert comparison["profile-choice"]["value"] == "b"
    assert comparison["comparison-chart"]["style"]["height"] > 0
    assert "1 profile" in comparison["matching-count"]["children"]
    # The profile callback has a unique profile-choice input.
    detail = post_callback(app, "profile-choice", [snapshot, "b"])
    assert "Assistant-response presence" in json.dumps(detail)
    assert "Training collection" not in json.dumps(detail)
    download = post_callback(app, "download", [1], [snapshot, "toolace", "all", "all", "rows"])
    content = download["csv-download"]["data"]["content"]
    rows = list(csv.DictReader(io.StringIO(content)))
    assert len(rows) == 1 and rows[0]["canonical_dataset"] == "toolace"
    styles = post_callback(app, "view", ["pipeline"])
    assert styles["pipeline-page"]["style"]["display"] == "block"
    assert styles["datasets-page"]["style"]["display"] == "none"


def test_browser_payload_is_not_mutated_by_filtering(database):
    snapshot = read_snapshot(database)
    original = deepcopy(snapshot)
    filtered_units(snapshot, sort="duplicates")
    assert snapshot == original
