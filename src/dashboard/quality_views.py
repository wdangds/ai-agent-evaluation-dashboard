"""Visual summaries of existing profiling evidence; no scans or database reads."""

from collections import Counter
from textwrap import wrap

import plotly.graph_objects as go
from dash import dcc, html

from src.dashboard.collections import publisher_collections, representatives
from src.dashboard.components import figure, stat_strip
from src.dashboard.profiles import explorer_units, profile_facts
from src.datasets.measurements import MEASUREMENTS, measurement_availability

COLORS = {"Measured": "#147d92", "Unavailable": "#adb5bd"}
REASONS = {
    "access_restriction": "Access restricted",
    "unsupported_source": "Unsupported source",
    "unsupported_input": "Input not recognized",
    "resource_limit": "Resource limit",
    "scan_failure": "Parsing / encoding failure",
    "source_error": "Source request failed",
    "source_unavailable": "Source unavailable",
    "pending_review": "Review pending",
    "not_applicable": "Outside task scope",
    "no_observations": "No observed rows",
    "token_measurement_skipped": "Token measurement skipped",
    "not_measured": "Not recorded",
}


def chart(value):
    return dcc.Graph(figure=value, config={"displayModeBar": False, "responsive": True})


def badges(values):
    return html.Div(
        [html.Span(value, className="evidence-badge") for value in values if value],
        className="evidence-badges",
    )


def availability_figure(units):
    result = figure("Measurement availability", "Profiles", "")
    counts = {}
    for unit in units:
        for key, item in measurement_availability(unit).items():
            state = (
                "Measured"
                if item["available"]
                else REASONS.get(item["category"], item["category"].replace("_", " ").capitalize())
            )
            counts.setdefault(state, Counter())[key] += 1
    for state in ("Measured", "Unavailable"):
        measured = counts.get("Measured", Counter())
        values = [
            measured[key] if state == "Measured" else len(units) - measured[key]
            for key in MEASUREMENTS
        ]
        reasons = [
            "<br>".join(
                f"{name}: {items[key]:,}"
                for name, items in sorted(counts.items())
                if name != "Measured" and items[key]
            )
            if state == "Unavailable"
            else "Recorded measurements"
            for key in MEASUREMENTS
        ]
        result.add_bar(
            name=state,
            x=values,
            y=list(MEASUREMENTS.values()),
            orientation="h",
            marker_color=COLORS.get(state),
            text=values,
            textposition="auto",
            customdata=reasons,
            hovertemplate="%{y}<br>%{x:,} profiles<br>%{customdata}<extra>%{fullData.name}</extra>",
        )
    result.update_layout(
        barmode="stack",
        height=340,
        margin=dict(l=145, r=15, t=50, b=100),
        legend=dict(orientation="h", y=-0.45),
        meta={"profiles": len(units)},
    )
    if not units:
        result.add_annotation(text="No profiling evidence published", showarrow=False)
    return result


def audit_figure(rows):
    labels = {"complete": "Complete", "partial": "Partial", "unmeasured": "Not measured"}
    counts = Counter(
        labels.get((row.get("quality_audit") or {}).get("audit_status"), "Not measured")
        for row in rows
    )
    result = figure("Dataset quality audit coverage", "Datasets", "")
    for name, color in (
        ("Complete", "#147d92"),
        ("Partial", "#d99b28"),
        ("Not measured", "#adb5bd"),
    ):
        result.add_bar(
            name=name,
            x=[counts[name]],
            y=["Quality audit"],
            orientation="h",
            marker_color=color,
            text=[counts[name]],
            textposition="auto",
            hovertemplate="%{x:,} datasets<extra>%{fullData.name}</extra>",
        )
    result.update_layout(
        barmode="stack",
        height=260,
        margin=dict(l=100, r=15, t=50, b=90),
        legend=dict(orientation="h", y=-0.45),
        meta={"datasets": len(rows)},
    )
    return result


def overview(snapshot, *, rows=None, units=None):
    rows = (
        rows
        if rows is not None
        else [row for group in publisher_collections(snapshot) for row in representatives(group)]
    )
    units = units if units is not None else explorer_units(snapshot)
    return html.Div(
        [
            html.Div(
                [chart(availability_figure(units)), chart(audit_figure(rows))],
                className="quality-chart-grid",
            ),
            html.Details(
                [
                    html.Summary("Scope & interpretation"),
                    html.P(
                        "One evidence-preferred version per dataset. Measurement bars count file "
                        "profiles; audit bars count datasets. Samples and full scans retain their "
                        "recorded scope. A completed audit does not establish correct answers or "
                        "independent examples. Missing values are not zero."
                    ),
                ],
                className="evidence-notes",
            ),
        ]
    )


def measurements_figure(snapshot, units):
    result = figure("Recorded measurements", "", "")
    values, text, hover, labels = [], [], [], []
    for index, unit in enumerate(units):
        facts = profile_facts(snapshot, unit)
        available = measurement_availability(unit)
        raw = [
            facts["rows"],
            (facts["distributions"].get("initial_input_tokens") or {}).get("p95"),
            100 * facts["duplicate_inputs"] / facts["eligible_inputs"]
            if facts["duplicate_inputs"] is not None and facts["eligible_inputs"]
            else None,
        ]
        category = str(unit.get("spec", {}).get("category") or f"Profile {index + 1}")
        labels.append("<br>".join(wrap(category.replace("_", " "), 24)))
        values.append([int(available[key]["available"]) for key in MEASUREMENTS])
        text.append(
            [
                f"{value:,.1f}%"
                if i == 2 and value is not None
                else f"{value:,.1f}".rstrip("0").rstrip(".")
                if value is not None
                else "N/A"
                for i, value in enumerate(raw)
            ]
        )
        scope = str(facts["scope"] or "Scope not recorded").replace("_", " ")
        hover.append(
            [
                scope + "<br>" + ("Measured" if item["available"] else item["explanation"])
                for item in available.values()
            ]
        )
    if units:
        result.add_trace(
            go.Heatmap(
                x=list(MEASUREMENTS.values()),
                y=labels,
                z=values,
                text=text,
                texttemplate="%{text}",
                customdata=hover,
                zmin=0,
                zmax=1,
                colorscale=[[0, "#e9ecef"], [0.499, "#e9ecef"], [0.5, "#9dd8dc"], [1, "#9dd8dc"]],
                showscale=False,
                xgap=5,
                ygap=5,
                hovertemplate="%{y} · %{x}<br>%{text}<br>%{customdata}<extra></extra>",
            )
        )
    else:
        result.add_annotation(text="Measurements not published", showarrow=False)
    result.update_layout(
        height=max(220, 125 + 50 * len(units)), margin=dict(l=165, r=15, t=50, b=65)
    )
    return result


def file_coverage(audit):
    scanned, total = audit.get("audited_files"), audit.get("manifest_files")
    result = figure("Files inspected by the quality audit", "Files", "")
    if scanned is not None and total is not None:
        for name, count, color in (
            ("Audited", scanned, "#147d92"),
            ("Not audited", max(0, total - scanned), "#adb5bd"),
        ):
            result.add_bar(
                name=name,
                x=[count],
                y=["Recorded manifest"],
                orientation="h",
                marker_color=color,
                text=[f"{name}: {count:,}"],
                textposition="auto",
                hovertemplate="%{x:,} files<extra>%{fullData.name}</extra>",
            )
    else:
        result.add_annotation(text="File coverage not measured", showarrow=False)
    result.update_layout(
        barmode="stack",
        height=230,
        margin=dict(l=135, r=15, t=50, b=65),
        showlegend=False,
        xaxis=dict(title="Files", tickformat=",d", dtick=1 if (total or 0) <= 10 else None),
    )
    return result


def findings_figure(audit):
    items = sorted((audit.get("issues") or {}).items(), key=lambda p: (-p[1], p[0]))[:8]
    result = figure("Quality findings · up to 8 largest counts", "Recorded occurrences", "")
    if items:
        result.add_bar(
            x=[count for _, count in items],
            y=["<br>".join(wrap(key.replace("_", " "), 25)) for key, _ in items],
            customdata=[key.replace("_", " ") for key, _ in items],
            orientation="h",
            marker_color="#d99b28",
            hovertemplate="%{customdata}<br>%{x:,}<extra></extra>",
        )
    else:
        result.add_annotation(text="No findings recorded in the audited scope", showarrow=False)
    result.update_layout(
        height=max(230, 100 + 35 * len(items)),
        margin=dict(l=170, r=20, t=50, b=65),
        yaxis_autorange="reversed",
    )
    return result


def profile_visuals(snapshot, row, units):
    audit = row.get("quality_audit") or {}
    contents = [chart(measurements_figure(snapshot, units))]
    if audit:
        contents.extend(
            [
                badges(
                    [
                        "Quality audit: "
                        + audit.get("audit_status", "not measured").replace("_", " ")
                    ]
                ),
                html.Div(
                    [chart(file_coverage(audit)), chart(findings_figure(audit))],
                    className="quality-chart-grid",
                ),
                stat_strip(
                    [
                        (
                            "Versions with identical files",
                            audit.get("byte_mirror_counterpart_versions"),
                        ),
                        (
                            "Versions with exact input matches",
                            audit.get("exact_counterpart_versions"),
                        ),
                        (
                            "Versions with near input matches",
                            audit.get("near_counterpart_versions"),
                        ),
                    ]
                ),
                html.Small(
                    "Match groups can overlap. Findings can include unsupported formats; "
                    "they are not counts of wrong answers. Overlap does not prove leakage.",
                    className="evidence-caption",
                ),
            ]
        )
    else:
        contents.append(badges(["Quality audit: not published for this version"]))
    return html.Div(contents, className="quality-visuals")
