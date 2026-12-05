"""Result-driven analytical views. Empty charts never substitute invented scores."""

import math
from collections import defaultdict
from fractions import Fraction
from html import escape

import plotly.graph_objects as go
from dash import Input, Output, State, dcc, html

from src.dashboard.names import ExperimentNames, names_for
from src.dashboard.views import empty_state, section_header, source_link, table
from src.evaluation.execution_bundle import digest
from src.evaluation.score_results import wilson

TASKS = {
    "overall": "All scored tasks",
    "function_calling": "Function calling · BFCL call categories",
    "simple_python": "Single function call",
    "multiple": "Tool selection",
    "parallel": "Parallel calls",
    "irrelevance": "Abstention · no applicable tool",
}
CALL_CATEGORIES = ("simple_python", "multiple", "parallel")


def artifact_id(kind, repository, revision):
    return digest({"kind": kind, "repository": repository, "revision": revision})


def measurement_rows(snapshot, task="overall", protocol="all"):
    """Only completed scored runs with complete explicit task denominators are plotted."""
    if task not in TASKS or snapshot.get("evaluation_evidence_state") != "ready":
        return []
    rows = []
    for edge in snapshot.get("coverage", []):
        if not edge.get("complete") or not edge.get("protocol_verified"):
            continue
        if protocol != "all" and edge.get("protocol_id") != protocol:
            continue
        groups = edge.get("category_metrics", {})
        keys = (
            edge.get("categories", [])
            if task == "overall"
            else CALL_CATEGORIES
            if task == "function_calling"
            else [task]
        )
        if not keys or any(key not in groups for key in keys):
            continue
        selected = [groups[key] for key in keys]
        if any(
            type(g.get("expected")) is not int
            or g["expected"] <= 0
            or type(g.get("passed")) is not int
            or not 0 <= g["passed"] <= g["expected"]
            or type(g.get("captured")) is not int
            or g.get("captured") != g["expected"]
            for g in selected
        ):
            continue
        passed, total = sum(g["passed"] for g in selected), sum(g["expected"] for g in selected)
        accuracy = passed / total
        if task == "overall" and (
            type(edge.get("accuracy")) not in (int, float)
            or not math.isclose(edge["accuracy"], accuracy)
        ):
            continue
        interval = wilson(passed, total)
        # Bound floating-point roundoff at 0/1 so Plotly never receives negative error lengths.
        interval = [max(0.0, min(accuracy, interval[0])), min(1.0, max(accuracy, interval[1]))]
        row = {
            **edge,
            "task": task,
            "passed": passed,
            "total": total,
            "score": accuracy,
            "interval": interval,
            "model_artifact": artifact_id("model", edge["model_id"], edge["model_revision"]),
            "dataset_artifact": artifact_id(
                "dataset", edge["dataset_id"], edge["dataset_revision"]
            ),
        }
        row["sample_id"] = digest(
            {
                k: row[k]
                for k in ("dataset_id", "dataset_revision", "freeze_id", "protocol_id", "task")
            }
        )
        row["point_id"] = digest(
            {
                k: row[k]
                for k in (
                    "model_id",
                    "model_revision",
                    "sample_id",
                    "collection_id",
                    "passed",
                    "total",
                )
            }
        )
        rows.append(row)
    return sorted(
        rows,
        key=lambda r: (
            r["dataset_id"],
            r["dataset_revision"],
            r["freeze_id"],
            r["protocol_id"],
            r["model_id"],
            r["model_revision"],
        ),
    )


def base_figure(x_title, *, matrix=False):
    figure = go.Figure()
    figure.update_layout(
        template="plotly_white",
        paper_bgcolor="white",
        plot_bgcolor="#f5f8fb",
        font={
            "family": "-apple-system, BlinkMacSystemFont, Segoe UI, sans-serif",
            "color": "#14283e",
        },
        margin={"l": 80 if matrix else 65, "r": 30, "t": 30, "b": 110},
        height=440 if matrix else 380,
        showlegend=False,
        hovermode="closest",
        clickmode="event+select",
        xaxis_title=x_title,
        yaxis_title="Model" if matrix else "Task accuracy (%)",
        meta={"visible_measurements": []},
    )
    if not matrix:
        figure.update_yaxes(range=[-3, 103], ticksuffix="%", gridcolor="#e3eaf2", zeroline=False)
    return figure


def placeholder(figure, text):
    figure.add_annotation(
        text=text,
        x=0.5,
        y=0.5,
        xref="paper",
        yref="paper",
        showarrow=False,
        font={"size": 14, "color": "#586b80"},
        bgcolor="rgba(245,248,251,0.94)",
        borderpad=12,
    )
    return figure


def options_for(snapshot, kind):
    records = [r for r in snapshot.get("records", []) if r["kind"] == kind]

    def priority(row):
        if row.get("evaluation_status") == "evaluated":
            return 0
        if kind == "dataset" and row.get("profile_status") == "profiled":
            return 1 if row.get("purpose") == "evaluation" else 2
        if row.get("review_status") == "adapter_review_deferred":
            return 5
        return 3 if {"reviewed_pin", "profile_pin"}.intersection(row.get("origins", [])) else 4

    records.sort(
        key=lambda r: (
            priority(r),
            r["repository"],
            r["revision"],
        )
    )
    names = names_for(snapshot)
    return [
        {"label": names.artifact(kind, r["repository"], r["revision"]), "value": r["entry_id"]}
        for r in records
    ]


def scatter_figure(snapshot, kind, selected, task="overall", protocol="all"):
    counterpart = "dataset" if kind == "model" else "model"
    names, experiments = names_for(snapshot), ExperimentNames(snapshot.get("coverage", []))
    figure = base_figure(counterpart.capitalize())
    rows = [
        r for r in measurement_rows(snapshot, task, protocol) if r[f"{kind}_artifact"] == selected
    ]
    if not rows:
        message = (
            "Scored evidence unavailable"
            if snapshot.get("evaluation_evidence_state") != "ready"
            else "Awaiting completed scored results for this selection"
        )
        figure.update_xaxes(showticklabels=False)
        return placeholder(figure, f"{message}<br>No performance values plotted")
    # One trace per frozen sample/protocol: separate experiments are never averaged together.
    traces = defaultdict(list)
    for row in rows:
        traces[row["sample_id"]].append(row)
    for index, group in enumerate(traces.values()):
        labels = [
            escape(
                names.artifact(counterpart, r[f"{counterpart}_id"], r[f"{counterpart}_revision"])
                + experiments.suffix(r)
            )
            for r in group
        ]
        figure.add_trace(
            go.Scatter(
                x=labels,
                y=[100 * r["score"] for r in group],
                mode="markers",
                marker={
                    "size": 13,
                    "color": ("#087d68", "#256cbb", "#8a59b5", "#c78329")[index % 4],
                    "line": {"width": 2, "color": "white"},
                },
                customdata=[[r["point_id"], task] for r in group],
                text=[
                    escape(
                        f"{names.artifact('model', r['model_id'], r['model_revision'])} on {names.artifact('dataset', r['dataset_id'], r['dataset_revision'])}{experiments.suffix(r)} — {r['passed']}/{r['total']}"
                    )
                    for r in group
                ],
                hovertemplate="%{text}<br>Accuracy: %{y:.1f}%<br>Click for source and run details<extra></extra>",
                error_y={
                    "type": "data",
                    "symmetric": False,
                    "array": [100 * (r["interval"][1] - r["score"]) for r in group],
                    "arrayminus": [100 * (r["score"] - r["interval"][0]) for r in group],
                    "thickness": 1.3,
                    "width": 4,
                },
            )
        )
    figure.update_layout(meta={"visible_measurements": [r["point_id"] for r in rows]})
    figure.update_xaxes(tickangle=-25, type="category")
    return figure


def rank_rows(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["sample_id"]].append(row)
    output = []
    for values in groups.values():
        # Competition ranks preserve exact ties, without averaging across datasets or protocols.
        for row in sorted(
            values,
            key=lambda r: (-Fraction(r["passed"], r["total"]), r["model_id"], r["model_revision"]),
        ):
            rank = 1 + sum(
                Fraction(other["passed"], other["total"]) > Fraction(row["passed"], row["total"])
                for other in values
            )
            output.append({**row, "rank": rank, "peers": len(values)})
    return output


def matrix_figure(snapshot, model_keys, dataset_keys, task="overall", protocol="all"):
    figure = base_figure("Dataset", matrix=True)
    names, experiments = names_for(snapshot), ExperimentNames(snapshot.get("coverage", []))
    model_keys, dataset_keys = (model_keys or [])[:12], (dataset_keys or [])[:8]
    records = {r["entry_id"]: r for r in snapshot.get("records", [])}
    rows = [
        r
        for r in measurement_rows(snapshot, task, protocol)
        if r["model_artifact"] in model_keys and r["dataset_artifact"] in dataset_keys
    ]
    if not rows:
        for keys, update in (
            (dataset_keys, figure.update_xaxes),
            (model_keys, figure.update_yaxes),
        ):
            labels = [
                escape(
                    names.artifact(
                        records[k]["kind"], records[k]["repository"], records[k]["revision"]
                    )
                )
                for k in keys
                if k in records
            ]
            update(
                type="linear",
                tickmode="array",
                tickvals=list(range(len(labels))),
                ticktext=labels,
                range=[-0.5, max(0.5, len(labels) - 0.5)],
                gridcolor="#e3eaf2",
            )
        figure.update_layout(height=max(440, 140 + 45 * len(model_keys)))
        figure.update_yaxes(automargin=True)
        return placeholder(
            figure,
            "Task comparison will appear here<br>Unmeasured model–dataset pairs remain blank",
        )
    samples = []
    for key in dataset_keys:
        values = list(dict.fromkeys(r["sample_id"] for r in rows if r["dataset_artifact"] == key))
        if key in records:
            samples.extend(values or [key])
    visible_models = [key for key in model_keys if key in records]
    examples = {r["sample_id"]: r for r in rows}
    cells = {(r["model_artifact"], r["sample_id"]): r for r in rows}
    x = [
        escape(
            names.artifact("dataset", examples[s]["dataset_id"], examples[s]["dataset_revision"])
            + experiments.suffix(examples[s])
        )
        if s in examples
        else escape(names.artifact("dataset", records[s]["repository"], records[s]["revision"]))
        + "<br>Awaiting scored sample"
        for s in samples
    ]
    y = [
        escape(names.artifact("model", records[k]["repository"], records[k]["revision"]))
        for k in visible_models
    ]
    z, custom, text = [], [], []
    for model in visible_models:
        row_values, row_custom, row_text = [], [], []
        for sample in samples:
            cell = cells.get((model, sample))
            row_values.append(100 * cell["score"] if cell else None)
            row_custom.append([cell["point_id"], task] if cell else [None, task])
            row_text.append(f"{cell['score']:.1%}" if cell else "")
        z.append(row_values)
        custom.append(row_custom)
        text.append(row_text)
    figure.add_trace(
        go.Heatmap(
            x=x,
            y=y,
            z=z,
            customdata=custom,
            text=text,
            texttemplate="%{text}",
            colorscale=[[0, "#f5e8da"], [0.5, "#b4d7cd"], [1, "#087d68"]],
            zmin=0,
            zmax=100,
            hoverongaps=False,
            xgap=3,
            ygap=3,
            colorbar={"title": "Accuracy %"},
            hovertemplate="%{y}<br>%{x}<br>Accuracy: %{z:.1f}%<br>Click for run details<extra></extra>",
        )
    )
    figure.update_layout(
        height=max(440, 140 + 45 * len(y)),
        meta={"visible_measurements": [r["point_id"] for r in rows]},
    )
    figure.update_yaxes(autorange="reversed", type="category", automargin=True)
    return figure


def ranking_table(snapshot, model_keys, dataset_keys, task, protocol):
    names, experiments = names_for(snapshot), ExperimentNames(snapshot.get("coverage", []))
    rows = [
        r
        for r in measurement_rows(snapshot, task, protocol)
        if r["model_artifact"] in (model_keys or [])[:12]
        and r["dataset_artifact"] in (dataset_keys or [])[:8]
    ]
    if not rows:
        return html.P(
            "No task ranking yet. Completed, comparable scored pairs will populate this table.",
            className="muted",
        )
    return table(
        [
            "Dataset / evaluation",
            "Rank",
            "Model",
            "Task accuracy",
            "Passed / cases",
            "95% Wilson interval",
        ],
        [
            [
                names.artifact("dataset", r["dataset_id"], r["dataset_revision"])
                + experiments.suffix(r),
                f"{r['rank']} of {r['peers']}",
                names.artifact("model", r["model_id"], r["model_revision"]),
                f"{r['score']:.1%}",
                f"{r['passed']} / {r['total']}",
                f"{r['interval'][0]:.1%}–{r['interval'][1]:.1%}",
            ]
            for r in rank_rows(rows)
        ],
    )


def point_details(click, figure, snapshot):
    try:
        point_id, task = click["points"][0]["customdata"]
    except (TypeError, KeyError, IndexError, ValueError):
        return empty_state(
            "Inspect a scored point",
            "Click a plotted dot or heatmap cell to see dataset, model and evaluation details.",
        )
    allowed = (figure or {}).get("layout", {}).get("meta", {}).get("visible_measurements", [])
    row = next(
        (
            r
            for r in measurement_rows(snapshot, task)
            if r["point_id"] == point_id and point_id in allowed
        ),
        None,
    )
    if row is None:
        return empty_state(
            "No measured point selected",
            "This selection is unmeasured or no longer visible. Choose a point in the current chart.",
        )
    records = {r["entry_id"]: r for r in snapshot.get("records", [])}
    dataset, model = (
        records.get(row["dataset_artifact"], {}),
        records.get(row["model_artifact"], {}),
    )
    metadata = [
        ("Dataset", row["dataset_id"]),
        ("Dataset revision", row["dataset_revision"]),
        ("Dataset purpose", dataset.get("purpose", "Unreviewed")),
        ("Profiling", dataset.get("profile_status", "Unknown")),
        (
            "Dataset review",
            dataset.get("scope", "Scored source; consult the pinned source and protocol."),
        ),
        ("Model", row["model_id"]),
        ("Model revision", row["model_revision"]),
        ("Family", model.get("family_group", "Unreviewed")),
        ("Task", TASKS[task]),
        ("Accuracy", f"{row['score']:.1%} · {row['passed']}/{row['total']} cases"),
        ("95% Wilson interval", f"{row['interval'][0]:.1%}–{row['interval'][1]:.1%}"),
        ("Frozen sample", row["freeze_id"]),
        ("Scorer", row["scorer_id"]),
        ("Protocol", row["protocol_id"]),
        ("Imported collection", row["collection_id"]),
    ]
    return html.Div(
        [
            html.H3("Dataset & scored run"),
            html.Dl(
                [html.Div([html.Dt(k), html.Dd(str(v))]) for k, v in metadata], className="metadata"
            ),
            html.Div(
                [
                    source_link(dataset.get("source_url"), "Dataset source"),
                    source_link(model.get("source_url"), "Model source"),
                ],
                className="source-links",
            ),
            html.P(
                "This score covers the frozen subset, not the entire upstream dataset. Intervals describe sampling uncertainty; they do not establish model superiority or exclude training contamination.",
                className="footnote",
            ),
        ]
    )


def control(identifier, label, options=(), value=None, *, multi=False):
    return html.Div(
        [
            html.Label(label, htmlFor=identifier),
            dcc.Dropdown(
                id=identifier, options=list(options), value=value, multi=multi, clearable=multi
            ),
        ],
        className="filter-field",
    )


def graph(identifier):
    return dcc.Graph(
        id=identifier,
        figure=placeholder(base_figure("Awaiting selection"), "Awaiting scored results"),
        config={"displayModeBar": False, "responsive": True},
    )


def layout():
    return html.Div(
        [
            section_header("Analytical performance", "Explore measured tool-use performance"),
            html.P(id="performance-state", className="callout"),
            html.Div(
                [
                    control(
                        "perf-task",
                        "Task",
                        [{"label": v, "value": k} for k, v in TASKS.items()],
                        "overall",
                    ),
                    control(
                        "perf-protocol",
                        "Evaluation protocol",
                        [{"label": "All protocols · separate experiments", "value": "all"}],
                        "all",
                    ),
                ],
                className="performance-filters",
            ),
            html.P(
                "Model and dataset axes are categorical. Heatmap colors represent observed task accuracy; blank cells have no completed measurement. Agent tasks beyond these BFCL categories need a supported dataset and scorer.",
                className="muted",
            ),
            html.Article(
                [
                    html.P("Model profile", className="eyebrow"),
                    html.H3("One model, across datasets"),
                    control("perf-model", "Model checkpoint"),
                    graph("perf-model-chart"),
                    html.P(
                        "Each dot is a dataset version and frozen sample. Click a dot for dataset information. Error bars show 95% Wilson intervals; dataset difficulty differs, so scores are not pooled.",
                        className="footnote",
                    ),
                    html.Details(
                        [
                            html.Summary("Selected dataset and run"),
                            html.Div(id="perf-model-detail"),
                        ],
                        open=True,
                    ),
                ],
                className="panel",
            ),
            html.Article(
                [
                    html.P("Dataset profile", className="eyebrow"),
                    html.H3("One dataset, across models"),
                    control("perf-dataset", "Dataset version"),
                    graph("perf-dataset-chart"),
                    html.P(
                        "Dots retain their frozen-sample and protocol identities. Click a dot to inspect its model and dataset; comparisons require the same sample and protocol.",
                        className="footnote",
                    ),
                    html.Details(
                        [
                            html.Summary("Selected model and run"),
                            html.Div(id="perf-dataset-detail"),
                        ],
                        open=True,
                    ),
                ],
                className="panel",
            ),
            html.Article(
                [
                    html.P("Task-specific comparison", className="eyebrow"),
                    html.H3("Model × dataset performance"),
                    html.Div(
                        [
                            control("perf-matrix-models", "Models · choose up to 12", multi=True),
                            control(
                                "perf-matrix-datasets", "Datasets · choose up to 8", multi=True
                            ),
                        ],
                        className="performance-filters",
                    ),
                    graph("perf-task-chart"),
                    html.P(
                        "Each column is one dataset version, frozen sample and protocol. Ranks are within that column and the selected models; ties share a rank. Different datasets are not combined into a global leaderboard. A rank based on one model has no comparative evidence.",
                        className="footnote",
                    ),
                    html.Div(id="perf-rankings"),
                    html.Details(
                        [html.Summary("Selected pair and task"), html.Div(id="perf-task-detail")],
                        open=True,
                    ),
                ],
                className="panel",
            ),
        ]
    )


def register_callbacks(app):
    selectors = (
        "perf-model",
        "perf-dataset",
        "perf-protocol",
        "perf-matrix-models",
        "perf-matrix-datasets",
    )

    @app.callback(
        *[Output(key, prop) for key in selectors for prop in ("options", "value")],
        Input("catalog-snapshot", "data"),
        *[State(key, "value") for key in selectors],
    )
    def initialize(snapshot, model, dataset, protocol, matrix_models, matrix_datasets):
        snapshot = snapshot or {}
        model_options, dataset_options = (
            options_for(snapshot, "model"),
            options_for(snapshot, "dataset"),
        )
        protocols = {r["protocol_id"]: r["scorer_id"] for r in measurement_rows(snapshot)}
        protocol_options = [{"label": "All protocols · separate experiments", "value": "all"}] + [
            {"label": f"{scorer} · protocol {index + 1}", "value": key}
            for index, (key, scorer) in enumerate(sorted(protocols.items()))
        ]

        def choose(options, current):
            values = {o["value"] for o in options}
            return current if current in values else options[0]["value"] if options else None

        def choose_many(options, current, limit):
            values = {o["value"] for o in options}
            kept = [v for v in current or [] if v in values]
            return kept if current is not None else [o["value"] for o in options[:limit]]

        return (
            model_options,
            choose(model_options, model),
            dataset_options,
            choose(dataset_options, dataset),
            protocol_options,
            choose(protocol_options, protocol),
            model_options,
            choose_many(model_options, matrix_models, 10),
            dataset_options,
            choose_many(dataset_options, matrix_datasets, 3),
        )

    @app.callback(
        Output("perf-model-chart", "figure"),
        Output("perf-dataset-chart", "figure"),
        Output("perf-task-chart", "figure"),
        Output("perf-rankings", "children"),
        Output("performance-state", "children"),
        Input("catalog-snapshot", "data"),
        Input("perf-model", "value"),
        Input("perf-dataset", "value"),
        Input("perf-task", "value"),
        Input("perf-protocol", "value"),
        Input("perf-matrix-models", "value"),
        Input("perf-matrix-datasets", "value"),
    )
    def render(snapshot, model, dataset, task, protocol, matrix_models, matrix_datasets):
        snapshot = snapshot or {}
        task = task or "overall"
        protocol = protocol or "all"
        count = len(measurement_rows(snapshot, task, protocol))
        note = (
            f"{count} completed scored measurement(s) available for this task/protocol. Charts update when validated results are imported."
            if count
            else "Awaiting completed scored results. These are live analytical placeholders; no example scores or rankings are shown."
        )
        if snapshot.get("evaluation_evidence_state") != "ready":
            note = "Scored evidence is unavailable. Charts remain empty until the result database can be read."
        if len(matrix_models or []) > 12 or len(matrix_datasets or []) > 8:
            note += (
                " The matrix displays the first 12 selected models and first 8 selected datasets."
            )
        return (
            scatter_figure(snapshot, "model", model, task, protocol),
            scatter_figure(snapshot, "dataset", dataset, task, protocol),
            matrix_figure(snapshot, matrix_models, matrix_datasets, task, protocol),
            ranking_table(snapshot, matrix_models, matrix_datasets, task, protocol),
            note,
        )

    def register_detail(chart, detail):
        @app.callback(
            Output(detail, "children"),
            Input(chart, "clickData"),
            Input(chart, "figure"),
            State("catalog-snapshot", "data"),
        )
        def inspect_point(click, figure, snapshot):
            return point_details(click, figure, snapshot or {})

    for chart, detail in (
        ("perf-model-chart", "perf-model-detail"),
        ("perf-dataset-chart", "perf-dataset-detail"),
        ("perf-task-chart", "perf-task-detail"),
    ):
        register_detail(chart, detail)
