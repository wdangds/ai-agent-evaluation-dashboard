"""Presentation components built from stored measurements, never invented scores."""

from bisect import bisect_right
from datetime import UTC, datetime
from math import floor, log10
from urllib.parse import urlparse

import plotly.graph_objects as go
from dash import html

from src.dashboard.data import PURPOSES
from src.dashboard.profiles import (
    DISTRIBUTIONS,
    REASONS,
    TYPE_LABELS,
    duplicate_denominator,
    explorer_units,
    find_profile,
    profile_facts,
    profile_name,
)

LABELS = {
    "validated": "Structure validated",
    "needs_review": "Needs review",
    "completed": "Completed",
    "completed_with_findings": "Completed with findings",
    "failed": "Failed",
    "metadata_only": "Metadata only",
    "ready": "Source ready",
    "error": "Error",
    "full_profiled": "Full scan · schema unverified",
    "full_profiled_with_findings": "Full scan · parse findings",
    "sample_profiled": "Sample only · unverified",
    "schema_preview": "File metadata only",
    "deferred": "Profiling deferred",
    "existing_full_profile": "Previously profiled",
}


def label(value):
    return LABELS.get(value, str(value or "Unknown").replace("_", " ").capitalize())


def number(value, decimals=0):
    return "—" if value is None else f"{value:,.{decimals}f}"


def count_text(value, noun):
    return f"{number(value)} {noun}{'' if value == 1 else 's'}"


def date_text(value):
    if not value:
        return "Unknown"
    try:
        return datetime.fromisoformat(value).astimezone(UTC).strftime("%d %b %Y · %H:%M UTC")
    except ValueError:
        return "Unknown"


def source_link(url, text):
    if isinstance(url, str) and urlparse(url).scheme == "https" and urlparse(url).netloc:
        return html.A(text, href=url, target="_blank", rel="noopener noreferrer")
    return html.Span("Source link unavailable", className="muted")


def table(headers, rows, *, class_name=""):
    return html.Div(
        html.Table(
            [
                html.Thead(html.Tr([html.Th(value, scope="col") for value in headers])),
                html.Tbody([html.Tr([html.Td(value) for value in row]) for row in rows]),
            ],
            className=class_name,
        ),
        className="table-scroll",
    )


def empty_state(title, text):
    return html.Div([html.H3(title), html.P(text)], className="empty-state")


def comparison_value(unit, metric):
    metrics = unit["metrics"]
    if metric == "tokens":
        return metrics.get("distributions", {}).get("initial_input_tokens", {}).get("p95")
    if metric == "duplicates":
        numerator, denominator = (
            metrics.get("duplicate_initial_input_rows"),
            duplicate_denominator(unit),
        )
        return numerator / denominator * 100 if numerator is not None and denominator else None
    return metrics.get("rows_seen")


def comparison_figure(units, metric):
    """Show measured distributions, retaining distinct measurement scopes.

    Callers supply one evidence-preferred version per repository. File profiles
    remain separate observations: quantiles and duplicate rates are never pooled.
    """
    measured = [
        (unit, value) for unit in units if (value := comparison_value(unit, metric)) is not None
    ]
    figure = go.Figure()
    if not measured:
        figure.add_annotation(
            text="Available profiles did not measure this metric", showarrow=False
        )
    elif metric == "rows":
        scopes = {}
        for unit, value in measured:
            scope = unit.get("coverage") or "Scope not recorded"
            if scope == "complete_selected_file":
                scope = "Selected complete files"
            scopes.setdefault(scope, []).append((value, profile_name(unit)))
        for index, (scope, observations) in enumerate(sorted(scopes.items())):
            observations.sort()
            total = len(observations)
            values = [value for value, _ in observations]
            ranks = [bisect_right(values, value) for value in values]
            positive = [
                (value, name, rank)
                for (value, name), rank in zip(observations, ranks, strict=True)
                if value > 0
            ]
            if not positive:
                continue
            figure.add_scatter(
                name=scope,
                x=[value for value, _, _ in positive],
                y=[100 * rank / total for _, _, rank in positive],
                customdata=[[name, rank, total] for _, name, rank in positive],
                mode="lines+markers",
                line={
                    "shape": "hv",
                    "color": ["#2563eb", "#0d9488", "#ea580c", "#7c3aed"][index % 4],
                },
                marker={"size": 5},
                hovertemplate=(
                    "%{customdata[0]}<br>%{x:,} rows scanned"
                    "<br>%{customdata[1]:,} of %{customdata[2]:,} profiles at or below this value"
                    "<extra>%{fullData.name}</extra>"
                ),
            )
        zero_count = sum(value == 0 for _, value in measured)
        if zero_count:
            figure.add_annotation(
                text=f"Zero-row profiles: {zero_count:,} · included in percentages; omitted from the log axis.",
                x=0,
                y=1.08,
                xref="paper",
                yref="paper",
                xanchor="left",
                showarrow=False,
            )
        if not figure.data:
            figure.add_annotation(
                text="No positive row counts to plot on a log scale", showarrow=False
            )
    else:
        if metric == "duplicates":
            ranges = ["0%", ">0–<5%"] + [f"{i}–<{i + 5}%" for i in range(5, 95, 5)]
            ranges.append("95–100%")

            def bucket(value):
                return 0 if value == 0 else min(20, int(value // 5) + 1)

        else:
            highest = max(0, floor(log10(max(value for _, value in measured) or 1)))
            ranges = ["0", ">0–<10"] + [
                f"{10**i:,}–<{10 ** (i + 1):,}" for i in range(1, highest + 1)
            ]

            def bucket(value):
                return 0 if value == 0 else max(0, floor(log10(value))) + 1

        scopes = {}
        for unit, value in measured:
            scope = unit.get("coverage") or "Scope not recorded"
            if scope == "complete_selected_file":
                scope = "Selected complete files"
            counts = scopes.setdefault(scope, [0] * len(ranges))
            counts[bucket(value)] += 1
        for index, (scope, counts) in enumerate(sorted(scopes.items())):
            figure.add_trace(
                go.Bar(
                    name=scope,
                    x=ranges,
                    y=counts,
                    marker_color=["#222", "#666", "#999", "#ccc"][index % 4],
                    hovertemplate="%{x}<br>%{y:,} profiles<extra>%{fullData.name}</extra>",
                )
            )
    titles = {
        "rows": "Rows scanned per profile · log scale",
        "tokens": "Initial-input tokens per profile · p95 · ranges grow by powers of ten",
        "duplicates": "Repeated initial inputs / eligible inputs per profile (%)",
    }
    explanations = {
        "rows": "The cumulative curve shows the share of measured profiles at or below each row count within each scan scope. Scanned rows describe the profiled files or sample, not necessarily the entire upstream dataset.",
        "tokens": "Each observation is a profile’s p95 input length, not pooled token lengths. Tokenizers may differ.",
        "duplicates": "Each observation is a within-profile repeated-input rate. Profiles with no eligible inputs are excluded.",
    }
    repositories = {unit.get("member_repository", unit["canonical_id"]) for unit in units}
    measured_repositories = {
        unit.get("member_repository", unit["canonical_id"]) for unit, _ in measured
    }
    figure.update_layout(
        meta={
            "profiles": len(units),
            "datasets": len(repositories),
            "measured_profiles": len(measured),
            "measured_datasets": len(measured_repositories),
            "missing_profiles": len(units) - len(measured),
            "description": (
                f"All {len(repositories):,} datasets · {len(units):,} profiles. "
                f"Measured: {len(measured):,} profiles across {len(measured_repositories):,} datasets; "
                f"not measured: {len(units) - len(measured):,} profiles. "
                + explanations.get(metric, explanations["rows"])
            ),
        }
    )
    figure.update_layout(
        template="none",
        font={"family": "system-ui, sans-serif", "size": 13},
        height=480,
        margin=dict(l=55, r=25, t=45 if metric == "rows" else 20, b=120),
        xaxis=dict(
            title=titles.get(metric, titles["rows"]),
            type="log" if metric == "rows" else "category",
            tickangle=0 if metric == "rows" else -25,
            rangemode="normal",
            tickformat=",~s" if metric == "rows" else None,
        ),
        yaxis=dict(
            title="Profiles at or below row count (%)"
            if metric == "rows"
            else "Number of profiles",
            rangemode="tozero",
            range=[0, 105] if metric == "rows" else None,
            dtick=None if metric == "rows" else 1 if len(measured) < 10 else None,
        ),
        barmode="stack",
        bargap=0.15,
        legend=dict(orientation="h", y=-0.35, x=0),
    )
    return figure


def dataset_measurements(snapshot, selected):
    """All file measurements for one exact dataset, without pooling their metrics."""
    if not selected:
        return empty_state(
            "Choose a dataset", "Select a publisher or dataset above to inspect measurements."
        )
    units = explorer_units(snapshot, selected)
    if not units:
        return empty_state(
            "Measurements unavailable",
            "No profile measurements are available for this dataset version.",
        )
    if len(units) == 1:
        return profile_details(snapshot, units[0]["unit_key"])
    return html.Div(
        [
            html.Details(
                [
                    html.Summary(unit["spec"].get("category", unit["unit_key"]).replace("_", " ")),
                    profile_details(snapshot, unit["unit_key"]),
                ],
                open=index == 0,
            )
            for index, unit in enumerate(units)
        ]
    )


def profile_details(snapshot, unit_key):
    unit = find_profile(snapshot, unit_key)
    if unit is None:
        return empty_state(
            "Select a profile", "Choose a profile to inspect its measurements and provenance."
        )
    facts = profile_facts(snapshot, unit)
    distributions = facts["distributions"]
    keys = list(DISTRIBUTIONS) + sorted(set(distributions) - set(DISTRIBUTIONS))
    findings = [
        ["Rows scanned", number(facts["rows"])],
        ["Object rows", number(facts["object_rows"])],
        ["Structurally valid rows", number(facts["valid_rows"])],
        ["Invalid rows", number(facts["invalid_rows"])],
        ["Parse errors", number(facts["parse_errors"])],
        ["Non-object values", number(facts["non_object_rows"])],
        [
            "Repeated initial inputs / eligible inputs",
            f"{number(facts['duplicate_inputs'])} / {number(facts['eligible_inputs'])}",
        ],
        ["Repeated records", number(facts["duplicate_records"])],
    ]
    findings.extend([label(key), number(value)] for key, value in (facts["issues"] or {}).items())
    audit = facts.get("quality_audit")
    if audit:
        counts = audit.get("counts", {})
        findings.extend(
            [
                [
                    "Dataset quality checks",
                    f"{audit['audit_status'].replace('_', ' ')} · {audit['audited_files']} / {audit['manifest_files']} files",
                ],
                [
                    "Audit rows / recognized requests",
                    f"{number(counts.get('rows'))} / {number(counts.get('recognized_request_rows'))}",
                ],
                [
                    "Rows with tool schemas inspected",
                    number(counts.get("tool_schema_checked_rows")),
                ],
                [
                    "Rows with call references inspected",
                    number(counts.get("call_reference_checked_rows")),
                ],
                [
                    "Reference argument calls checked",
                    number(counts.get("reference_argument_checked_calls")),
                ],
                [
                    "References with structural findings",
                    number(counts.get("reference_with_structural_findings_rows")),
                ],
                [
                    "Other versions with byte-identical files",
                    number(audit.get("byte_mirror_counterpart_versions")),
                ],
                [
                    "Other versions with identical supported-file inventories",
                    number(audit.get("byte_identical_manifest_counterpart_versions")),
                ],
                [
                    "Other dataset versions with observed exact / near request matches",
                    f"{number(audit.get('exact_counterpart_versions'))} / {number(audit.get('near_counterpart_versions'))} · audited scopes only",
                ],
                [
                    "File-associated split labels",
                    "; ".join(
                        f"{k.replace('_', ' ')}: {v}"
                        for k, v in audit.get("split_label_evidence", {}).items()
                    )
                    or "Not established",
                ],
                [
                    "Observed split overlap",
                    "; ".join(
                        f"{p['left_split']} / {p['right_split']}: {p['shared_unique_requests']} shared requests"
                        for p in audit.get("split_overlaps", [])
                    )
                    or "No observed match in the audited scope; independence is not established",
                ],
                [
                    "Quality interpretation",
                    "Audit completion measures file coverage, not a quality pass. Unsupported checks describe limitations. Correct answers and dataset independence still require review.",
                ],
            ]
        )
        from src.datasets.measurements import audit_finding_groups

        findings.extend(
            [group + " · " + key.replace("_", " "), number(value)]
            for group, values in audit_finding_groups(audit).items()
            for key, value in values.items()
        )
        if audit.get("unavailable_reasons"):
            findings.append(
                [
                    "Quality checks still unavailable",
                    "; ".join(
                        f"{k.replace('_', ' ')}: {v} files"
                        for k, v in audit["unavailable_reasons"].items()
                    ),
                ]
            )
    from src.datasets.measurements import MEASUREMENTS

    findings.extend(
        [f"{MEASUREMENTS[key]} · unavailable", f"{value['explanation']} {value['action']}"]
        for key, value in facts["measurement_availability"].items()
        if not value["available"]
    )
    return html.Div(
        [
            html.Div(
                [
                    html.Div(
                        [
                            html.H3(profile_name(unit)),
                            html.P(
                                unit["spec"].get("category", unit_key).replace("_", " "),
                                className="muted",
                            ),
                        ]
                    ),
                    label(unit.get("status")),
                ],
                className="detail-title",
            ),
            html.Div(
                [
                    html.Div(
                        [
                            html.H4("Provenance"),
                            table(
                                ["Field", "Recorded evidence"],
                                [
                                    ["Profiling method", facts["method"]],
                                    ["Measurement scope", label(facts["scope"])],
                                    ["Purpose", PURPOSES.get(facts["purpose"], "Unreviewed")],
                                    ["Profile evidence updated", date_text(facts["observed_at"])],
                                    *[
                                        [label(key), html.Code(facts[key] or "Not reported")]
                                        for key in (
                                            "revision",
                                            "profile_id",
                                            "run_id",
                                            "input_sha256",
                                            "gold_sha256",
                                            "manifest_sha256",
                                        )
                                    ],
                                ],
                            ),
                            source_link(facts["source_url"], "Pinned source"),
                        ]
                    ),
                    html.Div(
                        [
                            html.H4("Validation findings"),
                            table(["Measurement / finding", "Value / interpretation"], findings),
                            html.P(
                                "Each method checks its recorded scope. A dash means not measured; a zero is an observed count. Duplicate counts are additional occurrences within this profile. Parsing success alone does not validate a task-specific schema.",
                                className="footnote",
                            ),
                            html.H4("Reference coverage"),
                            table(
                                ["Reference evidence", "Value"],
                                [
                                    ["Check type", facts["reference_kind"]],
                                    [
                                        "Rows with references / checked rows",
                                        f"{number(facts['reference_present_rows'])} / {number(facts['reference_checked_rows'])}",
                                    ],
                                    [
                                        "Coverage",
                                        f"{facts['reference_coverage']:.1%}"
                                        if facts["reference_coverage"] is not None
                                        else "Not measured",
                                    ],
                                ],
                            ),
                            html.P(
                                "Reference presence or rule coverage does not verify answer correctness. Suitability for a scored evaluation requires a reviewed task mapping, adapter and scorer.",
                                className="footnote",
                            ),
                        ]
                    ),
                ],
                className="detail-grid",
            ),
            html.H4("Measured distributions"),
            table(
                ["Measurement", "Observations (n)", "Median", "p90", "p95", "Maximum"],
                [
                    [
                        label(key),
                        number(distributions.get(key, {}).get("n")),
                        *[
                            number(distributions.get(key, {}).get(q), 1)
                            for q in ("p50", "p90", "p95", "max")
                        ],
                    ]
                    for key in keys
                ],
            ),
            html.P(
                "Unavailable measurements remain blank. Each distribution has its own observation count. Token lengths omit model chat templates and do not establish model context fit. Percentiles are not pooled across profiles.",
                className="footnote",
            ),
            html.H4("Observed columns & missing values"),
            table(
                ["Column", "Observed types", "Missing / object rows"],
                [
                    [
                        c["name"],
                        ", ".join(
                            f"{TYPE_LABELS.get(kind, kind)}: {number(count)}"
                            for kind, count in c["types"].items()
                        ),
                        f"{number(c['missing_rows'])} / {number(c['observed_rows'])}",
                    ]
                    for c in facts["columns"]
                ],
            )
            if facts["columns"]
            else html.P("Column-level missingness was not measured by this profile."),
            html.H4("Source files & scan coverage"),
            html.P(label(facts["scope"])),
            html.P(
                f"{number(facts['scanned_files'])} / {number(facts['manifest_files'])} manifest files scanned to the end. {number(facts['file_count'])} recorded file outcomes; {len(facts['files'])} shown. {number(facts['excluded_files'])} excluded files; {number(facts['unsupported_files'])} unsupported files."
            ),
            html.P(REASONS.get(facts["reason"], facts["reason"])) if facts["reason"] else None,
            html.P(
                "Earlier evidence retained. Latest attempt: "
                + label(facts["latest_attempt"]["status"])
                + ". "
                + str(facts["latest_attempt"].get("reason") or "")
            )
            if facts["latest_attempt"]
            else None,
            html.P(
                facts["scan_diagnosis"]["explanation"] + " " + facts["scan_diagnosis"]["action"],
                className="footnote",
            )
            if facts["scan_diagnosis"]["category"] != "completed"
            else None,
            table(
                ["Source file", "Rows observed", "Rows in file footer", "Outcome / limit"],
                [
                    [
                        source_link(f.get("url"), f.get("path") or "Source file"),
                        number(f.get("rows_scanned", f.get("sampled_rows"))),
                        number(f.get("file_rows_from_footer")),
                        REASONS.get(f.get("reason"), f.get("reason")) or label(f.get("status")),
                    ]
                    for f in facts["files"]
                ],
            )
            if facts["files"]
            else html.P("No source-file outcomes are available for this profile."),
            html.P(
                "Counts apply only to the recorded scope. Full coverage means all rows in the supported-file manifest or selected file, as labeled above. Samples are nonrandom prefixes; partial scans are incomplete. Physical rows can repeat across exports. Missing values mean absent, null or empty-string fields. The file list is limited to 50 outcomes; aggregate statistics retain their complete recorded scope.",
                className="footnote",
            ),
        ]
    )
