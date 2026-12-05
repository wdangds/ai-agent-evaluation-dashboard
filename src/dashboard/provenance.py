"""Expandable exact identities, kept separate from readable summary labels."""

from dash import html

from src.dashboard.views import table


def run_details(rows):
    if not rows:
        return None
    return html.Details(
        [
            html.Summary("Exact run identities & revisions"),
            table(
                [
                    "Model",
                    "Model revision",
                    "Dataset",
                    "Dataset revision",
                    "Frozen sample",
                    "Protocol",
                    "Imported collection",
                ],
                [
                    [
                        r["model_id"],
                        html.Code(r["model_revision"]),
                        r["dataset_id"],
                        html.Code(r["dataset_revision"]),
                        html.Code(r["freeze_id"]),
                        html.Code(r.get("protocol_id") or "Unknown"),
                        html.Code(r.get("collection_id") or "Unknown"),
                    ]
                    for r in rows
                ],
            ),
        ]
    )
