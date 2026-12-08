"""Model metadata and evaluation coverage; no execution or discovery-history panels."""

from dash import dcc, html

from src.dashboard.analytics import build_analysis, top_counts
from src.dashboard.components import data_table, distribution, stat_strip
from src.dashboard.names import names_for
from src.dashboard.performance import profile_performance
from src.dashboard.views import date_text, empty_state, source_link

STATUS = {
    "evaluated": "Evaluated",
    "partially_evaluated": "Partially evaluated",
    "not_evaluated": "Not evaluated",
    "unknown": "Evidence unavailable",
}


def parameters(value):
    if not value:
        return "N/A"
    for scale, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if value >= scale:
            return f"{value / scale:.3g}{suffix}"
    return str(value)


def model_options(snapshot, status="all"):
    """Use immutable values and readable labels; scored checkpoints appear first."""
    names = names_for(snapshot)
    rows = [
        row
        for row in snapshot.get("records", [])
        if row["kind"] == "model" and (status == "all" or row.get("evaluation_status") == status)
    ]
    return [
        {
            "label": names.artifact("model", row["repository"], row["revision"]),
            "value": row["entry_id"],
        }
        for row in sorted(
            rows,
            key=lambda row: (
                not bool(row.get("completed_counterparts")),
                names.artifact("model", row["repository"], row["revision"]).casefold(),
                row["entry_id"],
            ),
        )
    ]


def model_profile(snapshot, selected):
    row = next(
        (
            item
            for item in snapshot.get("records", [])
            if item["kind"] == "model" and item["entry_id"] == selected
        ),
        None,
    )
    if row is None:
        return empty_state("Select a model", "Choose a checkpoint to see its dataset performance.")
    name = names_for(snapshot).artifact("model", row["repository"], row["revision"])
    return html.Article(
        [
            html.H3(name),
            html.Div(
                [
                    html.Span(value, className="evidence-badge")
                    for value in (
                        row.get("family_group") or "Family not established",
                        parameters(row.get("parameter_count_reported")) + " parameters",
                        STATUS.get(row.get("evaluation_status"), "Evidence unavailable"),
                    )
                ],
                className="evidence-badges",
            ),
            profile_performance(snapshot, "model", {(row["repository"], row["revision"])}),
            html.Details(
                [
                    html.Summary("Source & exact model revision"),
                    source_link(
                        row.get("source_url")
                        or f"https://huggingface.co/{row['repository']}/tree/{row['revision']}",
                        row["repository"],
                    ),
                    html.P(["Revision: ", html.Code(row["revision"])]),
                ]
            ),
        ],
        className="panel",
    )


def catalog_overview(snapshot, kind="model", status="all"):
    if snapshot.get("state") != "ready":
        return empty_state("Model catalog unavailable", "No published model metadata is available.")
    candidates = [r for r in snapshot.get("records", []) if r["kind"] == kind]
    selected = [r for r in candidates if status == "all" or r.get("evaluation_status") == status]
    names = names_for(snapshot)
    analysis = build_analysis(snapshot)
    scored = {r["identity"]: r for r in analysis["models"]}
    data = []
    for row in selected:
        evidence = scored.get((row["repository"], row["revision"]), {})
        license_value = row.get("license_reported") or (row.get("license_evidence") or {}).get(
            "license"
        )
        data.append(
            {
                "name": names.artifact(kind, row["repository"], row["revision"]),
                "repository": f"[{row['repository']}](https://huggingface.co/{row['repository']}/tree/{row['revision']})",
                "completed": evidence.get("completed_datasets", 0)
                if snapshot.get("evaluation_evidence_state") == "ready"
                else None,
                "family": row.get("family_group") or "N/A",
                "parameters": parameters(row.get("parameter_count_reported")),
                "observed": date_text(row.get("last_seen_at"))
                if row.get("last_seen_at")
                else "N/A",
                "license": ", ".join(license_value)
                if isinstance(license_value, list)
                else license_value or "N/A",
            }
        )
    data.sort(
        key=lambda row: (
            row["completed"] is None,
            -(row["completed"] or 0),
            row["name"].casefold(),
        )
    )
    columns = [
        {"name": "Model Name", "id": "name"},
        {"name": "Repository", "id": "repository", "presentation": "markdown"},
        {"name": "Completed Datasets", "id": "completed", "type": "numeric"},
        {"name": "Model Family", "id": "family"},
        {"name": "Parameters", "id": "parameters"},
        {"name": "Last Observed", "id": "observed"},
        {"name": "License", "id": "license"},
    ]
    evaluated = sum((r["repository"], r["revision"]) in scored for r in candidates)
    evidence_known = snapshot.get("evaluation_evidence_state") == "ready"
    families = top_counts([r.get("family_group") for r in candidates])
    sizes = top_counts([parameters(r.get("parameter_count_reported")) for r in candidates])
    licenses = top_counts(
        [
            (
                ", ".join(r["license_reported"])
                if isinstance(r.get("license_reported"), list)
                else r.get("license_reported")
            )
            for r in candidates
        ]
    )
    profile_table = data_table("model-profile-table", columns, data)
    profile_table.sort_by = [
        {"column_id": "completed", "direction": "desc"},
        {"column_id": "name", "direction": "asc"},
    ]
    profile_table.tooltip_header = {
        "completed": (
            "Distinct dataset versions with complete, verified results for this exact model "
            "revision, including benchmark and reference-diagnostic runs. Repeat samples of "
            "the same dataset version count once. Results from another model revision do not transfer."
        )
    }
    return html.Div(
        [
            stat_strip(
                [
                    ("Catalog checkpoints", len(candidates)),
                    ("Evaluated checkpoints", evaluated if evidence_known else None),
                    (
                        "Unevaluated checkpoints",
                        len(candidates) - evaluated if evidence_known else None,
                    ),
                ]
            ),
            html.P(
                "Evaluated checkpoints appear first. Completed datasets counts exact-version "
                "results, including reference diagnostics. Last observed is the metadata collection date."
            ),
            profile_table,
            html.Div(
                [
                    dcc.Graph(
                        figure=distribution(families, "Model families", "Family"),
                        config={"displayModeBar": False},
                    ),
                    dcc.Graph(
                        figure=distribution(sizes, "Parameter sizes", "Parameters"),
                        config={"displayModeBar": False},
                    ),
                    dcc.Graph(
                        figure=distribution(licenses, "Model licenses", "License"),
                        config={"displayModeBar": False},
                    ),
                ],
                className="catalog-charts",
            ),
        ]
    )
