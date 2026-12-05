"""Presentation components built from stored measurements, never invented scores."""

from datetime import UTC, datetime
from urllib.parse import urlparse

import plotly.graph_objects as go
from dash import html

from src.dashboard.data import NAMES, PURPOSES, summary
from src.dashboard.dataset_evidence import duplicate_denominator, find_profile, profile_name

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
COLORS = {"bfcl": "#256cbb", "toolace": "#087d68", "glaive": "#8a59b5"}


def label(value):
    return LABELS.get(value, str(value or "Unknown").replace("_", " ").capitalize())


def number(value, decimals=0):
    return "—" if value is None else f"{value:,.{decimals}f}"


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
    state = snapshot.get("state")
    if state != "ready":
        title = "No completed bundle yet" if state == "empty" else "Database connection needed"
        message = (
            snapshot.get("message")
            or "Load a completed profiling bundle into PostgreSQL, then select Refresh data."
        )
        return empty_state(title, message)
    counts = summary(snapshot)
    coverage = snapshot.get("coverage") or {}
    full_profiles = [
        row["content_preview"]
        for row in snapshot.get("dataset_records", [])
        if (row.get("content_preview") or {}).get("complete_scan")
    ]
    catalog_rows = sum(profile["metrics"]["rows_scanned"] for profile in full_profiles)
    cards = [
        (
            counts["datasets"],
            "Reviewed bundle datasets",
            f"{coverage.get('canonical_catalog_entries', '—')} in profiling bundle",
        ),
        (
            counts["files"],
            "Selected files",
            f"{coverage.get('planned_units', '—')} planned in this bundle",
        ),
        (counts["rows"], "Rows scanned", "Full scans of selected files"),
        (counts["review"], "Files needing review", "Findings retained in the report"),
    ]
    return html.Div(
        [
            html.Div(
                [
                    html.Div(
                        [
                            badge(snapshot["status"]),
                            html.Span(date_text(snapshot.get("completed_at"))),
                        ]
                    ),
                    html.Span(freshness(snapshot.get("completed_at")), className="freshness"),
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
                f"Catalog-wide full profiling: {number(len(full_profiles))} dataset versions · "
                f"{number(catalog_rows)} physical rows across complete supported-file manifests. "
                "See Dataset explorer for each profile and incomplete-source status. These counts are separate from the reviewed bundle above; alternate exports and versions may repeat examples.",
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
    for unit in units:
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
    return table(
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


def comparison_figure(units, metric):
    figure = go.Figure()
    if not units:
        figure.add_annotation(text="No matching measurements", showarrow=False)
    else:
        for unit in reversed(units):
            metrics = unit["metrics"]
            key = unit["canonical_id"]
            name = f"{profile_name(unit)} · {unit['spec'].get('category', unit['unit_key']).replace('_', ' ')}"
            axis_name = name
            if "discovery_row" in unit:
                short = profile_name(unit)
                short = short[:37] + "…" if len(short) > 40 else short
                axis_name = short + "<br>" + unit["coverage"]
            if metric == "tokens":
                value = metrics.get("distributions", {}).get("initial_input_tokens", {}).get("p95")
            elif metric == "duplicates":
                duplicates, rows = (
                    metrics.get("duplicate_initial_input_rows"),
                    duplicate_denominator(unit),
                )
                value = duplicates / rows * 100 if duplicates is not None and rows else None
            else:
                value = metrics.get("rows_seen")
            if value is not None:
                figure.add_trace(
                    go.Bar(
                        x=[value],
                        y=[axis_name],
                        customdata=[name],
                        orientation="h",
                        marker_color=COLORS.get(key, "#256cbb"),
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
        height=max(265, len(units) * 38 + 65),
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
            "Select a profile", "Choose a file to inspect its measurements and provenance."
        )
    spec, metrics = unit["spec"], unit["metrics"]
    discovery = unit.get("discovery_row")
    source = next(
        (s for s in snapshot.get("sources", []) if s["source_key"] == spec.get("source_key")), {}
    )
    reference = {
        "training_assistant_response": "Assistant-response presence in training conversations; answers are not semantically verified.",
        "upstream_gold_alternatives": "Source IDs joined to pinned upstream gold alternatives; correctness requires the official scorer.",
        "category_no_call_rule": "Explicit irrelevance-category rule: no tool call is expected. No separate gold file is assumed.",
    }.get(spec.get("reference_kind"), "Unknown reference type")
    dist_rows = [
        [
            key.replace("_", " ").capitalize(),
            number(dist.get("n")),
            *[number(dist.get(q), 1) for q in ("p50", "p90", "p95", "max")],
        ]
        for key, dist in metrics.get("distributions", {}).items()
    ]
    finding_rows = [
        [key.replace("_", " ").capitalize(), number(value)]
        for key, value in metrics.get("issues", {}).items()
    ]
    metadata = [
        ("Purpose", PURPOSES.get(unit.get("purpose"), "Unknown")),
        ("Selected split", spec.get("split", "Unknown").replace("_", " ")),
        ("License", spec.get("license") or "Unknown"),
        (
            "Languages (publisher labels)",
            ", ".join(spec.get("languages_reported") or []) or "Unknown",
        ),
        ("Content coverage", label(unit.get("coverage"))),
        ("Revision", html.Code(spec.get("revision", "Unknown"))),
        ("Input SHA-256", html.Code(unit.get("input_sha256") or "Unknown")),
        ("Gold SHA-256", html.Code(unit.get("gold_sha256") or "No separate gold file")),
        ("Profile identity", html.Code(unit["profile_id"])),
    ]
    if discovery is not None:
        preview = discovery.get("content_preview") or {}
        observed = preview.get("metrics") or {}
        full = preview.get("coverage") in {
            "full_manifest_attempt",
            "all_rows_all_supported_manifest_files",
        }
        error_key = "parse_errors" if full else "parse_errors_in_prefix"
        finding_rows = [
            [name, number(observed.get(key))]
            for name, key in (
                ("Parse errors", error_key),
                ("Non-object values", "non_object_rows"),
            )
            if key in observed
        ]
        reference = "Reference presence and answer correctness have not been validated for this revision. Response columns alone do not establish gold answers."
        metadata = [
            ("Measurement scope", unit["coverage"]),
            ("Parsed rows", number(metrics.get("rows_seen"))),
            ("Object rows", number(observed.get("object_rows"))),
            ("Recognized initial inputs", number(observed.get("recognized_input_rows"))),
            ("Repeated initial inputs", number(metrics.get("duplicate_initial_input_rows"))),
            ("Repeated records", number(metrics.get("duplicate_record_rows"))),
            ("Revision", html.Code(spec["revision"])),
            (
                "Profile evidence updated",
                date_text(
                    preview.get("evidence_observed_at", discovery.get("preview_observed_at"))
                ),
            ),
            ("Profile identity", html.Code(unit.get("profile_id") or "Not available")),
            ("Manifest SHA-256", html.Code(preview.get("manifest_sha256") or "Not available")),
        ]
    return html.Div(
        [
            html.Div(
                [
                    html.Div(
                        [
                            html.H3(profile_name(unit)),
                            html.P(
                                spec.get("category", unit_key).replace("_", " "), className="muted"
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
                            html.Dl(
                                [
                                    html.Div([html.Dt(key), html.Dd(value)])
                                    for key, value in metadata
                                ],
                                className="metadata",
                            ),
                            html.Div(
                                [
                                    source_link(
                                        spec.get("url"),
                                        "Pinned dataset revision"
                                        if discovery is not None
                                        else "Pinned source file",
                                    ),
                                    source_link(source.get("metadata_url"), "Source metadata")
                                    if discovery is None
                                    else None,
                                    source_link(
                                        (source.get("license_review") or {}).get("url"),
                                        "License evidence",
                                    )
                                    if discovery is None
                                    else None,
                                ],
                                className="source-links",
                            ),
                        ]
                    ),
                    html.Div(
                        [
                            html.H4("Validation findings"),
                            table(["Finding", "Count"], finding_rows)
                            if finding_rows
                            else html.P(
                                "Row-level checks are unavailable for this revision."
                                if discovery is not None
                                else "No structural or schema issues reported for this file.",
                                className="muted" if discovery is not None else "positive-note",
                            ),
                            html.P(
                                "Generic parsing checks do not validate a task-specific schema. Duplicate records use object rows; repeated inputs use recognized inputs. Counts are additional occurrences after the first match."
                                if discovery is not None
                                else "Issue counts may overlap within a row. Duplicate counts are additional occurrences after the first match.",
                                className="footnote",
                            ),
                            html.H4("Reference coverage"),
                            html.P(reference),
                            html.P(
                                "Reference coverage: not measured."
                                if discovery is not None
                                else f"{number(metrics.get('reference_present_rows'))} with references / {number(metrics.get('valid_rows'))} structurally valid rows.",
                                className="muted",
                            ),
                            html.Div(
                                "Dataset suitability, task mapping, adapter and scorer require review before a scored evaluation."
                                if discovery is not None
                                else "Training collection: do not interpret its response coverage as held-out evaluation accuracy."
                                if unit.get("purpose") == "training"
                                else "Evaluation candidate: source, adapter, scorer, and pilot approval are still required.",
                                className="callout",
                            ),
                        ]
                    ),
                ],
                className="detail-grid",
            ),
            html.H4("Measured distributions"),
            table(["Measurement", "Observations (n)", "Median", "p90", "p95", "Maximum"], dist_rows)
            if dist_rows
            else html.P(
                "Text lengths, tool counts and conversation distributions have not been measured for this revision."
            ),
            html.P(
                "Each row has its own denominator. Token lengths use serialized initial inputs and tool definitions, without chat-template or special tokens. They do not establish model context fit.",
                className="footnote",
            ),
            html.P(
                "Tool counts, message counts and required-argument distributions need a dataset-specific adapter; they are not inferred from column names.",
                className="footnote",
            )
            if discovery is not None
            else None,
            discovery_files(discovery) if discovery is not None else None,
        ]
    )


def discovery_files(row):
    # Lazy import: the source-file component uses the shared table/number helpers above.
    from src.dashboard.dataset_previews import preview_details

    return preview_details(row, compact=True) or html.P(
        "No content profiling has been published for this exact revision. Weekly discovery and profiling will update this profile when evidence becomes available."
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
