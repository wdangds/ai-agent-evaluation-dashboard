"""Unified capability comparison. All scientific calculations live in analytics.py."""

from collections import defaultdict
from html import escape

import plotly.graph_objects as go
from dash import Input, Output, dcc, html

from src.catalog.dataset_metadata import dataset_taxonomy
from src.dashboard.analytics import (
    build_analysis,
    filter_models,
    panel_identity,
    profile_results,
    select_category,
)
from src.dashboard.capabilities import METRICS, capability, capability_category, capability_label
from src.dashboard.components import control, data_table, figure, graph, score_column, stat_strip
from src.dashboard.names import ExperimentNames, names_for


def layout():
    return html.Div(
        [
            html.H2("Performance"),
            html.Div(id="performance-summary"),
            html.Div(
                [
                    control(
                        "performance-category",
                        "Capability category",
                        [{"label": "All categories", "value": "all"}]
                        + [
                            {"label": value["label"], "value": key}
                            for key, value in dataset_taxonomy().categories.items()
                        ],
                    ),
                    html.Div(
                        [
                            html.Label("Search models", htmlFor="performance-search"),
                            dcc.Input(
                                id="performance-search",
                                type="search",
                                debounce=True,
                                placeholder="Model name",
                            ),
                        ],
                        className="filter-field",
                    ),
                    control(
                        "performance-family",
                        "Model family",
                        [{"label": "All families", "value": "all"}],
                    ),
                    control(
                        "performance-coverage",
                        "Task score coverage",
                        [
                            {"label": "All evaluated models", "value": "all"},
                            {"label": "Complete", "value": "complete"},
                            {"label": "Partial", "value": "partial"},
                        ],
                    ),
                    html.Div(
                        [
                            html.Label("Maximum parameters (B)", htmlFor="performance-size"),
                            dcc.Input(
                                id="performance-size", type="number", min=0, step=0.5, debounce=True
                            ),
                        ],
                        className="filter-field",
                    ),
                ],
                className="filter-grid performance-filters",
            ),
            html.Details(
                [
                    html.Summary("Score definitions & comparability"),
                    html.P(id="performance-basis"),
                ]
            ),
            data_table("capability-leaderboard", [], merge_duplicate_headers=True),
            html.Div(
                [graph("capability-heatmap"), graph("capability-comparison")],
                className="two-columns",
            ),
        ]
    )


def charts(rows, capabilities, *, category="all"):
    matrix = figure("Measured tasks by capability category", "", "Model")
    compare = figure("Task score comparison", "Accuracy (%)", "Model")
    if not rows or not capabilities:
        for chart in (matrix, compare):
            chart.add_annotation(
                text="No scores available for this category"
                if category != "all"
                else "No complete comparable evaluations available",
                showarrow=False,
            )
            chart.update_xaxes(visible=False)
            chart.update_yaxes(visible=False)
        return matrix, compare
    # Sorting is presentation-only; the reference cohorts were chosen before user filters.
    visible = sorted(rows, key=lambda r: (-r["covered"], r["name"]))[:30]
    labels = [f"{capability_category(c)['label']}<br>{capability_label(c)}" for c in capabilities]
    text = []
    for row in visible:
        details = []
        for cap in capabilities:
            measured = row["measurements"][cap]
            details.append(
                "<br>".join(
                    f"{m['dataset']}: {m['passed']}/{m['expected']}<br>{m['metric']}"
                    for m in measured
                )
                or "Not evaluated"
            )
        text.append(details)
    matrix.add_trace(
        go.Heatmap(
            x=labels,
            y=[r["name"] for r in visible],
            z=[[r["scores"][c] for c in capabilities] for r in visible],
            customdata=text,
            text=[
                [
                    f"{r['scores'][c]:.1f}" if r["scores"][c] is not None else ""
                    for c in capabilities
                ]
                for r in visible
            ],
            texttemplate="%{text}",
            zmin=0,
            zmax=100,
            colorscale="Greys",
            hoverongaps=False,
            colorbar={"title": "Accuracy %"},
            hovertemplate="%{y}<br>%{x}<br>%{z:.1f}%<br>%{customdata}<extra></extra>",
        )
    )
    missing = [
        (labels[index], r["name"])
        for r in visible
        for index, c in enumerate(capabilities)
        if r["scores"][c] is None
    ]
    if missing:
        matrix.add_scatter(
            x=[p[0] for p in missing],
            y=[p[1] for p in missing],
            mode="text",
            text=["N/A"] * len(missing),
            hoverinfo="skip",
            showlegend=False,
        )
    matrix.update_yaxes(autorange="reversed", automargin=True)
    for cap in capabilities:
        compare.add_scatter(
            x=[r["scores"][cap] for r in visible],
            y=[r["name"] for r in visible],
            name=capability_label(cap),
            legendgroup=capability_category(cap)["id"],
            legendgrouptitle_text=capability_category(cap)["label"],
            mode="markers",
            hovertemplate="%{y}<br>%{x:.1f}%<extra>%{fullData.name}</extra>",
        )
    compare.update_xaxes(range=[0, 100])
    compare.update_yaxes(autorange="reversed", automargin=True)
    compare.update_layout(
        legend={"orientation": "h", "y": 1.3, "x": 0}, margin={"l": 160, "r": 25, "t": 110, "b": 60}
    )
    matrix.update_xaxes(tickangle=-25, automargin=True)
    return matrix, compare


def render(snapshot, family="all", coverage="all", search="", size=None, category="all"):
    analysis = build_analysis(snapshot)
    scoped = select_category(analysis, category)
    rows = filter_models(scoped, family, coverage, search, size)
    caps = scoped["capabilities"]
    columns = [
        {"name": ["Model", "Model"], "id": "name"},
        {"name": ["Model Family", "Model Family"], "id": "family"},
    ]
    columns += [
        score_column([capability_category(c)["label"], capability_label(c) + " (%)"], c)
        for c in caps
    ]
    columns.append({"name": ["Coverage", "Scored tasks"], "id": "coverage"})
    data = [
        {"name": r["name"], "family": r["family"], "coverage": r["coverage"], **r["scores"]}
        for r in rows
    ]
    summary = stat_strip(
        [
            (
                label,
                scoped["summary"][key]
                if snapshot.get("evaluation_evidence_state") == "ready"
                else None,
            )
            for key, label in (
                ("models", "Evaluated models"),
                ("datasets", "Scored datasets"),
                ("capabilities", "Measured task types"),
                ("records", "Scored evaluation records"),
            )
        ]
    )
    basis = "Score basis: " + (", ".join(scoped["bases"]) or "no completed benchmark evaluations")
    basis += ". Accuracy (%); N/A means unavailable or incomparable. Scores use a common frozen sample per source."
    basis += " Category labels follow the shared dataset taxonomy. Metadata tags do not assign model scores; coverage counts measured task types in the selected category, not every catalog tag."
    if category != "all":
        group = dataset_taxonomy().categories.get(category)
        basis += " Selected category: " + (group["label"] if group else "Unknown category") + "."
    if snapshot.get("evaluation_evidence_state") != "ready":
        basis = "Scored evidence is unavailable; no model scores or coverage are inferred."
    if len(rows) > 30:
        basis += f" Charts show 30 of {len(rows)} matching models; the table retains all."
    if analysis["conflicts"]:
        basis += f" {analysis['conflicts']} conflicting repeated measurements withheld."
    return summary, columns, data, *charts(rows, caps, category=category), basis


def register_callbacks(app):
    @app.callback(Output("performance-family", "options"), Input("catalog-snapshot", "data"))
    def families(snapshot):
        analysis = build_analysis(snapshot or {})
        return [{"label": "All families", "value": "all"}] + [
            {"label": f, "value": f} for f in sorted({r["family"] for r in analysis["models"]})
        ]

    @app.callback(
        Output("performance-summary", "children"),
        Output("capability-leaderboard", "columns"),
        Output("capability-leaderboard", "data"),
        Output("capability-heatmap", "figure"),
        Output("capability-comparison", "figure"),
        Output("performance-basis", "children"),
        Input("catalog-snapshot", "data"),
        Input("performance-family", "value"),
        Input("performance-coverage", "value"),
        Input("performance-search", "value"),
        Input("performance-size", "value"),
        Input("performance-category", "value"),
    )
    def update(snapshot, family, coverage, search, size, category):
        return render(
            snapshot or {}, family or "all", coverage or "all", search, size, category or "all"
        )


def profile_performance(snapshot, kind, identities):
    """One reusable scatter plot for model, dataset and publisher member profiles."""
    evidence = profile_results(snapshot, kind, identities)
    counterpart = "model" if kind == "dataset" else "dataset"
    result = figure(
        "Model performance across member datasets"
        if kind == "dataset" and len(identities) > 1
        else "Model performance on this dataset"
        if kind == "dataset"
        else "Performance across datasets",
        "Accuracy (%)",
        counterpart.capitalize(),
    )
    names = names_for(snapshot)
    experiments = ExperimentNames(evidence["edges"])
    grouped = defaultdict(list)
    for edge in evidence["edges"]:
        grouped[(edge["scorer_id"], panel_identity(edge))].append(edge)
    for (scorer, _), edges in sorted(grouped.items()):
        sample = edges[0]
        diagnostic = METRICS[scorer]["purpose"] != "evaluation"
        metric = METRICS[scorer]["label"]
        dataset = names.artifact("dataset", sample["dataset_id"], sample["dataset_revision"])
        experiment = experiments.suffix(sample)
        legend = (
            (dataset + " · " if kind == "model" or len(identities) > 1 else "")
            + metric
            + experiment
        )
        if diagnostic:
            legend += " · training-reference diagnostic"
        labels, details, scores = [], [], []
        for edge in sorted(
            edges, key=lambda item: (item[f"{counterpart}_id"], item[f"{counterpart}_revision"])
        ):
            labels.append(
                names.artifact(
                    counterpart, edge[f"{counterpart}_id"], edge[f"{counterpart}_revision"]
                )
            )
            categories = list(
                dict.fromkeys(
                    capability_category(capability(scorer, task))["label"]
                    for task in edge["categories"]
                )
            )
            details.append(
                [
                    escape(names.artifact("dataset", edge["dataset_id"], edge["dataset_revision"])),
                    escape(names.artifact("model", edge["model_id"], edge["model_revision"])),
                    escape(metric),
                    sum(group["expected"] for group in edge["category_metrics"].values()),
                    sum(group["passed"] for group in edge["category_metrics"].values()),
                    "Training-reference diagnostic" if diagnostic else "Benchmark evaluation",
                    escape(", ".join(categories)),
                    escape(experiment.strip(" ·") or "Frozen evaluation sample"),
                ]
            )
            scores.append(100 * edge["accuracy"])
        result.add_scatter(
            x=scores,
            y=labels,
            mode="markers",
            name=escape(legend),
            customdata=details,
            marker={"size": 11, "symbol": "diamond-open" if diagnostic else "circle"},
            hovertemplate=(
                "%{customdata[1]}<br>%{customdata[0]}<br>%{x:.1f}% · "
                "%{customdata[4]:,}/%{customdata[3]:,} correct<br>%{customdata[2]}"
                "<br>%{customdata[5]}<br>%{customdata[6]}<br>%{customdata[7]}<extra></extra>"
            ),
        )
    result.update_xaxes(range=[0, 100])
    result.update_yaxes(
        type="category",
        autorange="reversed",
        automargin=True,
        showticklabels=bool(evidence["edges"]),
    )
    plot_height = max(185, 32 * len({label for trace in result.data for label in trace.y}))
    bottom = 65 + max(45, 30 * len(grouped))
    result.update_layout(
        height=55 + plot_height + bottom,
        margin=dict(l=175 if evidence["edges"] else 65, r=30, t=55, b=bottom),
        legend=dict(orientation="h", y=-60 / plot_height, yanchor="top"),
    )
    if not evidence["edges"]:
        subject = "dataset" if kind == "dataset" else "model"
        message = (
            "Evaluation results are<br>currently unavailable."
            if evidence["state"] != "ready"
            else f"No complete, verified results imported<br>for this {subject} version yet."
            if evidence["attempted"]
            else f"This {subject} has not been evaluated<br>in the dashboard yet."
        )
        result.add_annotation(
            text=message, x=0.5, y=0.5, xref="paper", yref="paper", showarrow=False
        )
    caption = "Each point is a separate frozen sample and metric; scores are not averaged across datasets or runs."
    if evidence["conflicts"]:
        caption += f" {evidence['conflicts']} conflicting repeated measurements withheld."
    return html.Div(
        [
            dcc.Graph(figure=result, config={"displayModeBar": False, "responsive": True}),
            html.Small(caption, className="evidence-caption")
            if evidence["edges"] or evidence["conflicts"]
            else None,
        ],
        className="profile-performance",
    )
