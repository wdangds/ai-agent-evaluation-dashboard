"""Small neutral components shared across catalog and performance pages."""

import plotly.graph_objects as go
from dash import dash_table, dcc, html
from dash.dash_table.Format import Format, Scheme


def data_table(
    identifier,
    columns,
    data=(),
    *,
    page_size=15,
    merge_duplicate_headers=False,
    link_target="_blank",
):
    return dash_table.DataTable(
        id=identifier,
        data=list(data),
        columns=columns,
        merge_duplicate_headers=merge_duplicate_headers,
        page_size=page_size,
        page_action="native",
        filter_action="native",
        sort_action="native",
        sort_mode="multi",
        style_table={"overflowX": "auto"},
        style_cell={
            "textAlign": "left",
            "fontFamily": "system-ui, sans-serif",
            "fontSize": 14,
            "padding": "10px",
            "maxWidth": "320px",
            "minWidth": "120px",
            "whiteSpace": "normal",
        },
        style_header={"fontWeight": "600"},
        style_cell_conditional=[{"if": {"column_id": "name"}, "minWidth": "200px"}],
        markdown_options={"link_target": link_target, "html": False},
        export_format="none",
    )


def score_column(label, key):
    return {
        "name": label,
        "id": key,
        "type": "numeric",
        "format": Format(precision=1, scheme=Scheme.fixed, nully="N/A"),
    }


def stat_strip(values):
    return html.Dl(
        [
            html.Div([html.Dt(label), html.Dd("N/A" if value is None else f"{value:,}")])
            for label, value in values
        ],
        className="summary-strip",
    )


def figure(title="", x="", y=""):
    result = go.Figure()
    result.update_layout(
        template="none",
        title=title or None,
        height=420,
        font={"family": "system-ui, sans-serif", "size": 13},
        margin={"l": 65, "r": 25, "t": 45, "b": 85},
        xaxis_title=x or None,
        yaxis_title=y or None,
    )
    return result


def graph(identifier):
    return html.Div(
        dcc.Graph(
            id=identifier, figure=figure(), config={"displayModeBar": False, "responsive": True}
        ),
        className="chart-scroll",
    )


def pie_distribution(values, title):
    """Compact categorical shares with full labels and counts available on hover."""
    result = figure(title)
    if not any(count for _, count in values):
        result.add_annotation(text="No recorded metadata", showarrow=False)
    else:
        palette = ["#2563eb", "#0d9488", "#ea580c", "#7c3aed", "#db2777", "#ca8a04"]
        labels = [label if len(label) <= 24 else label[:21] + "…" for label, _ in values]
        labels = ["Other groups" if label == "Other" else label for label in labels]
        for index, label in enumerate(labels.copy()):
            if labels.count(label) > 1:
                labels[index] = f"{label} ({index + 1})"
        result.add_pie(
            labels=labels,
            values=[count for _, count in values],
            customdata=[label for label, _ in values],
            sort=False,
            textinfo="percent",
            textposition="inside",
            insidetextorientation="horizontal",
            marker={
                "colors": [
                    "#9ca3af"
                    if label == "N/A"
                    else "#cbd5e1"
                    if label == "Other"
                    else palette[index % len(palette)]
                    for index, (label, _) in enumerate(values)
                ],
                "line": {"color": "white", "width": 2},
            },
            hovertemplate="%{customdata}<br>%{value:,} checkpoints · %{percent}<extra></extra>",
        )
    result.update_layout(
        height=440,
        title={"text": title, "x": 0.02, "font": {"size": 17}},
        margin={"l": 15, "r": 15, "t": 55, "b": 115},
        uniformtext={"minsize": 12, "mode": "hide"},
        legend={"orientation": "h", "x": 0, "y": -0.08, "yanchor": "top", "font": {"size": 11}},
    )
    result.update_xaxes(visible=False)
    result.update_yaxes(visible=False)
    return result


def control(identifier, label, options, value="all", *, multi=False):
    return html.Div(
        [
            html.Label(label, htmlFor=identifier),
            dcc.Dropdown(id=identifier, options=options, value=value, multi=multi, clearable=multi),
        ],
        className="filter-field",
    )
