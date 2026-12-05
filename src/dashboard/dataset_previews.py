"""Human-readable generic content previews without relabeling samples as full validation."""

from dash import html

from src.dashboard.views import date_text, number, source_link, table

PREVIEW_LABELS = {
    "sample_profiled": "Sample profiled · unverified",
    "schema_preview": "Schema preview · rows deferred",
    "deferred": "Preview deferred",
    "error": "Preview failed · retry needed",
    "existing_full_profile": "Existing full-file profile",
}
REASONS = {
    "dataset_read_budget": "The content exceeded this dataset’s download/time limit.",
    "run_byte_budget": "The bundle’s total download limit was reached.",
    "server_ignored_range": "The server did not honor a bounded byte-range request.",
    "parquet_row_group_memory_limit": "The first Parquet row group exceeded the memory limit.",
    "json_object_requires_complete_file": "This JSON container needs a complete download before its rows can be parsed.",
    "ReadTimeout": "The source did not respond within the network timeout.",
    "HfHubHTTPError": "The Hub API returned an HTTP error; a later paced refresh will retry it.",
    "RepositoryNotFoundError": "The repository is no longer anonymously available at this source identity.",
    "HTTPError": "The source returned an HTTP error; a later refresh will retry it.",
    "JSONDecodeError": "The JSON content could not be parsed as a supported row container.",
    "ArrowInvalid": "The Parquet structure could not be parsed.",
    "response_byte_limit": "The response exceeded its requested byte range.",
}

TYPE_LABELS = {
    "str": "Text",
    "int": "Integer",
    "float": "Decimal",
    "bool": "True/false",
    "list": "List",
    "dict": "Object",
    "bytes": "Binary",
}


def preview_details(row):
    preview = row.get("content_preview")
    if not preview:
        return None
    metrics = preview.get("metrics")
    files = preview.get("files", [])
    metadata_columns = sorted({c for f in files for c in f.get("columns", [])})
    return html.Div(
        [
            html.H3("Content preview & sample diagnostics"),
            html.P(PREVIEW_LABELS.get(preview["status"], preview["status"])),
            html.P(preview.get("reason")),
            html.P(
                "Preview inventory updated: " + date_text(row.get("preview_observed_at")),
                className="muted",
            ),
            html.P(
                "Earlier successful evidence is retained. Latest attempt: "
                + PREVIEW_LABELS.get(
                    preview["latest_attempt"]["status"], preview["latest_attempt"]["status"]
                )
                + ". Reason: "
                + str(preview["latest_attempt"].get("reason"))
                + "."
            )
            if preview.get("latest_attempt")
            else None,
            html.Div(
                [
                    html.P(
                        f"{number(metrics['sample_rows'])} parsed sample rows · {number(metrics['object_rows'])} object rows · {number(metrics['non_object_rows'])} other values · {number(metrics['parse_errors_in_prefix'])} parse errors in the inspected prefix."
                    ),
                    table(
                        ["Sample diagnostic", "Value", "Denominator / meaning"],
                        [
                            [
                                "Repeated records",
                                number(metrics["duplicate_record_rows"]),
                                f"Additional occurrences among {number(metrics['object_rows'])} object rows",
                            ],
                            [
                                "Recognized initial inputs",
                                number(metrics["recognized_input_rows"]),
                                "Rows matching supported message/question/prompt field patterns",
                            ],
                            [
                                "Repeated initial inputs",
                                number(metrics["duplicate_initial_input_rows"]),
                                "Additional occurrences among recognized inputs; unknown if none recognized",
                            ],
                            [
                                "Input characters · p95",
                                number(metrics["initial_input_characters"]["p95"], 1),
                                f"{number(metrics['initial_input_characters']['n'])} recognized inputs",
                            ],
                            [
                                "Input tokens · p95",
                                number(metrics["initial_input_tokens"]["p95"], 1),
                                f"{number(metrics['initial_input_tokens']['n'])} inputs measured with the pinned profiling tokenizer",
                            ],
                        ],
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
                            for c in metrics["columns"]
                        ],
                    ),
                    html.P(
                        "Missing means a field is absent, null or an empty string. Counts describe this sample only. Columns are shortened to the first 100 names.",
                        className="footnote",
                    ),
                ]
            )
            if metrics
            else html.P(
                "Row-level missingness, repetition and text-length statistics are unavailable for this preview. Available file metadata is shown below."
            ),
            html.P("Columns read from file metadata: " + ", ".join(metadata_columns))
            if metadata_columns
            else None,
            table(
                [
                    "Selected source file",
                    "Inspected sample rows",
                    "Rows in file footer",
                    "Outcome / limit",
                ],
                [
                    [
                        source_link(f["url"], f["path"]),
                        number(f.get("sampled_rows")),
                        number(f.get("file_rows_from_footer")),
                        REASONS.get(f.get("reason"), f.get("reason") or f["status"]),
                    ]
                    for f in files
                ],
            )
            if files
            else None,
            html.P(
                "File-footer counts describe individual source files, not the whole dataset. Sampling uses the first available rows from selected files and is nonrandom. A successful preview does not validate the full schema, verify answers, establish task relevance, or mark a model/dataset evaluated.",
                className="footnote",
            ),
            html.P(
                "Input patterns are generic diagnostics. Token lengths omit model chat templates; unrecognized or oversized inputs are excluded from token measurements. Compare these sample measurements separately from the reviewed full-file profiles.",
                className="footnote",
            ),
            html.P(
                ["Preview run: ", html.Code(row.get("preview_run_id", "Unknown"))],
                className="dataset-revision",
            ),
        ],
        className="dataset-content-preview",
    )
