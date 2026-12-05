"""One dataset catalog, with readable profiles and exact-version measured evidence."""

from copy import deepcopy

from dash import dash_table, html

from src.catalog.discovery import curated_entries
from src.dashboard.catalog import STATUS
from src.dashboard.data import NAMES, PURPOSES
from src.dashboard.dataset_evidence import explorer_units
from src.dashboard.dataset_group_analysis import analyze_collection
from src.dashboard.dataset_group_views import collection_checks, collection_profile
from src.dashboard.dataset_groups import find_collection, publisher_collections
from src.dashboard.dataset_previews import PREVIEW_LABELS
from src.dashboard.names import ExperimentNames, names_for
from src.dashboard.provenance import run_details
from src.dashboard.views import count_text, date_text, empty_state, number, source_link, table
from src.evaluation.execution_bundle import digest

LANGUAGES = {
    "en": "English",
    "zh": "Chinese",
    "es": "Spanish",
    "fr": "French",
    "de": "German",
    "ja": "Japanese",
    "ko": "Korean",
    "ar": "Arabic",
    "hi": "Hindi",
    "pt": "Portuguese",
    "ru": "Russian",
    "it": "Italian",
    "tr": "Turkish",
    "vi": "Vietnamese",
    "nl": "Dutch",
    "pl": "Polish",
    "th": "Thai",
    "id": "Indonesian",
    "ta": "Tamil",
    "te": "Telugu",
    "skr": "Saraiki",
    "multilingual": "Multiple languages",
}
TASKS = {
    "text-generation": "Text generation",
    "question-answering": "Question answering",
    "conversational": "Conversation",
    "text-classification": "Text classification",
    "translation": "Translation",
    "feature-extraction": "Feature extraction",
    "other": "Other (publisher category)",
}

SIZES = {
    "n<1K": "Fewer than 1,000 examples",
    "1K<n<10K": "1,000–10,000 examples",
    "10K<n<100K": "10,000–100,000 examples",
    "100K<n<1M": "100,000–1 million examples",
    "1M<n<10M": "1–10 million examples",
    "10M<n<100M": "10–100 million examples",
    "100M<n<1B": "100 million–1 billion examples",
    "1B<n<10B": "1–10 billion examples",
    "10B<n<100B": "10–100 billion examples",
    "100B<n<1T": "100 billion–1 trillion examples",
    "n>1T": "More than 1 trillion examples",
}


def title(row):
    return (
        row.get("title_reported")
        or NAMES.get(row.get("canonical_id"))
        or row["repository"].split("/")[-1]
    )


def identity(repository, revision):
    return digest({"kind": "dataset", "repository": repository, "revision": revision})


def merge_snapshot(snapshot, catalog):
    """Presentation-only join; metadata or scores never transfer between versions/mirrors."""
    result = deepcopy(snapshot)
    pins = {r["profile_source_key"]: r for r in curated_entries() if r["kind"] == "dataset"}
    rows = {
        r["entry_id"]: deepcopy(r) for r in catalog.get("records", []) if r["kind"] == "dataset"
    }
    for unit in result.get("units", []):
        source = unit["spec"].get("source_key")
        pin = pins.get(source, {})
        repository = pin.get("repository", source)
        revision = unit["spec"].get("revision")
        key = identity(repository, revision)
        unit["catalog_entry_id"] = key
        if key not in rows:
            rows[key] = {
                **(pin if pin.get("revision") == revision else {}),
                "entry_id": key,
                "kind": "dataset",
                "repository": repository,
                "revision": revision,
                "canonical_id": unit["canonical_id"],
                "evaluation_status": "unknown",
                "completed_counterparts": None,
            }
    previews = catalog.get("dataset_previews", {})
    preview_rows = {r["entry_id"]: r for r in previews.get("records", [])}
    for row in rows.values():
        preview = preview_rows.get(row["entry_id"])
        if preview and (preview["repository"], preview["revision"]) == (
            row["repository"],
            row["revision"],
        ):
            row.update(
                content_preview=preview,
                preview_run_id=preview.get("evidence_run_id", previews.get("run_id")),
                preview_observed_at=previews.get("observed_at"),
            )
        units = [u for u in result.get("units", []) if u["catalog_entry_id"] == row["entry_id"]]
        row["selected_file_count"] = len(units)
        row["structure_status"] = (
            "Structure validated"
            if units and all(u.get("status") == "validated" for u in units)
            else "Profiled · findings to review"
            if units
            else "Previously profiled"
            if row.get("profile_status") == "profiled"
            else PREVIEW_LABELS.get((preview or {}).get("status"), "Metadata only · unverified")
        )
    priority = {
        "Structure validated": 0,
        "Profiled · findings to review": 1,
        "Previously profiled": 2,
        "Full manifest profiled · unverified": 2,
        "Full manifest profiled · parse findings": 2,
        "Sample profiled · unverified": 3,
        "Schema preview · rows deferred": 4,
        "Preview deferred": 5,
        "Preview failed · retry needed": 6,
        "Existing full-file profile": 2,
        "Metadata only · unverified": 7,
    }
    result["dataset_records"] = sorted(
        rows.values(),
        key=lambda r: (
            priority[r["structure_status"]],
            title(r).casefold(),
            r["repository"],
            r["revision"],
        ),
    )
    result["dataset_coverage"] = catalog.get("coverage", [])
    result["catalog_state"] = catalog.get("state", "unavailable")
    result["catalog_observed_at"] = catalog.get("observed_at")
    return result


def catalog_layout():
    return html.Article(
        [
            html.H3("Dataset catalog & coverage"),
            html.P(
                "Datasets sharing a publisher are grouped into one collection. Collections with reviewed members appear first. Click a row for member comparisons and aggregate analysis; exact versions remain available in the selector.",
                className="muted",
            ),
            html.P(id="dataset-catalog-count", className="muted"),
            dash_table.DataTable(
                id="dataset-catalog-table",
                data=[],
                columns=[
                    {"name": name, "id": key}
                    for name, key in [
                        ("Dataset / collection", "name"),
                        ("Publisher / repository", "repository"),
                        ("Repositories", "repositories"),
                        ("Revision / versions", "revision"),
                        ("Our data checks", "structure"),
                        ("Scored evaluation", "evaluation"),
                        ("Completed models", "completed"),
                        ("License declaration", "license"),
                    ]
                ],
                page_size=10,
                page_action="native",
                filter_action="native",
                sort_action="native",
                sort_mode="multi",
                cell_selectable=True,
                export_format="csv",
                style_table={"overflowX": "auto"},
                style_cell={
                    "textAlign": "left",
                    "fontFamily": "inherit",
                    "padding": "12px",
                    "fontSize": "13px",
                    "maxWidth": "300px",
                    "overflow": "hidden",
                    "textOverflow": "ellipsis",
                    "cursor": "pointer",
                },
                style_header={"fontWeight": "600", "backgroundColor": "#f3f6fa"},
                tooltip_duration=None,
            ),
            html.P(
                "A shared publisher is a browsing group, not evidence of equivalent tasks or independent samples. Scored coverage remains attached to exact member revisions.",
                className="footnote",
            ),
        ],
        className="panel",
    )


def catalog_data(snapshot):
    rows = snapshot.get("dataset_records", [])
    names = names_for(snapshot)
    data = []
    options = [{"label": "All publisher collections", "value": "all"}]
    groups = publisher_collections(snapshot)
    for group in groups:
        members = group["members"]
        analysis = analyze_collection(snapshot, group)
        data.append(
            {
                "id": group["group_id"],
                "name": group["owner"] + " · collection",
                "repository": group["provider"] + ": " + group["owner"],
                "repositories": analysis["repositories"],
                "revision": count_text(len(members), "version"),
                "structure": collection_checks(analysis),
                "evaluation": f"{analysis['evaluated_repositories']} / {analysis['repositories']} datasets evaluated"
                if analysis["evaluated_repositories"] is not None
                else "Evidence unavailable",
                "completed": analysis["complete_model_versions"]
                if analysis["complete_model_versions"] is not None
                else "Unknown",
                "license": "See member declarations",
            }
        )
        options.append(
            {
                "label": f"{group['owner']} · collection · {count_text(analysis['repositories'], 'dataset')} / {count_text(len(members), 'version')}",
                "value": group["group_id"],
            }
        )
        options.extend(
            {
                "label": f"↳ {names.artifact('dataset', r['repository'], r['revision'])} · {r['structure_status']}",
                "value": r["entry_id"],
            }
            for r in members
        )
    note = f"{len(groups)} publisher collections · {len(rows)} dataset versions."
    sampled = sum((r.get("content_preview") or {}).get("status") == "sample_profiled" for r in rows)
    schema_only = sum(
        (r.get("content_preview") or {}).get("status") == "schema_preview" for r in rows
    )
    fully = sum((r.get("content_preview") or {}).get("complete_scan") is True for r in rows)
    note += (
        f" Content profiling: {fully} full manifests, {sampled} sampled, {schema_only} schema-only."
    )
    if snapshot.get("catalog_state") != "ready":
        note += " Discovery metadata is unavailable; available file profiles remain visible."
    else:
        note += (
            f" Last complete discovery refresh: {date_text(snapshot.get('catalog_observed_at'))}."
        )
    return data, options, note


def text_values(value, mapping=None):
    values = value if isinstance(value, list) else [value]
    return (
        ", ".join(
            (mapping or {}).get(v, v.replace("_", " ")) for v in values if isinstance(v, str) and v
        )
        or "Not reported"
    )


def dataset_profile(snapshot, selected):
    group = find_collection(snapshot, selected)
    if group is not None:
        return collection_profile(snapshot, group)
    row = next((r for r in snapshot.get("dataset_records", []) if r["entry_id"] == selected), None)
    if row is None:
        return empty_state(
            "Dataset profiles",
            "Choose a dataset version above or click a catalog row to see its overview, publisher metadata, data checks and evaluation coverage.",
        )
    units = [u for u in snapshot.get("units", []) if u.get("catalog_entry_id") == selected]
    coverage = [
        r
        for r in snapshot.get("dataset_coverage", [])
        if r["dataset_id"] == row["repository"] and r["dataset_revision"] == row["revision"]
    ]
    names = names_for(snapshot)
    experiments = ExperimentNames(snapshot.get("dataset_coverage", []))
    about = row.get("description_reported")
    if not about and units:
        categories = sorted(
            {u["spec"].get("category", u["unit_key"]).replace("_", " ") for u in units}
        )
        about = "Our selected files cover: " + ", ".join(categories) + "."
    about = (
        about
        or "The publisher has not supplied a readable description in the metadata collected for this revision. Inspect the linked source before deciding whether it fits your task."
    )
    use = (
        "Recorded purpose: "
        + PURPOSES.get(row.get("purpose"), "Unreviewed")
        + ". Purpose and structure checks do not establish evaluation approval or answer correctness."
    )
    declared_splits = row.get("splits_reported") or []
    profiles = explorer_units(snapshot, selected)
    checks = table(
        ["Profile", "Measurement scope", "Check status", "Rows observed", "Invalid rows"],
        [
            [
                u["spec"].get("category", u["unit_key"]).replace("_", " "),
                u.get("coverage", "Unknown").replace("_", " "),
                u.get("status", "unknown").replace("_", " "),
                number(u["metrics"].get("rows_seen")),
                number(u["metrics"].get("invalid_rows")),
            ]
            for u in profiles
        ],
    )
    return html.Article(
        [
            html.P("Dataset profile", className="eyebrow"),
            html.H2(names.artifact("dataset", row["repository"], row["revision"])),
            html.P(row["repository"], className="muted"),
            html.P(
                [
                    html.Strong("Our data checks: "),
                    row["structure_status"],
                    " · ",
                    html.Strong("Scored evaluation: "),
                    STATUS.get(row.get("evaluation_status"), "Evidence unavailable"),
                ]
            ),
            html.H3("What it contains"),
            html.P(
                "Publisher’s description · shortened"
                if row.get("description_reported")
                else "Description from our selected files"
                if units
                else "Description unavailable",
                className="eyebrow",
            ),
            html.P(about, className="dataset-description"),
            html.P(use),
            html.Div(
                [
                    html.Div(
                        [
                            html.H3("Publisher information"),
                            table(
                                ["Field", "Meaning"],
                                [
                                    [
                                        "Languages",
                                        text_values(row.get("languages_reported"), LANGUAGES),
                                    ],
                                    [
                                        "Task categories",
                                        text_values(row.get("tasks_reported"), TASKS),
                                    ],
                                    [
                                        "Approximate size",
                                        text_values(row.get("size_categories_reported"), SIZES),
                                    ],
                                    [
                                        "License declaration",
                                        text_values(
                                            row.get("license_reported")
                                            or (row.get("license_evidence") or {}).get("license")
                                        ),
                                    ],
                                    [
                                        "Access",
                                        {
                                            "public": "Public",
                                            "gated": "Publisher access approval required",
                                        }.get(row.get("access"), "Not confirmed"),
                                    ],
                                    [
                                        "Last source update",
                                        date_text(row.get("source_modified_at")),
                                    ],
                                ],
                            ),
                            html.P(
                                "Publisher declarations describe the source; they are not measurements or a quality endorsement. Missing fields remain explicit.",
                                className="footnote",
                            ),
                        ]
                    ),
                    html.Div(
                        [
                            html.H3("Data organization"),
                            table(
                                ["Configuration", "Split", "Publisher-reported rows"],
                                [
                                    [s["configuration"], s["split"], number(s.get("rows"))]
                                    for s in declared_splits
                                ],
                            )
                            if declared_splits
                            else html.P(
                                "Split names and row counts were not reported in the collected metadata."
                            ),
                            html.P("Reported columns: " + text_values(row.get("fields_reported"))),
                            html.P(
                                "Split counts are publisher-reported and may describe overlapping configurations; they are not added into a dataset total. Large metadata lists are shortened.",
                                className="footnote",
                            ),
                        ]
                    ),
                ],
                className="dataset-profile-grid",
            ),
            html.H3("What we have checked"),
            checks,
            html.P(
                "Counts describe each profile’s recorded scope. Unavailable measurements remain unknown. Inspect the shared profile details below for distributions, references and source files.",
                className="footnote",
            ),
            html.H3("Evaluation coverage"),
            html.P(
                f"{row['completed_counterparts']} model {'version has' if row['completed_counterparts'] == 1 else 'versions have'} a complete scored run for this dataset revision."
                if row.get("completed_counterparts") is not None
                else "Scored evaluation evidence is unavailable; the completed model count is unknown."
            ),
            table(
                ["Model", "Run coverage", "Accuracy on frozen sample"],
                [
                    [
                        names.artifact("model", r["model_id"], r["model_revision"])
                        + experiments.suffix(r),
                        "Complete" if r["complete"] else "Partial",
                        f"{r['accuracy']:.1%}" if r.get("accuracy") is not None else "Pending",
                    ]
                    for r in coverage
                ],
            )
            if coverage
            else html.P(
                "No imported scored runs are available for this exact version. Results will appear after UVA jobs finish and their reports are imported."
            ),
            html.P(
                "Evaluation covers the recorded frozen sample and protocol. See Performance for comparable task results.",
                className="footnote",
            ),
            run_details(coverage),
            html.H3("Source & version"),
            source_link(row.get("source_url"), "Open this dataset revision"),
            html.P(["Revision: ", html.Code(row["revision"])], className="dataset-revision"),
            html.P(
                row.get("scope") or "Purpose, terms and reference quality still require review.",
                className="muted",
            ),
            html.P(
                "Other revisions and mirrors have separate evidence. Weekly discovery updates metadata; it does not advance frozen evaluation inputs.",
                className="footnote",
            ),
        ],
        className="panel",
        id="dataset-profile-card",
    )
