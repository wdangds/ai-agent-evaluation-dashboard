"""Readable names stay distinct without exposing SHA values in catalog rows or figures."""

from copy import deepcopy

from src.catalog.discovery import entry
from src.dashboard.analytics import build_analysis
from src.dashboard.catalog import catalog_charts, model_options, model_profile
from src.dashboard.datasets import catalog_data, dataset_profile
from src.dashboard.names import names_for
from src.dashboard.performance import charts
from tests.test_dashboard import encoded
from tests.test_dataset_groups import row, snapshot_with
from tests.test_performance import REV, scored, snapshot


def summary_cells(view):
    from tests.test_dashboard_redesign import walk

    table = next(
        node for node in walk(view) if getattr(node, "id", None) == "model-profile-summary"
    )
    return dict(
        zip(
            [node.children for node in walk(table) if node.to_plotly_json()["type"] == "Th"],
            [node.children for node in walk(table) if node.to_plotly_json()["type"] == "Td"],
            strict=True,
        )
    )


def test_chart_labels_hide_hashes_and_model_revisions_stay_separate():
    first = scored(offset=10)
    second = {**scored(offset=20), "model_revision": "b" * 40}
    data = snapshot(first, second)
    original = deepcopy(data)
    analysis = build_analysis(data)
    matrix, _ = charts(analysis["models"], analysis["capabilities"])
    assert len(set(matrix.data[0].y)) == 2
    assert REV not in str(matrix.to_dict()) and "b" * 40 not in str(matrix.to_dict())
    assert data == original


def test_shared_titles_remain_distinct():
    records = [entry("model", repo, REV, origin="test") for repo in ("a/model", "b/model")]
    for r in records:
        r["title_reported"] = "Friendly model"
    names = names_for({"records": records})
    assert len({names.artifact("model", r["repository"], REV) for r in records}) == 2


def test_model_pies_reconcile_counts_and_use_exact_policy_size_boundaries():
    from tests.test_dashboard_redesign import walk

    sizes = [
        None,
        500_000_000,
        2_000_000_000,
        4_000_000_000,
        8_000_000_000,
        8_000_000_001,
        499_999_999,
    ]
    records = [
        entry("model", f"test/model-{index}", REV, origin="test", parameter_count_reported=size)
        for index, size in enumerate(sizes)
    ]
    snapshot = {"state": "ready", "records": records}
    graphs = [
        node.figure
        for node in walk(catalog_charts(snapshot))
        if node.to_plotly_json()["type"] == "Graph"
    ]
    assert len(graphs) == 3 and all(chart.data[0].type == "pie" for chart in graphs)
    assert dict(zip(graphs[1].data[0].labels, graphs[1].data[0].values, strict=True)) == {
        "<2B": 2,
        "2–<4B": 1,
        "4–8B": 2,
        ">8B": 1,
        "N/A": 1,
    }
    assert all(sum(chart.data[0].values) == len(records) for chart in graphs)


def test_profiles_keep_revision_only_in_source_information_and_catalog_has_metadata_columns():
    data = snapshot_with(row("Team/data", "a"), row("Team/data", "b"))
    _, choices, _ = catalog_data(data)
    versions = [
        o for o in choices if o["value"] in {r["entry_id"] for r in data["dataset_records"]}
    ]
    assert len({o["label"] for o in versions}) == 2
    assert REV in encoded(dataset_profile(data, versions[0]["value"]))
    catalog = snapshot(scored(offset=10))
    selected = next(row["entry_id"] for row in catalog["records"] if row["kind"] == "model")
    view = model_profile(catalog, selected)
    cells = summary_cells(view)
    assert set(cells) == {
        "Model Name",
        "Repository",
        "Completed Datasets",
        "Model Family",
        "Parameters",
        "Last Observed",
        "License",
    }
    assert REV not in cells["Model Name"]
    assert "/tree/" + REV in cells["Repository"].href
    for removed in (
        "More Information",
        "Exact Revisions",
        "Imported scored runs",
        "Refresh history",
        "Catalog checkpoints",
        "Evaluated checkpoints",
        "Unevaluated checkpoints",
        "Evaluated checkpoints appear first",
        "model-profile-table",
    ):
        assert removed not in encoded(view)


def test_imported_bfcl_checkpoint_can_be_selected_and_shows_one_summary_row():
    import gzip
    import json
    from pathlib import Path

    catalog = json.loads(
        gzip.decompress(Path("data/sample/dashboard_snapshot.json.gz").read_bytes())
    )["sections"]["catalog"]["value"]
    options = model_options(catalog)
    smollm = next(
        row
        for row in catalog["records"]
        if row["kind"] == "model"
        and row["repository"] == "HuggingFaceTB/SmolLM2-1.7B-Instruct"
        and row.get("completed_counterparts")
    )
    assert smollm["entry_id"] in {option["value"] for option in options}
    cells = summary_cells(model_profile(catalog, smollm["entry_id"]))
    assert cells["Completed Datasets"] >= 1
    assert cells["Repository"].children == smollm["repository"]
    assert not {"Evaluation Score", "Metadata review"} & cells.keys()


def test_model_dataset_counts_do_not_duplicate_samples_or_transfer_to_other_revisions():
    from src.catalog.discovery import entry

    data = snapshot(scored(offset=10), scored(offset=20, freeze="another-sample"))
    data["records"].append(entry("model", "org/model-a", "b" * 40, origin="test"))
    rows = [row for row in data["records"] if row["kind"] == "model"]
    assert [
        summary_cells(model_profile(data, row["entry_id"]))["Completed Datasets"] for row in rows
    ] == [1, 0]
    data["evaluation_evidence_state"] = "unavailable"
    assert all(
        summary_cells(model_profile(data, row["entry_id"]))["Completed Datasets"] == "N/A"
        for row in rows
    )
