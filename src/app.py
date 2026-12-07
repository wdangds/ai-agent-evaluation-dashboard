"""Dash application factory and deployment entry point; no database work at import time."""

import argparse
import os
from pathlib import Path

import dash_bootstrap_components as dbc
from dash import Dash

from src.dashboard.cache import SnapshotCache
from src.dashboard.callbacks import register_callbacks
from src.dashboard.pages import layout
from src.dashboard.repository import DashboardRepository

# Customize the website theme here, then restart the app.
# Examples: dbc.themes.FLATLY, dbc.themes.LUX, dbc.themes.DARKLY.
# You can also replace this value with a Bootstrap 5 stylesheet URL.
DASHBOARD_THEME = dbc.themes.MORPH


def create_app(*, engine=None, local_compose=False, hosted=False):
    app = Dash(
        __name__,
        assets_folder=str(Path(__file__).parent / "assets"),
        external_stylesheets=[DASHBOARD_THEME],
    )
    app.title = "AI Agent Evaluation Dashboard"
    app.layout = layout

    repository = DashboardRepository(engine, local_compose, hosted)
    cache = SnapshotCache(
        repository.snapshot,
        version_loader=repository.version,
        ttl=int(os.getenv("DASHBOARD_CACHE_SECONDS", "3600")),
        path=os.getenv("DASHBOARD_CACHE_PATH", ".cache/dashboard/snapshot.json")
        if hosted and engine is None
        else None,
        seed=Path(__file__).parents[1] / "data/sample/dashboard_snapshot.json.gz"
        if hosted and engine is None
        else None,
    )
    register_callbacks(app, cache)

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
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--local-compose", action="store_true")
    target.add_argument("--hosted", action="store_true")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8050)))
    args = parser.parse_args()
    if args.local_compose or args.hosted:
        app = create_app(local_compose=args.local_compose, hosted=args.hosted)
    app.run(host=args.host, port=args.port, debug=False)
