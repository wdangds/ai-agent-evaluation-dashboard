"""Public WSGI entry point for Render: gunicorn app:server.

The Dash application and assets stay in src; both import paths share one app.
"""

from src.app import app as app
from src.app import server as server
