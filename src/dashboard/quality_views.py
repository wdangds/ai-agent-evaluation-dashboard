"""Visual summaries of existing profiling evidence; no scans or database reads."""

from collections import Counter
from textwrap import wrap

import plotly.graph_objects as go
from dash import dcc, html

from src.dashboard.collections import publisher_collections, representatives
from src.dashboard.components import figure, stat_strip
from src.dashboard.profiles import explorer_units, profile_facts
from src.datasets.measurements import (
    AUDIT_CHECK_LABELS,
    AUDIT_STATES,
    MEASUREMENTS,
    audit_checks,
    audit_finding_groups,
    measurement_availability,
)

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
    labels = {
        "complete": "Scope completed",
        "partial": "Scope partly completed",
        "not_measured": "Not measured",
    }
    audits = [row.get("quality_audit") or {} for row in rows]
    scopes = [("Latest audit", audits)]
    if any(audit.get("prior_audit") for audit in audits):
        scopes.append(("Earlier scopes", [audit.get("prior_audit") or {} for audit in audits]))
    counts = [
        Counter(labels.get(audit.get("audit_status"), "Not measured") for audit in values)
        for _, values in scopes
    ]
    result = figure("Audit coverage · completion is not a quality pass", "Datasets", "")
    for name, color in (
        ("Scope completed", "#147d92"),
        ("Scope partly completed", "#d99b28"),
        ("Not measured", "#adb5bd"),
    ):
        result.add_bar(
            name=name,
            x=[count[name] for count in counts],
            y=[scope for scope, _ in scopes],
            orientation="h",
            marker_color=color,
            text=[count[name] for count in counts],
            textposition="auto",
            customdata=[
                "Coverage under the latest audit method"
                if scope == "Latest audit"
                else "Best earlier recorded scope; method and file scope may differ"
                for scope, _ in scopes
            ],
            hovertemplate="%{y}<br>%{x:,} datasets<br>%{customdata}<extra>%{fullData.name}</extra>",
        )
    result.update_layout(
        barmode="stack",
        height=320 if len(scopes) > 1 else 260,
        margin=dict(l=100, r=15, t=50, b=90),
        legend=dict(orientation="h", y=-0.45),
        meta={"datasets": len(rows), "scope_statuses": [dict(count) for count in counts]},
    )
    return result


AUDIT_COLORS = {
    "checked": "#147d92",
    "partial": "#d99b28",
    "unavailable": "#8676a5",
    "not_applicable": "#c6dce5",
    "not_measured": "#adb5bd",
}
FINDING_COLORS = {
    "Data findings": "#d99b28",
    "Repeated records": "#3b82a0",
    "Unsupported checks": "#8676a5",
    "Resource limits": "#adb5bd",
}


def applicability_figure(rows):
    result = figure("Check applicability & coverage", "Datasets", "")
    counts = {key: Counter() for key in AUDIT_CHECK_LABELS}
    for row in rows:
        for key, check in audit_checks(row.get("quality_audit") or {}).items():
            counts[key][check["status"]] += 1
    for status, name in AUDIT_STATES.items():
        result.add_bar(
            name=name,
            x=[counts[key][status] for key in AUDIT_CHECK_LABELS],
            y=list(AUDIT_CHECK_LABELS.values()),
            orientation="h",
            marker_color=AUDIT_COLORS[status],
            hovertemplate="%{y}<br>%{x:,} datasets<extra>%{fullData.name}</extra>",
        )
    result.update_layout(
        barmode="stack",
        height=360,
        margin=dict(l=145, r=15, t=50, b=110),
        legend=dict(orientation="h", y=-0.3),
        yaxis_autorange="reversed",
    )
    return result


def findings_overview(rows):
    result = figure(
        "Findings & limitations · categories can overlap", "Datasets with recorded occurrences", ""
    )
    counts = Counter()
    audited = 0
    for row in rows:
        audit = row.get("quality_audit") or {}
        groups = audit_finding_groups(audit)
        if audit.get("audited_files", 0):
            audited += 1
            counts.update(name for name, values in groups.items() if values)
        if (
            any(
                "limit" in reason or "budget" in reason
                for reason in audit.get("unavailable_reasons", {})
            )
            and not groups["Resource limits"]
        ):
            counts["Resource limits"] += 1
    for name, color in FINDING_COLORS.items():
        result.add_bar(
            x=[counts[name]],
            y=[name],
            marker_color=color,
            orientation="h",
            showlegend=False,
            hovertemplate="%{y}<br>%{x:,} datasets<extra></extra>",
        )
    if not audited:
        result.add_annotation(
            text="Data findings unavailable until files are audited", showarrow=False
        )
    result.update_layout(
        height=330, margin=dict(l=150, r=15, t=55, b=65), yaxis_autorange="reversed"
    )
    return result


def check_details(audit):
    from src.dashboard.views import table

    checks = list(audit_checks(audit).values())
    reasons = audit.get("unavailable_reasons") or {}
    return html.Details(
        [
            html.Summary("Check applicability and inspected-row counts"),
            table(
                ["Check", "Coverage", "Eligible rows", "Checked rows", "Rows with findings"],
                [
                    [
                        check["label"],
                        AUDIT_STATES[check["status"]],
                        *[
                            "N/A" if check[key] is None else f"{check[key]:,}"
                            for key in ("eligible_rows", "checked_rows", "finding_rows")
                        ],
                    ]
                    for check in checks
                ],
            ),
            html.P(
                "Unfinished files: "
                + "; ".join(
                    f"{reason.replace('_', ' ')} ({count:,} files)"
                    for reason, count in reasons.items()
                )
            )
            if reasons
            else None,
            html.Small(
                "Counts cover inspected files only. Checked can include findings. Older reports may lack check denominators; these stay unavailable. Non-tool references do not require tool-call validation."
            ),
        ]
    )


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
            html.Div(
                [chart(findings_overview(rows)), chart(applicability_figure(rows))],
                className="quality-chart-grid",
            ),
            html.Details(
                [
                    html.Summary("Scope & interpretation"),
                    html.P(
                        "One evidence-preferred version per dataset. Measurement bars count file "
                        "profiles; audit bars count datasets. Samples and full scans retain their "
                        "recorded scope. A completed audit does not establish correct answers or "
                        "independent examples. Unsupported checks describe limitations, not defective data. "
                        "Not applicable refers only to scanned rows; unknown applicability stays unavailable. "
                        "Missing values are not zero."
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
    items = [
        (group, key, value)
        for group, values in audit_finding_groups(audit).items()
        for key, value in values.items()
    ]
    items = sorted(items, key=lambda item: (-item[2], item[1]))[:8]
    result = figure("Findings & limitations · up to 8 largest counts", "Recorded occurrences", "")
    if items:
        result.add_bar(
            x=[count for _, _, count in items],
            y=["<br>".join(wrap(key.replace("_", " "), 25)) for _, key, _ in items],
            customdata=[[group, key.replace("_", " ")] for group, key, _ in items],
            orientation="h",
            marker_color=[FINDING_COLORS[group] for group, _, _ in items],
            hovertemplate="%{customdata[0]}<br>%{customdata[1]}<br>%{x:,} occurrences<extra></extra>",
        )
    else:
        result.add_annotation(
            text="No findings recorded in the inspected scope"
            if audit.get("audited_files", 0)
            else "Findings unavailable until files are audited",
            showarrow=False,
        )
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
        prior = audit.get("prior_audit")
        coverage_badges = [
            "Latest audit: " + audit.get("audit_status", "not measured").replace("_", " ")
        ]
        if prior:
            coverage_badges.append(
                "Earlier scope: "
                + prior["audit_status"].replace("_", " ")
                + f" · {prior['audited_files']:,}/{prior['manifest_files']:,} files"
                + " · "
                + (prior.get("observed_at") or prior["run_id"])[:10]
                + " · method may differ"
            )
        contents.extend(
            [
                badges(coverage_badges),
                html.Div(
                    [chart(file_coverage(audit)), chart(findings_figure(audit))],
                    className="quality-chart-grid",
                ),
                check_details(audit),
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
                    "Data findings, repeated records, unsupported checks and resource limits are separate. "
                    "Occurrences can overlap and do not count wrong answers. Overlap does not prove leakage.",
                    className="evidence-caption",
                ),
            ]
        )
    else:
        contents.append(badges(["Audit coverage: not published for this version"]))
    return html.Div(contents, className="quality-visuals")
