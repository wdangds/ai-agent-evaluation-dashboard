"""Callback registration; interactions use delivered snapshots rather than new database reads."""

from datetime import UTC, datetime

from dash import Input, Output, State, dcc, no_update
from dash.exceptions import PreventUpdate

from src.dashboard.catalog import catalog_overview
from src.dashboard.collections import selection_ids
from src.dashboard.datasets import catalog_data, dataset_profile, merge_snapshot
from src.dashboard.exports import comparison_csv
from src.dashboard.performance import register_callbacks as register_performance_callbacks
from src.dashboard.profiles import explorer_units, profile_name
from src.dashboard.views import (
    CHART_LIMIT,
    comparison_figure,
    comparison_table,
    date_text,
    profile_details,
)


def register_callbacks(app, cache):
    register_performance_callbacks(app)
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
        Output("catalog-snapshot", "data"),
        Output("data-status", "children"),
        Output("delivery-version", "data"),
        Input("poll", "n_intervals"),
        Input("refresh", "n_clicks"),
        State("delivery-version", "data"),
    )
    def refresh(_poll, _clicks, seen_version):
        values, status = cache.get()
        message = status["message"]
        if status["state"] == "ready" and status.get("fetched_at") is not None:
            message = "Data retrieved " + date_text(
                datetime.fromtimestamp(status["fetched_at"], UTC).isoformat()
            )
        if seen_version == status["revision"]:
            return no_update, no_update, message, no_update
        snapshot, catalog = values["snapshot"], values["catalog"]
        return (
            merge_snapshot(snapshot, catalog),
            catalog,
            message,
            status["revision"],
        )

    @app.callback(
        Output("catalog-content", "children"),
        Input("catalog-snapshot", "data"),
        Input("catalog-status", "value"),
    )
    def render_catalog(snapshot, status):
        return catalog_overview(snapshot or {}, "model", status)

    @app.callback(
        Output("dataset-filter", "options"),
        Output("dataset-catalog-table", "data"),
        Output("dataset-catalog-count", "children"),
        Input("snapshot", "data"),
    )
    def render_snapshot(snapshot):
        data, options, note = catalog_data(snapshot or {})
        return options, data, note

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
        count = f"{files} profiles · {datasets} datasets · chart shows up to {CHART_LIMIT} profiles"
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
            for page in ("performance", "catalog", "datasets", "pipeline", "about")
        ],
        Input("view", "value"),
    )
    def switch_page(selected):
        return [
            {"display": "block" if selected == page else "none"}
            for page in ("performance", "catalog", "datasets", "pipeline", "about")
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
