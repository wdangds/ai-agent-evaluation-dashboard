"""Evidence-only explanations of unavailable measurements; never fill numeric gaps."""

from collections import Counter

MEASUREMENTS = {
    "rows": "Rows scanned",
    "tokens": "Input tokens · p95",
    "duplicates": "Repeated-input rate",
}


def diagnosis(category, code, explanation, action):
    return dict(category=category, code=code, explanation=explanation, action=action)


def scan_diagnosis(attempt):
    """An error name alone cannot prove deletion, authorization failure or bad source data."""
    reason = attempt.get("reason") or "not_attempted"
    lower = reason.lower()
    if "github source retains reviewed selected-file" in lower:
        return diagnosis(
            "unsupported_source",
            "repository_manifest_unsupported",
            "The passive repository-wide scanner does not cover this GitHub source; reviewed selected-file evidence is retained.",
            "Use the existing selected-file pipeline; do not replace its measurements with generic manifest coverage.",
        )
    if "gated" in lower or "private" in lower or reason == "GatedRepoError":
        return diagnosis(
            "access_restriction",
            "restricted_source",
            "The source requires access not available to this anonymous worker.",
            "Obtain source approval and authorized access before rescanning; do not bypass the gate.",
        )
    if reason == "RepositoryNotFoundError":
        return diagnosis(
            "source_unavailable",
            reason,
            "The pinned repository was unavailable to the worker. This error does not distinguish deletion, renaming and private access.",
            "Check the pinned source identity and permitted access; retain the old evidence until verified.",
        )
    if "no supported non-metadata" in lower or reason == "unsupported_json_container":
        return diagnosis(
            "unsupported_source",
            "unsupported_files" if "no supported" in lower else reason,
            "No supported row files were selected, or the JSON container is unsupported. Excluded metadata and executable loaders are not scanned as task rows.",
            "Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured.",
        )
    if "limit" in lower or "budget" in lower or reason == "server_ignored_range":
        return diagnosis(
            "resource_limit",
            reason,
            "The recorded scan exceeded a download, inventory, time, record-size or memory bound.",
            "Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker.",
        )
    if reason in {
        "IncompleteJSONError",
        "JSONDecodeError",
        "ArrowInvalid",
        "UnicodeEncodeError",
        "UnicodeDecodeError",
    }:
        return diagnosis(
            "scan_failure",
            reason,
            "Parsing or text encoding failed. The recorded exception alone cannot establish whether the source or adapter is responsible; incomplete files are rolled back.",
            "Reproduce the failing pinned file in isolation, inspect its format/encoding and repair the adapter or source before retrying.",
        )
    if reason in {"ReadTimeout", "HTTPError", "HfHubHTTPError", "ConnectionError"}:
        return diagnosis(
            "source_error",
            reason,
            "A network or Hub request failed; the exception does not establish a permanent access restriction.",
            "Retry with the existing paced worker; inspect HTTP status and source identity if it persists.",
        )
    if attempt.get("status") in {
        "full_profiled",
        "full_profiled_with_findings",
        "sample_profiled",
        "existing_full_profile",
    }:
        return diagnosis(
            "completed",
            "recorded_evidence",
            "Profiling evidence is recorded in its stated scope.",
            "Retain the scope; a sample or selected file is not a repository-wide scan.",
        )
    return diagnosis(
        "pending_review",
        reason,
        "No sufficiently specific scan diagnosis is recorded.",
        "Inspect the recorded file outcomes or schedule the normal profiling pipeline; do not infer a measurement.",
    )


def measurement_availability(unit):
    """Keep absence of access, absence of recognized inputs and skipped tokens separate."""
    metrics = unit["metrics"]
    row = unit.get("discovery_row") or {}
    preview = row.get("content_preview") or {}
    observed = preview.get("metrics") or {}
    generic = "discovery_row" in unit
    denominator = (
        metrics.get("duplicate_input_denominator") if generic else metrics.get("rows_seen")
    )
    repeats = metrics.get("duplicate_initial_input_rows")
    values = {
        "rows": metrics.get("rows_seen"),
        "tokens": (metrics.get("distributions", {}).get("initial_input_tokens") or {}).get("p95"),
        "duplicates": repeats / denominator * 100 if repeats is not None and denominator else None,
    }
    scan = scan_diagnosis(preview)
    # Schema previews retain the precise bound on individual files, not on the parent status.
    if preview.get("status") == "schema_preview":
        scan = next((scan_diagnosis(f) for f in preview.get("files", []) if f.get("reason")), scan)
    result = {}
    for key, value in values.items():
        if value is not None:
            result[key] = {"available": True, "category": "measured", "code": "recorded_value"}
            continue
        if values["rows"] is None and scan["category"] != "completed":
            why = scan
        elif values["rows"] == 0:
            why = diagnosis(
                "no_observations",
                "zero_scanned_rows",
                "No rows are recorded in this scan scope; there is no input denominator.",
                "Check scan completion before treating the source as empty.",
            )
        elif generic and observed.get("recognized_input_rows") == 0:
            decision = (row.get("documentation_review") or {}).get("decision")
            outside = decision in {"artifact_only", "out_of_scope"}
            why = diagnosis(
                "not_applicable" if outside else "unsupported_input",
                "no_recognized_initial_inputs",
                "No initial inputs were recognized in the recorded rows. "
                + (
                    "The documentation review classifies this source as artifacts or outside the task scope."
                    if outside
                    else "This is a recognition gap, not proof that the source contains no usable tasks."
                ),
                "Keep task-input metrics unavailable for this reviewed purpose."
                if outside
                else "Review observed columns and a pinned example; define the initial input and tool context before adding an adapter and rescanning.",
            )
        elif key == "tokens" and observed.get("token_measurement_skipped_rows"):
            chars = observed.get("initial_input_characters") or {}
            long_single = (
                observed.get("recognized_input_rows") == 1
                and observed.get("token_measurement_skipped_rows") == 1
                and chars.get("n") == 1
                and (chars.get("max") or 0) > 100_000
            )
            why = diagnosis(
                "resource_limit" if long_single else "token_measurement_skipped",
                "input_character_limit" if long_single else "token_skips_recorded",
                "The sole recognized input exceeds the 100,000-character tokenization cap."
                if long_single
                else "Recognized inputs were skipped during tokenization; older evidence combines missing-tokenizer and input-length skips.",
                "Retain the repetition measurement. Review tokenization separately; do not truncate inputs silently or invent token lengths.",
            )
        else:
            why = diagnosis(
                "not_measured",
                "measurement_not_recorded",
                "The value or its required denominator was not recorded.",
                "Check the profiler/tokenizer configuration and rescan only after the measurement method is defined.",
            )
        result[key] = {"available": False, **why}
    return result


def missing_summary(profiles):
    """One primary reason per missing value: each metric reconciles to completeness."""
    counts = Counter(
        (key, value["category"], value["code"], value["explanation"], value["action"])
        for p in profiles
        for key, value in p["measurement_availability"].items()
        if not value["available"]
    )
    return [
        dict(metric=k, category=c, code=code, profiles=n, explanation=e, action=a)
        for (k, c, code, e, a), n in sorted(counts.items())
    ]
