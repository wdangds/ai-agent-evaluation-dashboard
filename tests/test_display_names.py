"""Readable names stay distinct without exposing SHA values in catalog rows or figures."""

from copy import deepcopy

from src.catalog.discovery import entry
from src.dashboard.analytics import build_analysis
from src.dashboard.catalog import catalog_overview
from src.dashboard.datasets import catalog_data, dataset_profile
from src.dashboard.names import names_for
from src.dashboard.performance import charts
from tests.test_dashboard import encoded
from tests.test_dataset_groups import row, snapshot_with
from tests.test_performance import REV, scored, snapshot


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


def test_profiles_keep_revision_only_in_source_information_and_catalog_has_metadata_columns():
    data = snapshot_with(row("Team/data", "a"), row("Team/data", "b"))
    _, choices, _ = catalog_data(data)
    versions = [
        o for o in choices if o["value"] in {r["entry_id"] for r in data["dataset_records"]}
    ]
    assert len({o["label"] for o in versions}) == 2
    assert REV in encoded(dataset_profile(data, versions[0]["value"]))
    catalog = snapshot(scored(offset=10))
    view = catalog_overview(catalog)
    main_table = next(c for c in view.children if getattr(c, "id", None) == "model-profile-table")
    assert {c["id"] for c in main_table.columns} == {
        "name",
        "repository",
        "completed",
        "family",
        "parameters",
        "observed",
        "license",
    }
    assert all(REV not in r["name"] for r in main_table.data)
    assert all("/tree/" + REV in r["repository"] for r in main_table.data)
    for removed in (
        "More Information",
        "Exact Revisions",
        "Imported scored runs",
        "Refresh history",
    ):
        assert removed not in encoded(view)


def test_imported_bfcl_models_are_visible_before_unevaluated_catalog_entries():
    import gzip
    import json
    from pathlib import Path

    from tests.test_dashboard_redesign import walk

    data = json.loads(gzip.decompress(Path("data/sample/dashboard_snapshot.json.gz").read_bytes()))
    catalog = data["sections"]["catalog"]["value"]
    table = next(
        n
        for n in walk(catalog_overview(catalog))
        if getattr(n, "id", None) == "model-profile-table"
    )
    completed = [r for r in table.data if r["completed"]]
    assert completed and table.data[: len(completed)] == completed
    smollm = next(
        r for r in table.data if r["repository"].startswith("[HuggingFaceTB/SmolLM2-1.7B-Instruct]")
    )
    assert smollm["completed"] >= 1
    assert table.sort_by[0] == {"column_id": "completed", "direction": "desc"}
    assert not {"score", "review"} & {c["id"] for c in table.columns}
    assert not any("score" in r or "review" in r for r in table.data)


def test_model_dataset_counts_do_not_duplicate_samples_or_transfer_to_other_revisions():
    from src.catalog.discovery import entry
    from tests.test_dashboard_redesign import walk

    data = snapshot(scored(offset=10), scored(offset=20, freeze="another-sample"))
    data["records"].append(entry("model", "org/model-a", "b" * 40, origin="test"))
    table = next(
        n for n in walk(catalog_overview(data)) if getattr(n, "id", None) == "model-profile-table"
    )
    assert [r["completed"] for r in table.data] == [1, 0]
    data["evaluation_evidence_state"] = "unavailable"
    table = next(
        n for n in walk(catalog_overview(data)) if getattr(n, "id", None) == "model-profile-table"
    )
    assert all(r["completed"] is None for r in table.data)
