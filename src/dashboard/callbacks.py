"""Callback registration; interactions use delivered snapshots rather than new database reads."""

import re
from datetime import UTC, datetime
from urllib.parse import parse_qs

from dash import Input, Output, State, no_update

from src.catalog.model_metadata import enrich_models
from src.dashboard.catalog import catalog_charts, model_options, model_profile
from src.dashboard.datasets import (
    catalog_data,
    configured_catalog,
    dataset_profile,
    measurement_options,
    merge_snapshot,
    selected_summary,
)
from src.dashboard.performance import register_callbacks as register_performance_callbacks
from src.dashboard.profiles import explorer_units
from src.dashboard.quality_views import overview as quality_overview
from src.dashboard.views import (
    comparison_figure,
    dataset_measurements,
    date_text,
)


def requested_model(search):
    """A permalink identifies one exact catalog checkpoint, never a table position."""
    if not isinstance(search, str):
        return None
    try:
        values = parse_qs(search.lstrip("?"), max_num_fields=32).get("model", [])
    except ValueError:
        return None
    return values[0] if len(values) == 1 and re.fullmatch(r"[0-9a-f]{64}", values[0]) else None


def register_callbacks(app, cache):
    register_performance_callbacks(app)

    @app.callback(
        Output("view", "value"),
        Output("catalog-status", "value"),
        Input("profile-location", "search"),
    )
    def open_linked_model(search):
        return ("catalog", "all") if requested_model(search) else (no_update, no_update)

    @app.callback(
        Output("pipeline-publication-status", "children"),
        Input("snapshot", "data"),
        Input("catalog-snapshot", "data"),
    )
    def publication_status(snapshot, catalog):
        snapshot, catalog = snapshot or {}, catalog or {}
        preview = catalog.get("dataset_previews") or {}
        counts = preview.get("latest_attempt_counts") or {}
        profile_status = (snapshot.get("status") or "unknown").replace("_", " ")
        outcomes = (
            f"Latest discovery attempt: {counts.get('error', 0)} failed, {counts.get('deferred', 0)} deferred. "
            if preview.get("state") == "ready"
            else "Discovery profiling outcomes are unavailable. "
        )
        return (
            f"Latest published evidence — catalog: {date_text(catalog.get('observed_at'))}; "
            f"selected-file profiling: {date_text(snapshot.get('completed_at'))} ({profile_status}); "
            f"discovery profiling: {date_text(preview.get('observed_at'))}. "
            + outcomes
            + "These timestamps describe published evidence, not live job state."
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
        if catalog.get("metadata_backend") != "core":
            catalog["records"] = enrich_models(catalog.get("records", []))
        catalog = configured_catalog(catalog)
        return (
            merge_snapshot(snapshot, catalog),
            catalog,
            message,
            status["revision"],
        )

    @app.callback(Output("model-overview-charts", "children"), Input("catalog-snapshot", "data"))
    def render_model_overview(snapshot):
        return catalog_charts(snapshot or {})

    @app.callback(
        Output("model-profile-select", "options"),
        Output("model-profile-select", "value"),
        Output("model-route-applied", "data"),
        Input("catalog-snapshot", "data"),
        Input("catalog-status", "value"),
        Input("profile-location", "search"),
        State("model-profile-select", "value"),
        State("model-route-applied", "data"),
    )
    def select_model(snapshot, status, search, selected, applied):
        options = model_options(snapshot or {}, status or "all")
        target = requested_model(search)
        if target and target != applied and (snapshot or {}).get("state") == "ready":
            # Linking resets the filter independently. Returning the full option
            # set here also handles either callback finishing first.
            options = model_options(snapshot, "all")
            ids = {option["value"] for option in options}
            return options, target if target in ids else None, target
        ids = {option["value"] for option in options}
        return (
            options,
            selected if selected in ids else options[0]["value"] if options else None,
            no_update,
        )

    @app.callback(
        Output("model-profile-detail", "children"),
        Input("catalog-snapshot", "data"),
        Input("model-profile-select", "value"),
    )
    def render_model_profile(snapshot, selected):
        return model_profile(snapshot or {}, selected)

    @app.callback(
        Output("dataset-filter", "options"),
        Output("dataset-filter", "value"),
        Output("dataset-catalog-count", "children"),
        Input("snapshot", "data"),
        State("dataset-filter", "value"),
    )
    def render_snapshot(snapshot, selected):
        _data, options, note = catalog_data(snapshot or {})
        ids = {option["value"] for option in options}
        return options, selected if selected in ids else "all", note

    @app.callback(Output("dataset-quality-overview", "children"), Input("snapshot", "data"))
    def render_quality_overview(snapshot):
        return quality_overview(snapshot or {})

    @app.callback(
        Output("comparison-chart", "figure"),
        Output("comparison-chart", "style"),
        Input("snapshot", "data"),
        Input("chart-metric", "value"),
    )
    def render_distribution(snapshot, metric):
        figure = comparison_figure(explorer_units(snapshot or {}), metric)
        return figure, {"height": figure.layout.height}

    @app.callback(
        Output("dataset-selected-summary", "children"),
        Output("dataset-profile", "children"),
        Output("profile-choice", "options"),
        Output("profile-choice", "value"),
        Input("snapshot", "data"),
        Input("dataset-filter", "value"),
        State("profile-choice", "value"),
    )
    def select_dataset(snapshot, selected, previous):
        snapshot = snapshot or {}
        options = measurement_options(snapshot, selected)
        ids = {option["value"] for option in options}
        choice = previous if previous in ids else options[0]["value"] if options else None
        return (
            selected_summary(snapshot, selected),
            dataset_profile(snapshot, selected),
            options,
            choice,
        )

    @app.callback(
        Output("profile-details", "children"),
        Input("snapshot", "data"),
        Input("profile-choice", "value"),
    )
    def render_profile(snapshot, choice):
        return dataset_measurements(snapshot or {}, choice)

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
