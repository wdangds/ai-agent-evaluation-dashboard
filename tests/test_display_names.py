"""Readable labels retain exact identities and separate versions/experiments."""

from copy import deepcopy

from src.catalog.discovery import entry
from src.dashboard.catalog import catalog_overview
from src.dashboard.datasets import catalog_data, dataset_profile
from src.dashboard.names import names_for
from src.dashboard.performance import (
    artifact_id,
    matrix_figure,
    measurement_rows,
    options_for,
    point_details,
    ranking_table,
    scatter_figure,
)
from tests.test_dashboard import encoded
from tests.test_dataset_groups import row, snapshot_with
from tests.test_performance import REV, scored, snapshot


def test_chart_labels_hide_hashes_without_combining_versions_or_experiments():
    first = scored(offset=10)
    second = {**scored(offset=20), "model_revision": "b" * 40}
    third = scored(offset=5, freeze="e" * 64)
    data = snapshot(first, second, third)
    original = deepcopy(data)
    models = [o["value"] for o in options_for(data, "model")]
    datasets = [o["value"] for o in options_for(data, "dataset")]
    assert [o["label"] for o in options_for(data, "model")] == [
        "model-a · snapshot 1",
        "model-a · snapshot 2",
    ]
    figure = matrix_figure(data, models, datasets)
    assert len(set(figure.data[0].x)) == 2
    assert set(figure.data[0].x) == {"dataset-a · evaluation 1", "dataset-a · evaluation 2"}
    assert len(set(figure.data[0].y)) == 2
    assert sorted(v for row in figure.data[0].z for v in row if v is not None) == [20, 40, 70]
    scatter = scatter_figure(data, "model", artifact_id("model", "org/model-a", REV))
    labels = (
        str([(t.x, t.text) for t in scatter.data]) + str(figure.data[0].x) + str(figure.data[0].y)
    )
    ranking = encoded(ranking_table(data, models, datasets, "overall", "all"))
    for value in (REV[:12], ("b" * 40)[:12], ("f" * 64)[:12], ("p" * 64)[:12]):
        assert value not in labels + ranking
    click = {"points": [{"customdata": list(scatter.data[0].customdata[0])}]}
    detail = encoded(point_details(click, scatter.to_dict(), data))
    assert REV in detail and "p" * 64 in detail
    assert len(figure.layout.meta["visible_measurements"]) == len(measurement_rows(data)) == 3
    assert data == original


def test_shared_titles_and_repo_leaf_names_remain_distinct():
    records = [entry("model", repo, REV, origin="test") for repo in ("a/model", "b/model")]
    names = names_for({"records": records})
    assert {names.artifact("model", r["repository"], REV) for r in records} == {
        "model · a/model",
        "model · b/model",
    }
    for r in records:
        r["title_reported"] = "Friendly name"
    assert len({o["label"] for o in options_for({"records": records}, "model")}) == 2


def test_dataset_selector_and_catalog_keep_revisions_only_in_information():
    data = snapshot_with(row("Team/data", "a"), row("Team/data", "b"))
    original = deepcopy(data)
    _, choices, _ = catalog_data(data)
    versions = [
        o for o in choices if o["value"] in {r["entry_id"] for r in data["dataset_records"]}
    ]
    assert len({o["label"] for o in versions}) == 2
    assert all("snapshot" in o["label"] and REV[:12] not in o["label"] for o in versions)
    assert REV in encoded(dataset_profile(data, versions[0]["value"]))
    catalog = snapshot(scored(offset=10))
    catalog.update(observed_at="today", scope="test", history=[])
    for r in catalog["records"]:
        r.update(
            evaluation_status="evaluated",
            completed_counterparts=1,
            evaluated_other_revision=False,
            profile_status="profiled",
        )
    view = catalog_overview(catalog)
    text = encoded(view)
    assert (
        "Model information & exact revisions" in text and "Exact run identities & revisions" in text
    )
    # Main catalog has readable names; the nested information table holds full revisions.
    main_table = view.children[1].children[4]
    assert "revision" not in {c["id"] for c in main_table.columns}
    assert all("revision" not in r for r in main_table.data)
    assert REV in text
    assert data == original
