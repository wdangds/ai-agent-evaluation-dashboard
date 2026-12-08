"""Model metadata and evaluation coverage; no execution or discovery-history panels."""

import json
import math
from collections import Counter
from functools import lru_cache

from dash import dcc, html

from src.config import PROJECT_ROOT
from src.dashboard.analytics import build_analysis, top_counts
from src.dashboard.components import pie_distribution
from src.dashboard.names import names_for
from src.dashboard.performance import profile_performance
from src.dashboard.views import date_text, empty_state, source_link

STATUS = {
    "evaluated": "Evaluated",
    "partially_evaluated": "Partially evaluated",
    "not_evaluated": "Not evaluated",
    "unknown": "Evidence unavailable",
}


def parameters(value):
    if not value:
        return "N/A"
    for scale, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if value >= scale:
            return f"{value / scale:.3g}{suffix}"
    return str(value)


@lru_cache(maxsize=1)
def parameter_bands():
    return json.loads((PROJECT_ROOT / "config/evaluation_policy.json").read_text())["pilot"][
        "model_size_strata_parameters"
    ]


def parameter_distribution(rows):
    bands = parameter_bands()
    labels = [
        f"<{band['max_exclusive'] / 1e9:g}B"
        if index == 0
        else f"{band['min_inclusive'] / 1e9:g}–{'<' if 'max_exclusive' in band else ''}{band.get('max_exclusive', band.get('max_inclusive')) / 1e9:g}B"
        for index, band in enumerate(bands)
    ]
    upper = bands[-1]["max_inclusive"]
    larger = f">{upper / 1e9:g}B"
    counts = Counter()
    for row in rows:
        value = row.get("parameter_count_reported")
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value <= 0
        ):
            counts["N/A"] += 1
            continue
        for index, (label, band) in enumerate(zip(labels, bands, strict=True)):
            if (index == 0 or value >= band["min_inclusive"]) and (
                value < band["max_exclusive"]
                if "max_exclusive" in band
                else value <= band["max_inclusive"]
            ):
                counts[label] += 1
                break
        else:
            counts[larger] += 1
    return [(label, counts[label]) for label in [*labels, larger, "N/A"]]


def model_options(snapshot, status="all"):
    """Use immutable values and readable labels; scored checkpoints appear first."""
    names = names_for(snapshot)
    rows = [
        row
        for row in snapshot.get("records", [])
        if row["kind"] == "model" and (status == "all" or row.get("evaluation_status") == status)
    ]
    return [
        {
            "label": names.artifact("model", row["repository"], row["revision"]),
            "value": row["entry_id"],
        }
        for row in sorted(
            rows,
            key=lambda row: (
                not bool(row.get("completed_counterparts")),
                names.artifact("model", row["repository"], row["revision"]).casefold(),
                row["entry_id"],
            ),
        )
    ]


def model_profile(snapshot, selected):
    row = next(
        (
            item
            for item in snapshot.get("records", [])
            if item["kind"] == "model" and item["entry_id"] == selected
        ),
        None,
    )
    if row is None:
        return empty_state("Select a model", "Choose a checkpoint to see its dataset performance.")
    name = names_for(snapshot).artifact("model", row["repository"], row["revision"])
    return html.Article(
        [
            html.H3(name),
            model_summary(snapshot, row),
            html.Div(
                [
                    html.Span(value, className="evidence-badge")
                    for value in (
                        row.get("family_group") or "Family not established",
                        parameters(row.get("parameter_count_reported")) + " parameters",
                        STATUS.get(row.get("evaluation_status"), "Evidence unavailable"),
                    )
                ],
                className="evidence-badges",
            ),
            html.Details(
                [
                    html.Summary("Source & exact model revision"),
                    source_link(
                        row.get("source_url")
                        or f"https://huggingface.co/{row['repository']}/tree/{row['revision']}",
                        row["repository"],
                    ),
                    html.P(["Revision: ", html.Code(row["revision"])]),
                ],
                open=True,
            ),
            profile_performance(snapshot, "model", {(row["repository"], row["revision"])}),
        ],
        className="panel",
    )


def model_summary(snapshot, row):
    """One compact metadata row for the selected exact checkpoint."""
    evidence = next(
        (
            result
            for result in build_analysis(snapshot)["models"]
            if result["identity"] == (row["repository"], row["revision"])
        ),
        {},
    )
    completed = (
        evidence.get("completed_datasets", 0)
        if snapshot.get("evaluation_evidence_state") == "ready"
        else None
    )
    license_value = row.get("license_reported") or (row.get("license_evidence") or {}).get(
        "license"
    )
    fields = [
        ("Model Name", names_for(snapshot).artifact("model", row["repository"], row["revision"])),
        (
            "Repository",
            source_link(
                row.get("source_url")
                or f"https://huggingface.co/{row['repository']}/tree/{row['revision']}",
                row["repository"],
            ),
        ),
        ("Completed Datasets", completed if completed is not None else "N/A"),
        ("Model Family", row.get("family_group") or "N/A"),
        ("Parameters", parameters(row.get("parameter_count_reported"))),
        ("Last Observed", date_text(row["last_seen_at"]) if row.get("last_seen_at") else "N/A"),
        (
            "License",
            ", ".join(license_value) if isinstance(license_value, list) else license_value or "N/A",
        ),
    ]
    return html.Div(
        html.Table(
            [
                html.Thead(html.Tr([html.Th(label, scope="col") for label, _ in fields])),
                html.Tbody(html.Tr([html.Td(value) for _, value in fields])),
            ],
            id="model-profile-summary",
        ),
        className="table-scroll",
    )


def catalog_charts(snapshot):
    """Catalog-wide metadata overview, independent of the coverage filter."""
    if snapshot.get("state") != "ready":
        return None
    candidates = [r for r in snapshot.get("records", []) if r["kind"] == "model"]
    families = top_counts([r.get("family_group") for r in candidates], limit=6)
    sizes = parameter_distribution(candidates)
    licenses = top_counts(
        [
            (
                ", ".join(r["license_reported"])
                if isinstance(r.get("license_reported"), list)
                else r.get("license_reported")
            )
            for r in candidates
        ],
        limit=6,
    )
    return html.Div(
        [
            html.Div(
                [
                    dcc.Graph(
                        figure=pie_distribution(families, "Model families"),
                        config={"displayModeBar": False},
                    ),
                    dcc.Graph(
                        figure=pie_distribution(sizes, "Parameter sizes"),
                        config={"displayModeBar": False},
                    ),
                    dcc.Graph(
                        figure=pie_distribution(licenses, "Model licenses"),
                        config={"displayModeBar": False},
                    ),
                ],
                className="catalog-charts",
            ),
            html.Small(
                "Charts count model versions. N/A means no usable metadata. Smaller family/license groups are combined as Other.",
                className="evidence-caption",
            ),
        ]
    )
