"""Human-readable generic content previews without relabeling samples as full validation."""

from dash import html

from src.dashboard.views import date_text, number, source_link, table

PREVIEW_LABELS = {
    "full_profiled": "Full manifest profiled · unverified",
    "full_profiled_with_findings": "Full manifest profiled · parse findings",
    "sample_profiled": "Sample profiled · unverified",
    "schema_preview": "Schema preview · rows deferred",
    "deferred": "Preview deferred",
    "error": "Preview failed · retry needed",
    "existing_full_profile": "Existing full-file profile",
}
REASONS = {
    "dataset_size_limit": "The complete manifest exceeds the automatic worker’s per-dataset download limit; no full coverage is claimed.",
    "file_size_limit": "A source file exceeds the automatic worker’s temporary disk limit.",
    "dataset_time_limit": "The full scan did not finish within this dataset’s time budget; it will retry automatically.",
    "run_time_limit": "The weekly worker reached its time budget; incomplete datasets retry automatically.",
    "repository_tree_limit": "The repository tree exceeded the inventory limit; full coverage could not be established.",
    "decompressed_size_limit": "A compressed source exceeded the decompressed-content limit.",
    "unsupported_json_container": "This JSON container is not a root array, row object, or supported split-array container.",
    "dataset_read_budget": "The content exceeded this dataset’s download/time limit.",
    "run_byte_budget": "The bundle’s total download limit was reached.",
    "server_ignored_range": "The server did not honor a bounded byte-range request.",
    "parquet_row_group_memory_limit": "A Parquet row group exceeded the memory limit.",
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


def preview_details(row, *, compact=False):
    preview = row.get("content_preview")
    if not preview:
        return None
    metrics = preview.get("metrics")
    files = preview.get("files", [])
    displayed_files = files[:50]
    file_count = preview.get("file_outcome_count", len(files))
    full_mode = preview.get("coverage") in {
        "full_manifest_attempt",
        "all_rows_all_supported_manifest_files",
    }
    complete = preview.get("complete_scan") is True
    count_key = "rows_scanned" if full_mode else "sample_rows"
    error_key = "parse_errors" if full_mode else "parse_errors_in_prefix"
    metadata_columns = sorted({c for f in files for c in f.get("columns", [])})
    return html.Div(
        [
            html.H3(
                "Source files & scan coverage"
                if compact
                else "Full data-file profiling"
                if full_mode
                else "Content preview & sample diagnostics"
            ),
            html.P(PREVIEW_LABELS.get(preview["status"], preview["status"])),
            html.P(REASONS.get(preview.get("reason"), preview.get("reason"))),
            html.P(
                f"{preview.get('scanned_file_count', sum(f.get('entire_file_scanned') is True for f in files))} / {preview.get('manifest_file_count', 0)} manifest files scanned to the end. "
                f"{preview.get('excluded_file_count', len(preview.get('excluded_files', [])))} metadata/result files excluded; "
                f"{preview.get('unsupported_file_count', len(preview.get('unsupported_files', [])))} unsupported files remain outside this scope. "
                + (
                    "All rows in the supported-file manifest were processed."
                    if complete
                    else "This attempt is incomplete; measurements below describe only the rows reached."
                )
            )
            if full_mode
            else None,
            html.P(
                "Profile evidence updated: "
                + date_text(preview.get("evidence_observed_at", row.get("preview_observed_at"))),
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
                        f"{number(metrics[count_key])} parsed {'rows' if full_mode else 'sample rows'} · {number(metrics['object_rows'])} object rows · {number(metrics['non_object_rows'])} other values · {number(metrics[error_key])} parse errors {'across scanned files' if full_mode else 'in the inspected prefix'}."
                    ),
                    None
                    if compact
                    else table(
                        [
                            "Data diagnostic" if full_mode else "Sample diagnostic",
                            "Value",
                            "Denominator / meaning",
                        ],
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
                        "Missing means a field is absent, null or an empty string. Counts describe all scanned object rows; incomplete scans are labeled above."
                        if full_mode
                        else "Missing means a field is absent, null or an empty string. Counts describe this sample only. Columns are shortened to the first 100 names.",
                        className="footnote",
                    ),
                ]
            )
            if metrics
            else html.P(
                "Row-level missingness, repetition and text-length statistics are unavailable for this preview. Available file metadata is shown below."
            ),
            html.P("Columns read from displayed file metadata: " + ", ".join(metadata_columns))
            if metadata_columns
            else None,
            table(
                [
                    "Selected source file",
                    "Rows scanned" if full_mode else "Inspected sample rows",
                    "Rows in file footer",
                    "Outcome / limit",
                ],
                [
                    [
                        source_link(f["url"], f["path"]),
                        number(f.get("rows_scanned" if full_mode else "sampled_rows")),
                        number(f.get("file_rows_from_footer")),
                        REASONS.get(f.get("reason"), f.get("reason") or f["status"]),
                    ]
                    for f in displayed_files
                ],
            )
            if files
            else None,
            html.P(
                f"Showing the first {len(displayed_files)} of {file_count} file outcomes. Statistics above include every completed manifest file; full file evidence is retained in the pipeline report.",
                className="footnote",
            )
            if file_count > len(displayed_files)
            else None,
            html.P(
                "Full coverage refers to all rows in the recorded supported-file manifest. Alternate exports and configurations can repeat examples; counts are physical records, not independent benchmark cases. Unsupported files and excluded metadata are listed in the sealed report. Full scanning does not verify answers, establish task relevance, or mark a model/dataset evaluated."
                if full_mode
                else "File-footer counts describe individual source files, not the whole dataset. Sampling uses the first available rows from selected files and is nonrandom. A successful preview does not validate the full schema, verify answers, establish task relevance, or mark a model/dataset evaluated.",
                className="footnote",
            ),
            html.P(
                "Input patterns are generic diagnostics. Token lengths omit model chat templates; unrecognized or oversized inputs are excluded from token measurements. Compare these generic measurements separately from schema-specific validation in the reviewed profiling bundle.",
                className="footnote",
            ),
            html.P(
                ["Preview run: ", html.Code(row.get("preview_run_id", "Unknown"))],
                className="dataset-revision",
            ),
        ],
        className="dataset-content-preview",
    )
