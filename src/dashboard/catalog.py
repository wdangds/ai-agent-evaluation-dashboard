"""Searchable metadata catalog with revision-specific benchmark coverage."""

from dash import dash_table, html

from src.dashboard.names import ExperimentNames, names_for
from src.dashboard.provenance import run_details
from src.dashboard.views import date_text, empty_state, section_header, table

STATUS = {
    "evaluated": "Evaluated",
    "partially_evaluated": "Partially evaluated",
    "not_evaluated": "Not evaluated",
    "unknown": "Evidence unavailable",
}


def catalog_overview(snapshot, kind="model", status="all"):
    if snapshot.get("state") != "ready":
        return empty_state(
            "Discovery catalog",
            snapshot.get("message")
            or "No complete weekly discovery snapshot has been published yet.",
        )
    candidates = [r for r in snapshot["records"] if r["kind"] == kind]
    selected = [r for r in candidates if status == "all" or r["evaluation_status"] == status]
    names = names_for(snapshot)
    experiments = ExperimentNames(snapshot.get("coverage", []))
    data = []
    for row in selected:
        parameters = row.get("parameter_count_reported")
        license_value = row.get("license_reported")
        data.append(
            {
                "repository": row["repository"],
                "name": names.artifact(kind, row["repository"], row["revision"]),
                "evaluation": STATUS[row["evaluation_status"]],
                "completed": row["completed_counterparts"]
                if row["completed_counterparts"] is not None
                else "Unknown",
                "previous": "Yes" if row["evaluated_other_revision"] else "—",
                "size": round(parameters / 1e9, 3) if parameters else None,
                "family": row.get("family_group", "Unreviewed"),
                "profile": row["profile_status"].replace("_", " ").capitalize(),
                "review": row.get("review_status", "needs_review").replace("_", " "),
                "license": ", ".join(license_value)
                if isinstance(license_value, list)
                else license_value or "Unknown",
                "origins": ", ".join(row.get("origins", [])),
                "first_seen": date_text(row.get("first_seen_at")),
                "last_seen": date_text(row.get("last_seen_at")),
                "new": "Yes" if row.get("new_this_refresh") else "No",
            }
        )
    columns = [
        ("Name", "name"),
        ("Repository", "repository"),
        ("Scored evaluation", "evaluation"),
        ("Completed datasets" if kind == "model" else "Completed models", "completed"),
        ("Another revision evaluated", "previous"),
    ]
    columns += (
        [("Parameters (B)", "size"), ("Family", "family")]
        if kind == "model"
        else [("Profiling", "profile")]
    )
    columns += [
        ("New this refresh", "new"),
        ("First seen", "first_seen"),
        ("Last seen", "last_seen"),
        ("Review", "review"),
        ("License declaration", "license"),
        ("Discovered via", "origins"),
    ]
    completed = sum(r["evaluation_status"] == "evaluated" for r in candidates)
    coverage_rows = [
        [
            names.artifact("model", r["model_id"], r["model_revision"]),
            names.artifact("dataset", r["dataset_id"], r["dataset_revision"])
            + experiments.suffix(r),
            "Complete" if r["complete"] else "Partial",
            r["captured_cases"],
            f"{r['accuracy']:.1%}" if r["accuracy"] is not None else "Pending",
            r.get("scorer_id") or "Unknown",
        ]
        for r in snapshot.get("coverage", [])
    ]
    return html.Div(
        [
            section_header(
                "Weekly discovery",
                "Model discovery & evaluation coverage"
                if kind == "model"
                else "Dataset discovery & evaluation coverage",
                f"Last complete refresh: {date_text(snapshot['observed_at'])}",
            ),
            html.Article(
                [
                    html.H3(f"{len(candidates)} {kind} versions · {completed} evaluated"),
                    html.P(
                        "Evaluated means at least one complete scored model–dataset run has been imported for this exact revision. Partial results, GPU smoke checks and dataset profiling have separate meanings."
                    ),
                    html.P(
                        "Weekly refreshes discover public metadata. Model weights download on UVA when you manually submit an approved job; frozen evaluation revisions stay fixed.",
                        className="muted",
                    ),
                    html.P(
                        f"Showing {len(selected)} matching versions. Filter any column below; sort and paginate to explore. Unknown parameter counts and unreviewed candidates remain explicit.",
                        className="muted",
                    ),
                    dash_table.DataTable(
                        id="discovery-table",
                        data=data,
                        columns=[{"name": name, "id": key} for name, key in columns],
                        page_size=15,
                        page_action="native",
                        filter_action="native",
                        sort_action="native",
                        sort_mode="multi",
                        style_table={"overflowX": "auto"},
                        style_cell={
                            "textAlign": "left",
                            "fontFamily": "inherit",
                            "fontSize": "13px",
                            "padding": "12px",
                            "maxWidth": "340px",
                            "overflow": "hidden",
                            "textOverflow": "ellipsis",
                        },
                        style_header={"fontWeight": "600", "backgroundColor": "#f3f6fa"},
                        tooltip_data=[
                            {
                                k: {"value": str(v), "type": "text"}
                                for k, v in row.items()
                                if v is not None
                            }
                            for row in data
                        ],
                        tooltip_duration=None,
                        export_format="csv",
                    ),
                    html.Details(
                        [
                            html.Summary(
                                "Model information & exact revisions"
                                if kind == "model"
                                else "Dataset information & exact revisions"
                            ),
                            dash_table.DataTable(
                                data=[
                                    {
                                        "name": names.artifact(
                                            kind, r["repository"], r["revision"]
                                        ),
                                        "repository": r["repository"],
                                        "revision": r["revision"],
                                        "source": r.get("source_url") or "Unknown",
                                    }
                                    for r in selected
                                ],
                                columns=[
                                    {"name": label, "id": key}
                                    for label, key in [
                                        ("Name", "name"),
                                        ("Repository", "repository"),
                                        ("Exact revision", "revision"),
                                        ("Source", "source"),
                                    ]
                                ],
                                page_size=10,
                                filter_action="native",
                                sort_action="native",
                                style_table={"overflowX": "auto"},
                                style_cell={
                                    "textAlign": "left",
                                    "padding": "10px",
                                    "fontFamily": "inherit",
                                },
                            ),
                        ]
                    ),
                    html.P(snapshot["scope"], className="footnote"),
                ],
                className="panel",
            ),
            html.Article(
                [
                    html.H3("Imported scored runs"),
                    table(
                        [
                            "Model",
                            "Dataset",
                            "Coverage",
                            "Captured cases",
                            "Accuracy",
                            "Scorer",
                        ],
                        coverage_rows,
                    )
                    if coverage_rows
                    else html.P(
                        "No scored evaluation results have been imported yet."
                        if snapshot.get("evaluation_evidence_state") == "ready"
                        else "Scored evaluation evidence is unavailable; evaluation labels remain unknown."
                    ),
                    run_details(snapshot.get("coverage", [])),
                    html.P(
                        "Scores describe the frozen subset and recorded protocol. They do not imply full-dataset coverage or an official leaderboard result.",
                        className="footnote",
                    ),
                ],
                className="panel",
            ),
            html.Article(
                [
                    html.H3("Refresh history"),
                    table(
                        ["Run", "Status"],
                        [
                            [r["run_id"], r["status"].capitalize()]
                            for r in snapshot.get("history", [])
                        ],
                    ),
                    html.P(
                        "A partial refresh is retained for audit and leaves the last complete catalog visible. Missing repositories in a bounded query are not treated as deletions.",
                        className="footnote",
                    ),
                ],
                className="panel",
            ),
        ]
    )
