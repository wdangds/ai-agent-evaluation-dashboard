"""Presentation components built from stored measurements, never invented scores."""

from datetime import UTC, datetime
from urllib.parse import urlparse

import plotly.graph_objects as go
from dash import html

from src.dashboard.data import NAMES, PURPOSES
from src.dashboard.dataset_evidence import (
    duplicate_denominator,
    find_profile,
    profile_name,
)
from src.dashboard.dataset_groups import publisher_collections, representatives
from src.dashboard.dataset_previews import REASONS, TYPE_LABELS
from src.dashboard.dataset_profile_facts import DISTRIBUTIONS, profile_facts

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
COMPARISON_LIMIT = 50
CHART_LIMIT = 20


def label(value):
    return LABELS.get(value, str(value or "Unknown").replace("_", " ").capitalize())


def number(value, decimals=0):
    return "—" if value is None else f"{value:,.{decimals}f}"


def count_text(value, noun):
    return f"{number(value)} {noun}{'' if value == 1 else 's'}"


def badge(value):
    return html.Span(label(value), className=f"badge badge-{value}")


def date_text(value):
    if not value:
        return "Unknown"
    try:
        return datetime.fromisoformat(value).astimezone(UTC).strftime("%d %b %Y · %H:%M UTC")
    except ValueError:
        return "Unknown"


def freshness(value):
    try:
        age = (datetime.now(UTC) - datetime.fromisoformat(value)).total_seconds() / 86400
    except (TypeError, ValueError):
        return "Freshness unknown"
    if age > 8:
        return f"{int(age)} days old · refresh due"
    return "Profile run within weekly refresh window"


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


def section_header(eyebrow, title, note=None):
    return html.Div(
        [
            html.Div([html.P(eyebrow, className="eyebrow"), html.H2(title)]),
            html.P(note, className="muted") if note else None,
        ],
        className="section-heading",
    )


def empty_state(title, text):
    return html.Div([html.H3(title), html.P(text)], className="empty-state")


def overview(snapshot):
    groups = publisher_collections(snapshot)
    if not groups:
        return empty_state(
            "Dataset catalog unavailable",
            "No dataset profiles are available. Refresh after a completed pipeline publication.",
        )
    selected = [r for group in groups for r in representatives(group)]
    measured = sum(
        bool(row.get("selected_file_count") or (row.get("content_preview") or {}).get("metrics"))
        for row in selected
    )
    cards = (
        (len(groups), "Publisher collections", "One shared layout for every publisher"),
        (len(selected), "Member datasets", "One evidence-preferred revision per repository"),
        (
            len(snapshot.get("dataset_records", [])),
            "Recorded versions",
            "Exact source identities retained",
        ),
        (measured, "Datasets with measurements", "Full, partial and sample scope shown separately"),
    )
    return html.Div(
        [
            html.Div(
                [
                    html.Span("Catalog evidence"),
                    html.Span(date_text(snapshot.get("catalog_observed_at"))),
                    html.Span(
                        freshness(snapshot.get("catalog_observed_at")), className="freshness"
                    ),
                ],
                className="run-strip",
            ),
            html.Div(
                [
                    html.Article(
                        [html.P(title), html.Strong(number(value)), html.Span(note)],
                        className="stat-card",
                    )
                    for value, title, note in cards
                ],
                className="stat-grid",
            ),
            html.P(
                "Every publisher uses the same collection, comparison and profile sections. Analysis includes one recorded revision per repository; full scans, partial scans and nonrandom samples retain their own scopes. Row counts do not measure quality or independent examples.",
                className="muted",
            ),
        ]
    )


def comparison_table(units):
    if not units:
        return empty_state(
            "No matching profiles", "Change the dataset, purpose, or check-status filters."
        )
    rows = []
    for unit in units[:COMPARISON_LIMIT]:
        metrics = unit["metrics"]
        tokens = metrics.get("distributions", {}).get("initial_input_tokens", {})
        coverage = metrics.get("reference_coverage")
        rows.append(
            [
                html.Div(
                    [
                        html.Strong(profile_name(unit)),
                        html.Span(
                            unit["spec"].get("category", unit["unit_key"]).replace("_", " "),
                            className="cell-subtitle",
                        ),
                    ]
                ),
                PURPOSES.get(unit.get("purpose"), "Unknown"),
                badge(unit.get("status")),
                number(metrics.get("rows_seen")),
                number(metrics.get("invalid_rows")),
                number(metrics.get("duplicate_initial_input_rows")),
                number(metrics.get("duplicate_record_rows")),
                "—" if coverage is None else f"{coverage:.1%}",
                number(tokens.get("p95"), 1),
            ]
        )
    result = table(
        [
            "Dataset / measurement scope",
            "Purpose",
            "Check status",
            "Rows",
            "Invalid rows",
            "Repeated inputs",
            "Repeated records",
            "References¹",
            "Tokens p95²",
        ],
        rows,
        class_name="comparison-table",
    )
    return html.Div(
        [
            result,
            html.P(
                f"Showing {min(len(units), COMPARISON_LIMIT)} of {len(units)} profiles. CSV and the profile selector include every matching profile.",
                className="footnote",
            ),
        ]
    )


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
    eligible = [(unit, comparison_value(unit, metric)) for unit in units]
    measured = [(unit, value) for unit, value in eligible if value is not None]
    figure = go.Figure()
    if not units:
        figure.add_annotation(text="No matching measurements", showarrow=False)
    else:
        for unit, value in reversed(measured[:CHART_LIMIT]):
            short = profile_name(unit)
            short = short[:37] + "…" if len(short) > 40 else short
            scope = unit["spec"].get("category", unit["unit_key"]).replace("_", " ")
            name = f"{profile_name(unit)} · {scope}"
            axis_name = short + "<br>" + scope
            if value is not None:
                figure.add_trace(
                    go.Bar(
                        x=[value],
                        y=[axis_name],
                        customdata=[name],
                        orientation="h",
                        marker_color="#256cbb",
                        showlegend=False,
                        text=[number(value, 1 if metric != "rows" else 0)],
                        textposition="auto",
                        hovertemplate="%{customdata}<br>%{x:,.1f}<extra></extra>",
                    )
                )
        if not figure.data:
            figure.add_annotation(text="This profile did not measure this metric", showarrow=False)
    titles = {
        "rows": "Rows scanned",
        "tokens": "Initial-input tokens · p95",
        "duplicates": "Repeated initial inputs / eligible inputs (%)",
    }
    figure.update_layout(
        template="plotly_white",
        height=max(265, min(len(measured), CHART_LIMIT) * 38 + 65),
        margin=dict(l=0, r=25, t=12, b=42),
        font=dict(family="Arial, sans-serif", size=14, color="#35465b"),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        xaxis=dict(
            title=titles.get(metric, "Rows scanned"), rangemode="tozero", gridcolor="#edf0f5"
        ),
        yaxis=dict(automargin=True),
        bargap=0.4,
    )
    return figure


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
                    badge(unit.get("status")),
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
                            table(["Measurement / finding", "Count"], findings),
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


def source_inventory(snapshot):
    rows = []
    for source in snapshot.get("sources", []):
        rows.append(
            [
                html.Div(
                    [
                        html.Strong(NAMES.get(source["canonical_id"], source["canonical_id"])),
                        html.Span(source["source_key"], className="cell-subtitle"),
                    ]
                ),
                badge(source.get("status")),
                html.Code((source.get("revision") or "Unknown")[:12]),
                date_text(source.get("metadata_fetched_at")),
                "Review new revision"
                if source.get("revision_update_available")
                else "No update reported"
                if source.get("revision_update_available") is False
                else "Unknown",
                source.get("reason") or "Content source for selected files.",
                source_link(source.get("metadata_url"), "API evidence"),
            ]
        )
    return table(
        [
            "Canonical dataset / source",
            "Access / scope",
            "Pinned commit",
            "Metadata fetched (UTC)",
            "Upstream",
            "Notes",
            "Source",
        ],
        rows,
    )


def pipeline_details(snapshot):
    if snapshot.get("state") != "ready":
        return empty_state(
            "No pipeline evidence available", "Connect the database and load a completed run."
        )
    sources = snapshot.get("sources", [])
    updates = sum(bool(source.get("revision_update_available")) for source in sources)
    token = snapshot.get("tokenizer") or {}
    overlap_rows = [
        [row["left"], row["right"], number(row.get("shared_unique_initial_inputs"))]
        for row in snapshot.get("overlaps") or []
    ]
    provenance = [
        ("Run ID", html.Code(snapshot["run_id"])),
        ("Bundle", snapshot.get("bundle_id")),
        ("Started", date_text(snapshot.get("started_at"))),
        ("Completed", date_text(snapshot.get("completed_at"))),
        (
            "Execution",
            "Offline cache replay" if snapshot.get("offline_replay") else "Online source check",
        ),
        ("Source updates", f"{updates} source(s) differ from reviewed pins"),
        ("Profiler SHA-256", html.Code(snapshot.get("profiler_sha256") or "Unknown")),
        ("Bundle SHA-256", html.Code(snapshot.get("bundle_sha256") or "Unknown")),
        ("Tokenizer", token.get("model_id") or "Not recorded"),
        ("Tokenizer revision", html.Code(token.get("revision") or "Not recorded")),
    ]
    return html.Div(
        [
            section_header(
                "Pipeline evidence",
                "From source API to stored profile",
                "Evidence for the displayed database run",
            ),
            html.Div(
                [
                    html.Div(
                        [
                            html.Strong("API extraction"),
                            html.P(f"{len(sources)} pinned sources recorded"),
                        ]
                    ),
                    html.Div(
                        [
                            html.Strong("Bundle profiling"),
                            html.P(f"{len(snapshot['units'])} file profiles linked"),
                        ]
                    ),
                    html.Div(
                        [html.Strong("PostgreSQL"), html.P("Transactional, versioned storage")]
                    ),
                    html.Div(
                        [html.Strong("Dash"), html.P("Read-only queries · refresh every minute")]
                    ),
                ],
                className="pipeline-flow",
            ),
            html.Div(
                [
                    html.Article(
                        [
                            html.H3("Run provenance"),
                            html.Dl(
                                [
                                    html.Div([html.Dt(key), html.Dd(value)])
                                    for key, value in provenance
                                ],
                                className="metadata",
                            ),
                        ],
                        className="panel",
                    ),
                    html.Article(
                        [
                            html.H3("Refresh & deployment"),
                            html.P(
                                "This page re-queries PostgreSQL every 60 seconds and when you select Refresh data."
                            ),
                            html.P(
                                [
                                    "The weekly workflow is active for Mondays at 07:17 UTC. ",
                                    html.A(
                                        "Manual verification passed on 4 December 2026.",
                                        href="https://github.com/wdangds/ai-agent-evaluation-dashboard/actions/runs/47277151696",
                                        target="_blank",
                                        rel="noopener noreferrer",
                                    ),
                                    " Scheduled executions use this same flow.",
                                ]
                            ),
                            html.P(
                                "A page refresh does not download datasets, train models, or submit GPU jobs. New upstream revisions remain review candidates; source pins do not change automatically."
                            ),
                            html.H4("Recent stored attempts"),
                            table(
                                ["Run", "Status"],
                                [
                                    [html.Code(row["run_id"]), badge(row["status"])]
                                    for row in snapshot.get("history", [])
                                ],
                            ),
                            html.P(
                                "The explorer uses the latest completed run. A newer failed attempt is retained here without replacing that bundle.",
                                className="footnote",
                            ),
                        ],
                        className="panel",
                    ),
                ],
                className="two-columns",
            ),
            html.Article(
                [
                    section_header(
                        "Source review",
                        "Catalog & source coverage",
                        "Multiple sources can describe the same canonical dataset.",
                    ),
                    source_inventory(snapshot),
                ],
                className="panel",
            ),
            html.Article(
                [
                    html.H3("Exact initial-input overlap"),
                    html.P(
                        "Pairwise comparisons between the selected files. Zero exact matches cannot establish an absence of semantic overlap or model-training contamination.",
                        className="muted",
                    ),
                    table(["Left file", "Right file", "Shared unique inputs"], overlap_rows)
                    if overlap_rows
                    else html.P("Not measured in this run."),
                ],
                className="panel",
            ),
        ]
    )


def methodology(snapshot):
    return html.Div(
        [
            section_header("Reading the evidence", "Definitions & limitations"),
            html.Div(
                [
                    html.Article(
                        [
                            html.H3("How the measurements work"),
                            html.Ul(
                                [html.Li(value) for value in snapshot.get("definitions") or []]
                            ),
                        ],
                        className="panel",
                    ),
                    html.Article(
                        [
                            html.H3("What remains unknown"),
                            html.Ul(
                                [html.Li(value) for value in snapshot.get("limitations") or []]
                            ),
                            html.P(
                                "A structurally valid row is not necessarily a correct tool call. Training conversations and evaluation examples serve different purposes.",
                                className="callout",
                            ),
                        ],
                        className="panel",
                    ),
                ],
                className="two-columns",
            ),
        ]
    )


def model_overview(snapshot):
    heading = section_header("Model development", "GPU smoke evidence")
    if snapshot.get("state") != "ready":
        return html.Div(
            [
                heading,
                html.Article(
                    [
                        html.H3("Model evidence has not been loaded"),
                        html.P(
                            snapshot.get("message")
                            or "Import the model bundle to display pinned checkpoints and development checks."
                        ),
                    ],
                    className="panel",
                ),
            ]
        )
    rows = []
    for row in snapshot["models"]:
        model = row["model"]
        evidence = row["evidence"]
        passed = [e for e in evidence if e["infrastructure_status"] == "gpu_smoke_pass"]
        verified = [e for e in passed if e["original_report_verified"]]
        best = (verified or passed or [None])[0]
        resources = best["resources"] if best else {}
        jobs = sorted({e["job_id"] for e in evidence if e.get("job_id")})
        rows.append(
            [
                html.Div(
                    [html.Strong(model["model_id"]), html.Br(), html.Small(model["family_group"])]
                ),
                f"{model['reported_parameters'] / 1e9:.2f}B",
                row["deployment_status"].capitalize(),
                "GPU smoke passed" if passed else "Awaiting development check",
                "Original report · hash checked"
                if verified
                else "User transcription"
                if passed
                else "No evidence",
                ", ".join(jobs) or "—",
                f"{resources['peak_cuda_allocated_bytes'] / 1024**3:.2f} GiB"
                if resources.get("peak_cuda_allocated_bytes") is not None
                else "—",
                {
                    "evaluated": "Evaluated",
                    "partially_evaluated": "Partially evaluated",
                    "not_evaluated": "Not evaluated",
                }.get(row.get("evaluation_status"), "Evidence unavailable"),
            ]
        )
    selected = sum(row["deployment_status"] == "selected" for row in snapshot["models"])
    return html.Div(
        [
            heading,
            html.Article(
                [
                    html.Span(
                        f"{selected} selected in the historical deployment pilot", className="badge"
                    ),
                    html.H3("Checkpoints and development evidence"),
                    html.P(
                        "GPU smoke checks establish that a checkpoint can load and generate. Scored status comes from imported benchmark results; see Discovery & coverage for the expanded catalog and scores."
                    ),
                    table(
                        [
                            "Checkpoint / family",
                            "Parameters",
                            "Pilot role",
                            "Infrastructure",
                            "Evidence",
                            "Slurm job",
                            "Peak GPU allocation",
                            "Scored evaluation",
                        ],
                        rows,
                    ),
                    html.P(
                        "Memory figures are short synthetic smoke observations, not full-context requirements. Hash checks bind imported reports to the recorded manifest, fixtures and runner; they do not independently authenticate their origin.",
                        className="footnote",
                    ),
                    html.Details(
                        [
                            html.Summary("Pinned revisions and provenance"),
                            table(
                                ["Model", "Revision", "License declaration", "Evidence files"],
                                [
                                    [
                                        r["model"]["key"],
                                        html.Code(r["model"]["revision"]),
                                        r["model"]["license_declared"],
                                        len(r["evidence"]),
                                    ]
                                    for r in snapshot["models"]
                                ],
                            ),
                            html.P(["Bundle: ", html.Code(snapshot["bundle_id"])]),
                            html.P(f"Imported: {date_text(snapshot['imported_at'])}"),
                        ]
                    ),
                ],
                className="panel",
            ),
            html.Article(
                [
                    html.H3("Manual UVA evaluation, automatic status updates"),
                    html.Ol(
                        [
                            html.Li(
                                "Review discovered candidates and prepare a pinned exploration or evaluation bundle."
                            ),
                            html.Li(
                                "Submit approved GPU jobs manually on UVA and export their completed reports."
                            ),
                            html.Li(
                                "Import validated scored results into PostgreSQL. Model and dataset coverage updates on the next dashboard refresh."
                            ),
                        ]
                    ),
                    html.P(
                        f"Historical pilot record — Hermes was deferred: {snapshot['deferred_reason']}"
                    ),
                    html.P(
                        "This two-model engineering pilot supports pipeline deployment. Broader family comparisons require a larger reviewed cohort.",
                        className="muted",
                    ),
                ],
                className="panel",
            ),
        ]
    )
