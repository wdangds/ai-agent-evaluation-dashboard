"""Model metadata and evaluation coverage; no execution or discovery-history panels."""

from dash import dcc, html

from src.dashboard.analytics import build_analysis, top_counts
from src.dashboard.components import data_table, distribution, score_column, stat_strip
from src.dashboard.names import names_for
from src.dashboard.views import date_text, empty_state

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


def catalog_overview(snapshot, kind="model", status="all"):
    if snapshot.get("state") != "ready":
        return empty_state("Model catalog unavailable", "No published model metadata is available.")
    candidates = [r for r in snapshot.get("records", []) if r["kind"] == kind]
    selected = [r for r in candidates if status == "all" or r.get("evaluation_status") == status]
    names = names_for(snapshot)
    analysis = build_analysis(snapshot)
    scored = {r["identity"]: r for r in analysis["models"]}
    data = []
    tooltips = []
    for row in selected:
        evidence = scored.get((row["repository"], row["revision"]), {})
        license_value = row.get("license_reported") or (row.get("license_evidence") or {}).get(
            "license"
        )
        data.append(
            {
                "name": names.artifact(kind, row["repository"], row["revision"]),
                "repository": f"[{row['repository']}](https://huggingface.co/{row['repository']}/tree/{row['revision']})",
                "score": evidence.get("evaluation_score"),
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
                "review": (
                    {
                        "supported_declared_lineage": "Family from declared parents",
                        "supported_publisher_anchor": "Publisher family",
                        "supported_family_only": "Source-reviewed family",
                        "partial_lineage": "Family partly resolved",
                        "unresolved": "Family unresolved",
                    }.get(
                        row.get("family_mapping_status")
                        or row.get("metadata_review", {}).get("family_mapping_status"),
                        "Awaiting metadata review",
                    )
                    + (" · size unknown" if not row.get("parameter_count_reported") else "")
                    + (" · license unknown" if not license_value else "")
                ),
            }
        )
        review = row.get("metadata_review") or {}
        fields = review.get("field_reviews") or {}
        tooltips.append(
            {
                "review": {
                    "value": "\n".join(
                        ["Metadata reviewed: " + str(review.get("reviewed_on") or "Not recorded")]
                        + [
                            "Parameter declaration source: "
                            + str(
                                row.get("parameter_count_source")
                                or review.get("parameter_count_source")
                                or "Existing recorded declaration"
                            )
                        ]
                        + [key.capitalize() + ": " + item["reason"] for key, item in fields.items()]
                    ),
                    "type": "text",
                }
            }
        )
    columns = [
        {"name": "Model Name", "id": "name"},
        {"name": "Repository", "id": "repository", "presentation": "markdown"},
        score_column("Evaluation Score (%)", "score"),
        {"name": "Completed Datasets", "id": "completed", "type": "numeric"},
        {"name": "Model Family", "id": "family"},
        {"name": "Parameters", "id": "parameters"},
        {"name": "Last Observed", "id": "observed"},
        {"name": "License", "id": "license"},
        {"name": "Metadata review", "id": "review"},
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
    profile_table.tooltip_data = tooltips
    profile_table.tooltip_duration = None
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
                "Evaluation score uses the same common benchmark sample as Performance. Last observed records catalog metadata collection, not user access."
            ),
            html.P(
                "Family groups use publisher anchors or declared lineage. Metadata review does not approve tool-use eligibility; unknown sizes and licensing remain pending."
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
