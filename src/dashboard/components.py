"""Small neutral components shared across catalog and performance pages."""

import plotly.graph_objects as go
from dash import dash_table, dcc, html
from dash.dash_table.Format import Format, Scheme


def data_table(identifier, columns, data=(), *, page_size=15, merge_duplicate_headers=False):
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
        markdown_options={"link_target": "_blank", "html": False},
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


def distribution(values, title, x_title):
    result = figure(title, x_title, "Models")
    if values:
        result.add_bar(x=[v[0] for v in values], y=[v[1] for v in values])
    else:
        result.add_annotation(text="No recorded metadata", showarrow=False)
    return result


def control(identifier, label, options, value="all", *, multi=False):
    return html.Div(
        [
            html.Label(label, htmlFor=identifier),
            dcc.Dropdown(id=identifier, options=options, value=value, multi=multi, clearable=multi),
        ],
        className="filter-field",
    )
