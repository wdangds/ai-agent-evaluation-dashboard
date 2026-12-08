"""Five primary pages; data loading and callbacks live in separate modules."""

from dash import dcc, html

from src.dashboard.components import control
from src.dashboard.documentation import about, pipeline_methodology
from src.dashboard.performance import layout as performance_layout

PAGES = (
    ("Performance", "performance"),
    ("Model Profiles", "catalog"),
    ("Dataset Profiles", "datasets"),
    ("Pipeline & Methodology", "pipeline"),
    ("About & Contributions", "about"),
)


def dataset_layout():
    return html.Div(
        [
            html.Div(id="dataset-quality-overview"),
            html.Div(
                [
                    html.Div(
                        [
                            html.H3("Dataset metric distributions"),
                            control(
                                "chart-metric",
                                "Measurement",
                                [
                                    {"label": "Rows scanned", "value": "rows"},
                                    {"label": "Input tokens · p95", "value": "tokens"},
                                    {"label": "Repeated input rate", "value": "duplicates"},
                                ],
                                "rows",
                            ),
                        ],
                        className="panel-heading",
                    ),
                    html.Div(
                        dcc.Graph(
                            id="comparison-chart",
                            config={"displayModeBar": False, "responsive": True},
                        ),
                        className="chart-scroll",
                    ),
                    html.Details(
                        [
                            html.Summary("Chart scope & measurement notes"),
                            html.P(
                                "Database-wide: one evidence-preferred version per dataset. "
                                "Each file profile counts separately; samples and full scans remain "
                                "separate. Dataset selections do not change this distribution."
                            ),
                            html.P(id="distribution-summary", role="status"),
                        ]
                    ),
                ]
            ),
            html.H2("Dataset Profiles"),
            control(
                "dataset-filter",
                "Publisher or dataset",
                [{"label": "Choose a publisher or dataset", "value": "all"}],
            ),
            html.P(id="dataset-catalog-count"),
            html.Div(id="dataset-selected-summary"),
            html.Div(id="dataset-profile"),
            html.Details(
                [
                    html.Summary("Profile measurements and source information"),
                    control("profile-choice", "Dataset measurements", [], None),
                    html.Div(id="profile-details"),
                ],
                id="file-evidence",
                open=True,
            ),
        ]
    )


def layout():
    return html.Main(
        [
            dcc.Store(id="snapshot"),
            dcc.Store(id="catalog-snapshot"),
            dcc.Store(id="delivery-version"),
            dcc.Interval(id="poll", interval=900_000, n_intervals=0),
            html.Header(
                [
                    html.H1("AI Agent Evaluation Dashboard"),
                    html.Button("Refresh", id="refresh", n_clicks=0),
                ]
            ),
            html.P(id="data-status", role="status"),
            dcc.Tabs(
                id="view",
                value="performance",
                children=[dcc.Tab(label=label, value=value) for label, value in PAGES],
            ),
            html.Section(performance_layout(), id="performance-page"),
            html.Section(
                [
                    html.Div(id="model-overview-charts"),
                    html.H2("Model Profiles"),
                    control(
                        "catalog-status",
                        "Evaluation coverage",
                        [
                            {"label": label, "value": value}
                            for value, label in (
                                ("all", "All checkpoints"),
                                ("evaluated", "Evaluated"),
                                ("partially_evaluated", "Partially evaluated"),
                                ("not_evaluated", "Not evaluated"),
                                ("unknown", "Evidence unavailable"),
                            )
                        ],
                    ),
                    control("model-profile-select", "Model checkpoint", [], value=None),
                    html.Div(id="model-profile-detail"),
                ],
                id="catalog-page",
                style={"display": "none"},
            ),
            html.Section(dataset_layout(), id="datasets-page", style={"display": "none"}),
            html.Section(pipeline_methodology(), id="pipeline-page", style={"display": "none"}),
            html.Section(about(), id="about-page", style={"display": "none"}),
        ],
        className="main-shell",
    )
