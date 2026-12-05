"""Shared readable labels for dataset profiling evidence."""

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
