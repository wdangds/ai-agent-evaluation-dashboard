"""Five primary pages; data loading and callbacks live in separate modules."""

from dash import dcc, html

from src.dashboard.components import control
from src.dashboard.datasets import catalog_layout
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
            html.H2("Dataset Profiles"),
            catalog_layout(),
            html.Div(
                [
                    control(
                        "dataset-filter",
                        "Dataset or publisher",
                        [{"label": "All Datasets", "value": "all"}],
                    ),
                    control(
                        "purpose-filter",
                        "Purpose",
                        [
                            {"label": "All purposes", "value": "all"},
                            {"label": "Evaluation", "value": "evaluation"},
                            {"label": "Training", "value": "training"},
                        ],
                    ),
                    control(
                        "status-filter",
                        "Data checks",
                        [
                            {"label": label, "value": value}
                            for value, label in (
                                ("all", "All statuses"),
                                ("validated", "Structure validated"),
                                ("needs_review", "Needs review"),
                                ("full_profiled", "Full manifest profiled"),
                                ("full_profiled_with_findings", "Full scan with findings"),
                                ("sample_profiled", "Sample profiled"),
                                ("schema_preview", "File metadata only"),
                                ("metadata_only", "Metadata only"),
                                ("deferred", "Deferred"),
                                ("error", "Failed attempt"),
                            )
                        ],
                    ),
                    control(
                        "sort",
                        "Sort profiles",
                        [
                            {"label": label, "value": value}
                            for value, label in (
                                ("dataset", "Dataset name"),
                                ("rows", "Rows scanned"),
                                ("duplicates", "Repeated inputs"),
                            )
                        ],
                        "dataset",
                    ),
                ],
                className="filter-grid",
            ),
            html.Div(id="dataset-profile"),
            html.Div(
                [
                    html.Div(
                        [
                            html.H3("Profile comparison"),
                            html.Button("Download CSV", id="download", n_clicks=0),
                            html.Button(
                                "Download database report", id="download-dataset-report", n_clicks=0
                            ),
                        ],
                        className="panel-heading",
                    ),
                    html.P(id="matching-count"),
                    html.Div(id="comparison"),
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
                    html.P(
                        "Database-wide overview using one evidence-preferred version per dataset. "
                        "Each file profile counts separately; full scans and samples retain separate scopes. "
                        "The filters above apply to the table and details, not this overview."
                    ),
                    html.P(id="distribution-summary", role="status"),
                    html.Div(
                        dcc.Graph(
                            id="comparison-chart",
                            config={"displayModeBar": False, "responsive": True},
                        ),
                        className="chart-scroll",
                    ),
                    html.Details(
                        [
                            html.Summary("Profile measurements and source information"),
                            control("profile-choice", "Profile", [], None),
                            html.Div(id="profile-details"),
                        ]
                    ),
                ],
                id="file-evidence",
            ),
        ]
    )


def layout():
    return html.Main(
        [
            dcc.Store(id="snapshot"),
            dcc.Store(id="catalog-snapshot"),
            dcc.Store(id="delivery-version"),
            dcc.Store(id="dataset-profile-focus"),
            dcc.Interval(id="poll", interval=900_000, n_intervals=0),
            dcc.Download(id="csv-download"),
            dcc.Download(id="dataset-report-download"),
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
                    html.Div(id="catalog-content"),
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
