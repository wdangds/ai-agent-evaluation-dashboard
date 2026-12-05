"""Unified capability comparison. All scientific calculations live in analytics.py."""

import plotly.graph_objects as go
from dash import Input, Output, dcc, html

from src.dashboard.analytics import build_analysis, filter_models
from src.dashboard.capabilities import CAPABILITIES
from src.dashboard.components import control, data_table, figure, graph, score_column, stat_strip


def layout():
    return html.Div(
        [
            html.H2("Performance"),
            html.Div(id="performance-summary"),
            html.Div(
                [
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
                        "Capability coverage",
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
                className="filter-grid",
            ),
            html.P(id="performance-basis"),
            data_table("capability-leaderboard", []),
            html.Div(
                [graph("capability-heatmap"), graph("capability-comparison")],
                className="two-columns",
            ),
        ]
    )


def charts(rows, capabilities):
    matrix = figure("Model capability scores", "Capability", "Model")
    compare = figure("Capability comparison", "Accuracy (%)", "Model")
    if not rows or not capabilities:
        for chart in (matrix, compare):
            chart.add_annotation(
                text="No complete comparable evaluations available", showarrow=False
            )
        return matrix, compare
    # Sorting is presentation-only; the reference cohorts were chosen before user filters.
    visible = sorted(rows, key=lambda r: (-r["covered"], r["name"]))[:30]
    labels = [CAPABILITIES[c]["label"] for c in capabilities]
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
        (CAPABILITIES[c]["label"], r["name"])
        for r in visible
        for c in capabilities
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
            name=CAPABILITIES[cap]["label"],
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


def render(snapshot, family="all", coverage="all", search="", size=None):
    analysis = build_analysis(snapshot)
    rows = filter_models(analysis, family, coverage, search, size)
    caps = analysis["capabilities"]
    columns = [{"name": "Model", "id": "name"}, {"name": "Model Family", "id": "family"}]
    columns += [score_column(CAPABILITIES[c]["label"] + " (%)", c) for c in caps]
    columns.append({"name": "Coverage", "id": "coverage"})
    data = [
        {"name": r["name"], "family": r["family"], "coverage": r["coverage"], **r["scores"]}
        for r in rows
    ]
    summary = stat_strip(
        [
            (
                label,
                analysis["summary"][key]
                if snapshot.get("evaluation_evidence_state") == "ready"
                else None,
            )
            for key, label in (
                ("models", "Evaluated models"),
                ("datasets", "Scored datasets"),
                ("capabilities", "Measured capabilities"),
                ("records", "Scored evaluation records"),
            )
        ]
    )
    basis = "Score basis: " + (", ".join(analysis["bases"]) or "no completed benchmark evaluations")
    basis += ". Accuracy (%); N/A means unavailable or incomparable. Scores use a common frozen sample per source."
    if snapshot.get("evaluation_evidence_state") != "ready":
        basis = "Scored evidence is unavailable; no model scores or coverage are inferred."
    if len(rows) > 30:
        basis += f" Charts show 30 of {len(rows)} matching models; the table retains all."
    if analysis["conflicts"]:
        basis += f" {analysis['conflicts']} conflicting repeated measurements withheld."
    return summary, columns, data, *charts(rows, caps), basis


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
    )
    def update(snapshot, family, coverage, search, size):
        return render(snapshot or {}, family or "all", coverage or "all", search, size)
