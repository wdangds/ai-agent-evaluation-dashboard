"""Database-backed Dash explorer. Run locally with --local-compose."""

import argparse
import csv
import io
import os
from pathlib import Path

from dash import Dash, Input, Output, State, dcc, html, no_update
from dash.exceptions import PreventUpdate

from src.dashboard.cache import SnapshotCache
from src.dashboard.catalog import catalog_overview
from src.dashboard.data import (
    dashboard_engine,
    load_catalog_snapshot,
    load_model_snapshot,
    load_snapshot,
)
from src.dashboard.dataset_evidence import explorer_units, profile_name
from src.dashboard.dataset_groups import selection_ids
from src.dashboard.datasets import catalog_data, catalog_layout, dataset_profile, merge_snapshot
from src.dashboard.performance import layout as performance_layout
from src.dashboard.performance import register_callbacks as register_performance_callbacks
from src.dashboard.repository import read_version
from src.dashboard.views import (
    CHART_LIMIT,
    comparison_figure,
    comparison_table,
    methodology,
    model_overview,
    overview,
    pipeline_details,
    profile_details,
)


def dropdown(identifier, title, options, value):
    return html.Div(
        [
            html.Label(title, htmlFor=identifier),
            dcc.Dropdown(id=identifier, options=options, value=value, clearable=False),
        ],
        className="filter-field",
    )


def layout():
    return html.Div(
        [
            dcc.Store(id="snapshot"),
            dcc.Store(id="model-snapshot"),
            dcc.Store(id="catalog-snapshot"),
            dcc.Store(id="delivery-version"),
            dcc.Store(id="dataset-profile-focus"),
            dcc.Interval(id="poll", interval=900_000, n_intervals=0),
            dcc.Download(id="csv-download"),
            html.Header(
                html.Div(
                    [
                        html.A(
                            [html.Span("A", className="brand-mark"), html.Span("AGENT ATLAS")],
                            href="/",
                            className="brand",
                        ),
                        html.Span("DATA & EVALUATION OBSERVATORY", className="header-caption"),
                        html.Span("Research workspace", className="workspace-tag"),
                    ],
                    className="header-inner",
                ),
                className="site-header",
            ),
            html.Main(
                [
                    html.Div(
                        [
                            html.Div(
                                [
                                    html.P(
                                        "Hugging Face · UVA HPC · Data engineering",
                                        className="eyebrow",
                                    ),
                                    html.H1("Know the data. Measure the agents."),
                                    html.P(
                                        "Explore the datasets behind reliable tool-use evaluation, with every finding tied to its source.",
                                        className="hero-copy",
                                    ),
                                ]
                            ),
                            html.Button(
                                "Refresh data",
                                id="refresh",
                                n_clicks=0,
                                className="button button-primary",
                            ),
                        ],
                        className="hero",
                    ),
                    html.P(id="data-status", className="muted", role="status"),
                    dcc.Loading(html.Div(id="overview"), type="circle", delay_show=350),
                    dcc.Tabs(
                        id="view",
                        value="datasets",
                        className="nav-tabs",
                        parent_className="tab-container",
                        children=[
                            dcc.Tab(
                                label="Performance",
                                value="performance",
                                className="nav-tab",
                                selected_className="nav-tab-active",
                            ),
                            dcc.Tab(
                                label="Model discovery",
                                value="catalog",
                                className="nav-tab",
                                selected_className="nav-tab-active",
                            ),
                            dcc.Tab(
                                label="Dataset explorer",
                                value="datasets",
                                className="nav-tab",
                                selected_className="nav-tab-active",
                            ),
                            dcc.Tab(
                                label="Pipeline & sources",
                                value="pipeline",
                                className="nav-tab",
                                selected_className="nav-tab-active",
                            ),
                            dcc.Tab(
                                label="Methodology",
                                value="methodology",
                                className="nav-tab",
                                selected_className="nav-tab-active",
                            ),
                            dcc.Tab(
                                label="GPU smoke evidence",
                                value="models",
                                className="nav-tab",
                                selected_className="nav-tab-active",
                            ),
                        ],
                    ),
                    html.Section(
                        [
                            section_intro(),
                            catalog_layout(),
                            html.Div(
                                [
                                    dropdown(
                                        "dataset-filter",
                                        "Dataset collection / version",
                                        [{"label": "All publisher collections", "value": "all"}],
                                        "all",
                                    ),
                                    dropdown(
                                        "purpose-filter",
                                        "Profile purpose",
                                        [
                                            {"label": "All purposes", "value": "all"},
                                            {
                                                "label": "Evaluation candidate",
                                                "value": "evaluation",
                                            },
                                            {"label": "Training", "value": "training"},
                                        ],
                                        "all",
                                    ),
                                    dropdown(
                                        "status-filter",
                                        "Check status",
                                        [
                                            {"label": "All statuses", "value": "all"},
                                            {"label": "Structure validated", "value": "validated"},
                                            {"label": "Needs review", "value": "needs_review"},
                                            {
                                                "label": "Full manifest profiled",
                                                "value": "full_profiled",
                                            },
                                            {
                                                "label": "Full manifest · parse findings",
                                                "value": "full_profiled_with_findings",
                                            },
                                            {
                                                "label": "Sample profiled",
                                                "value": "sample_profiled",
                                            },
                                            {
                                                "label": "File metadata only",
                                                "value": "schema_preview",
                                            },
                                            {"label": "Metadata only", "value": "metadata_only"},
                                            {"label": "Deferred", "value": "deferred"},
                                            {"label": "Failed attempt", "value": "error"},
                                        ],
                                        "all",
                                    ),
                                    dropdown(
                                        "sort",
                                        "Sort profiles",
                                        [
                                            {"label": "Dataset name", "value": "dataset"},
                                            {"label": "Rows scanned", "value": "rows"},
                                            {"label": "Repeated inputs", "value": "duplicates"},
                                        ],
                                        "dataset",
                                    ),
                                ],
                                className="filter-grid",
                            ),
                            html.Div(id="dataset-profile"),
                            html.Div(
                                [
                                    html.Article(
                                        [
                                            html.Div(
                                                [
                                                    html.H3("Profile comparison"),
                                                    html.Button(
                                                        "Download CSV",
                                                        id="download",
                                                        n_clicks=0,
                                                        className="button",
                                                    ),
                                                ],
                                                className="panel-heading",
                                            ),
                                            html.P(id="matching-count", className="muted"),
                                            html.Div(id="comparison"),
                                            html.P(
                                                "¹ References / structurally valid rows when checked; generic discovery leaves this unknown. Training response presence differs from verified gold. ² Diagnostic token lengths exclude model chat templates. Each profile labels full-file, manifest, partial or sample coverage.",
                                                className="footnote",
                                            ),
                                        ],
                                        className="panel",
                                    ),
                                    html.Article(
                                        [
                                            html.Div(
                                                [
                                                    html.Div(
                                                        [
                                                            html.P(
                                                                "Explore measurements",
                                                                className="eyebrow",
                                                            ),
                                                            html.H3("Size, length & repetition"),
                                                        ]
                                                    ),
                                                    dropdown(
                                                        "chart-metric",
                                                        "Measurement",
                                                        [
                                                            {
                                                                "label": "Rows scanned",
                                                                "value": "rows",
                                                            },
                                                            {
                                                                "label": "Initial-input tokens · p95",
                                                                "value": "tokens",
                                                            },
                                                            {
                                                                "label": "Repeated input rate",
                                                                "value": "duplicates",
                                                            },
                                                        ],
                                                        "rows",
                                                    ),
                                                ],
                                                className="panel-heading",
                                            ),
                                            dcc.Graph(
                                                id="comparison-chart",
                                                config={
                                                    "displayModeBar": False,
                                                    "responsive": True,
                                                },
                                                style={"height": 350},
                                            ),
                                            html.P(
                                                "Measurements use the scope shown in each profile. Repeated-input rates use scanned rows for reviewed files and recognized inputs for generic profiles. Sample statistics describe a nonrandom prefix. Quantiles are not pooled across files; row counts do not measure quality.",
                                                className="footnote",
                                            ),
                                        ],
                                        className="panel",
                                    ),
                                    html.Article(
                                        [
                                            html.Div(
                                                [
                                                    html.Div(
                                                        [
                                                            html.P(
                                                                "Inspect the evidence",
                                                                className="eyebrow",
                                                            ),
                                                            html.H3("Profile details"),
                                                        ]
                                                    ),
                                                    dropdown(
                                                        "profile-choice",
                                                        "Selected profile",
                                                        [],
                                                        None,
                                                    ),
                                                ],
                                                className="panel-heading",
                                            ),
                                            html.Div(id="profile-details"),
                                        ],
                                        className="panel",
                                        id="profile-section",
                                    ),
                                ],
                                id="file-evidence",
                            ),
                        ],
                        id="datasets-page",
                    ),
                    html.Section(id="pipeline-page", style={"display": "none"}),
                    html.Section(id="methodology-page", style={"display": "none"}),
                    html.Section(id="models-page", style={"display": "none"}),
                    html.Section(
                        performance_layout(), id="performance-page", style={"display": "none"}
                    ),
                    html.Section(
                        [
                            html.Div(
                                [
                                    dropdown(
                                        "catalog-status",
                                        "Scored evaluation",
                                        [
                                            {"label": "All statuses", "value": "all"},
                                            {"label": "Not evaluated", "value": "not_evaluated"},
                                            {
                                                "label": "Partially evaluated",
                                                "value": "partially_evaluated",
                                            },
                                            {"label": "Evaluated", "value": "evaluated"},
                                            {"label": "Evidence unavailable", "value": "unknown"},
                                        ],
                                        "all",
                                    ),
                                ],
                                className="filter-grid",
                            ),
                            html.Div(id="catalog-content"),
                        ],
                        id="catalog-page",
                        style={"display": "none"},
                    ),
                    html.Footer(
                        [
                            html.Strong("AGENT ATLAS"),
                            html.Span("Source evidence first. Reproducible comparisons next."),
                            html.Span("Dash + PostgreSQL"),
                        ]
                    ),
                ],
                className="main-shell",
            ),
        ]
    )


def section_intro():
    return html.Div(
        [
            html.Div(
                [
                    html.P("Dataset intelligence", className="eyebrow"),
                    html.H2("Explore datasets & their evidence"),
                ]
            ),
            html.P(
                "Browse discovered datasets, open a readable profile, and inspect the checks and model results available for each version.",
                className="muted",
            ),
        ],
        className="section-heading",
    )


def comparison_csv(units):
    output = io.StringIO()
    columns = [
        "canonical_dataset",
        "file",
        "purpose",
        "status",
        "rows_seen",
        "valid_rows",
        "invalid_rows",
        "duplicate_initial_input_rows",
        "duplicate_record_rows",
        "reference_coverage",
        "reference_present_rows",
        "reference_kind",
        "initial_input_tokens_p95",
        "revision",
        "profile_id",
        "measurement_scope",
        "profile_kind",
        "duplicate_input_denominator",
        "member_repository",
    ]
    writer = csv.DictWriter(output, fieldnames=columns)
    writer.writeheader()
    for unit in units:
        metrics = unit["metrics"]
        row = {key: metrics.get(key) for key in columns if key in metrics}
        row.update(
            canonical_dataset=unit["canonical_id"],
            file=unit["unit_key"],
            purpose=unit.get("purpose"),
            status=unit.get("status"),
            initial_input_tokens_p95=metrics.get("distributions", {})
            .get("initial_input_tokens", {})
            .get("p95"),
            revision=unit["spec"].get("revision"),
            profile_id=unit["profile_id"],
            member_repository=unit.get("member_repository")
            or (unit.get("discovery_row") or {}).get("repository"),
            reference_kind=unit["spec"].get("reference_kind"),
            measurement_scope=unit.get("coverage"),
            profile_kind="generic_discovery" if "discovery_row" in unit else "reviewed_file",
            duplicate_input_denominator=metrics.get("duplicate_input_denominator")
            if "discovery_row" in unit
            else metrics.get("rows_seen"),
        )
        writer.writerow(row)
    return output.getvalue()


def create_app(*, engine=None, local_compose=False, hosted=False):
    app = Dash(__name__, assets_folder=str(Path(__file__).parent / "assets"))
    app.title = "Agent Atlas · Dataset Explorer"
    app.layout = layout
    register_performance_callbacks(app)

    def read_data():
        snapshot = load_snapshot(engine, local_compose=local_compose, hosted=hosted)
        catalog = load_catalog_snapshot(engine, local_compose=local_compose, hosted=hosted)
        return {
            "snapshot": snapshot,
            "models": load_model_snapshot(
                engine,
                local_compose=local_compose,
                hosted=hosted,
                evidence=catalog.get("coverage")
                if catalog.get("evaluation_evidence_state") == "ready"
                else None,
            ),
            "catalog": catalog,
        }

    cache = SnapshotCache(
        read_data,
        version_loader=lambda: read_version(
            engine if engine is not None else dashboard_engine(local_compose, hosted)
        ),
        ttl=int(os.getenv("DASHBOARD_CACHE_SECONDS", "3600")),
        path=os.getenv("DASHBOARD_CACHE_PATH", ".cache/dashboard/snapshot.json")
        if hosted and engine is None
        else None,
        seed=Path(__file__).parents[1] / "data/sample/dashboard_snapshot.json.gz"
        if hosted and engine is None
        else None,
    )
    app.clientside_callback(
        """function(content, selected, previous) {
            if (selected && selected !== 'all' && selected !== previous) {
                requestAnimationFrame(function() {
                    const card = document.getElementById('dataset-profile');
                    if (card) card.scrollIntoView({behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth', block: 'start'});
                });
            }
            return selected || null;
        }""",
        Output("dataset-profile-focus", "data"),
        Input("dataset-profile", "children"),
        State("dataset-filter", "value"),
        State("dataset-profile-focus", "data"),
        prevent_initial_call=True,
    )

    @app.callback(
        Output("snapshot", "data"),
        Output("model-snapshot", "data"),
        Output("catalog-snapshot", "data"),
        Output("data-status", "children"),
        Output("delivery-version", "data"),
        Input("poll", "n_intervals"),
        Input("refresh", "n_clicks"),
        State("delivery-version", "data"),
    )
    def refresh(_poll, _clicks, seen_version):
        values, status = cache.get()
        if seen_version == status["revision"]:
            return no_update, no_update, no_update, status["message"], no_update
        snapshot, catalog = values["snapshot"], values["catalog"]
        return (
            merge_snapshot(snapshot, catalog),
            values["models"],
            catalog,
            status["message"],
            status["revision"],
        )

    @app.callback(
        Output("catalog-content", "children"),
        Input("catalog-snapshot", "data"),
        Input("catalog-status", "value"),
    )
    def render_catalog(snapshot, status):
        return catalog_overview(snapshot or {}, "model", status)

    @app.callback(Output("models-page", "children"), Input("model-snapshot", "data"))
    def render_models(snapshot):
        return model_overview(snapshot or {})

    @app.callback(
        Output("overview", "children"),
        Output("dataset-filter", "options"),
        Output("pipeline-page", "children"),
        Output("methodology-page", "children"),
        Output("dataset-catalog-table", "data"),
        Output("dataset-catalog-count", "children"),
        Input("snapshot", "data"),
    )
    def render_snapshot(snapshot):
        snapshot = snapshot or {}
        data, options, note = catalog_data(snapshot)
        return (
            overview(snapshot),
            options,
            pipeline_details(snapshot),
            methodology(snapshot),
            data,
            note,
        )

    @app.callback(
        Output("comparison", "children"),
        Output("comparison-chart", "figure"),
        Output("comparison-chart", "style"),
        Output("profile-choice", "options"),
        Output("profile-choice", "value"),
        Output("matching-count", "children"),
        Input("snapshot", "data"),
        Input("dataset-filter", "value"),
        Input("purpose-filter", "value"),
        Input("status-filter", "value"),
        Input("sort", "value"),
        Input("chart-metric", "value"),
        State("profile-choice", "value"),
    )
    def render_comparison(snapshot, dataset, purpose, status, sort, metric, selected):
        units = explorer_units(snapshot or {}, dataset, purpose, status, sort)
        options = [
            {
                "label": f"{profile_name(unit)} · {unit['spec'].get('category', unit['unit_key']).replace('_', ' ')}",
                "value": unit["unit_key"],
            }
            for unit in units
        ]
        keys = {unit["unit_key"] for unit in units}
        choice = selected if selected in keys else units[0]["unit_key"] if units else None
        files = len(units)
        datasets = len({unit.get("member_repository", unit["canonical_id"]) for unit in units})
        count = f"{files} {'profile' if files == 1 else 'profiles'} · {datasets} {'dataset' if datasets == 1 else 'datasets'} in this view. Chart: up to {CHART_LIMIT} profiles with this measurement, in the selected order."
        figure = comparison_figure(units, metric)
        return (
            comparison_table(units),
            figure,
            {"height": figure.layout.height},
            options,
            choice,
            count,
        )

    @app.callback(
        Output("dataset-filter", "value"),
        Input("dataset-catalog-table", "active_cell"),
        State("snapshot", "data"),
        prevent_initial_call=True,
    )
    def select_dataset(cell, snapshot):
        selected = (cell or {}).get("row_id")
        if selected not in selection_ids(snapshot or {}):
            raise PreventUpdate
        return selected

    @app.callback(
        Output("dataset-profile", "children"),
        Output("file-evidence", "style"),
        Input("dataset-filter", "value"),
        Input("snapshot", "data"),
    )
    def render_dataset_profile(selected, snapshot):
        snapshot = snapshot or {}
        return dataset_profile(snapshot, selected), {
            "display": "block"
            if selected == "all" or selected in selection_ids(snapshot)
            else "none"
        }

    @app.callback(
        Output("profile-details", "children"),
        Input("snapshot", "data"),
        Input("profile-choice", "value"),
    )
    def render_profile(snapshot, choice):
        return profile_details(snapshot or {}, choice)

    @app.callback(
        *[
            Output(f"{page}-page", "style")
            for page in ("datasets", "pipeline", "methodology", "models", "catalog", "performance")
        ],
        Input("view", "value"),
    )
    def switch_page(selected):
        return [
            {"display": "block" if selected == page else "none"}
            for page in ("datasets", "pipeline", "methodology", "models", "catalog", "performance")
        ]

    @app.callback(
        Output("csv-download", "data"),
        Input("download", "n_clicks"),
        State("snapshot", "data"),
        State("dataset-filter", "value"),
        State("purpose-filter", "value"),
        State("status-filter", "value"),
        State("sort", "value"),
        prevent_initial_call=True,
    )
    def download_csv(clicks, snapshot, dataset, purpose, status, sort):
        if not clicks or not snapshot:
            raise PreventUpdate
        units = explorer_units(snapshot, dataset, purpose, status, sort)
        if not units:
            raise PreventUpdate
        return dcc.send_string(
            comparison_csv(units), f"dataset-profiles-{snapshot.get('run_id') or 'discovery'}.csv"
        )

    @app.server.get("/healthz")
    def health():
        return {"status": "ok", "display_cache": "v1", "commit": os.getenv("RENDER_GIT_COMMIT")}

    return app


app = create_app(
    local_compose=os.getenv("DASHBOARD_LOCAL_COMPOSE") == "1",
    hosted=os.getenv("DASHBOARD_DATABASE_TARGET") == "hosted",
)
server = app.server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    destination = parser.add_mutually_exclusive_group()
    destination.add_argument(
        "--local-compose",
        action="store_true",
        help="Connect through Docker's published db port from the host",
    )
    destination.add_argument(
        "--hosted",
        action="store_true",
        help="Read Supabase/Neon using private DATASET_DATABASE_URL",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8050)))
    args = parser.parse_args()
    if args.local_compose:
        app = create_app(local_compose=True)
    elif args.hosted:
        app = create_app(hosted=True)
    app.run(host=args.host, port=args.port, debug=False)
