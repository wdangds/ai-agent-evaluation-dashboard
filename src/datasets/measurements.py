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


AUDIT_CHECK_LABELS = {
    "records": "Record structure",
    "duplicates": "Record duplicates",
    "conversations": "Conversation structure",
    "tools": "Tool schemas",
    "references": "Tool-call references",
}
AUDIT_STATES = {
    "checked": "Checked",
    "partial": "Partly checked",
    "unavailable": "Unsupported / unavailable",
    "not_applicable": "Not applicable in scanned rows",
    "not_measured": "Not measured",
}
# Known incompatibilities are coverage limitations, not proof of defective source data.
UNSUPPORTED_FINDINGS = {
    "unknown_message_role",
    "schema_reference_unsupported",
    "parameter_schema_dialect_unsupported",
    "schema_draft_unsupported",
    "unsupported_tools_container",
    "unsupported_chat_structure",
    "unsupported_user_content",
}


def audit_checks(audit):
    """Describe per-check applicability without treating old missing counters as zero.

    Checked means the check ran, including when it detected a problem. Eligibility
    and denominators describe only inspected files, never unscanned source rows.
    """
    counts = audit.get("counts") or {}
    total = counts.get("rows")
    tools_checked = counts.get("tool_schema_checked_rows")
    if tools_checked is not None:
        tools_checked = max(0, tools_checked - counts.get("tool_schema_unavailable_rows", 0))
    conversations_checked = counts.get("conversation_inspected_rows")
    if conversations_checked is not None:
        conversations_checked = max(
            0, conversations_checked - counts.get("conversation_unavailable_rows", 0)
        )
    references_present = counts.get("call_reference_present_rows")
    if (
        references_present == 0
        and counts.get("reference_format_unsupported_rows", 0)
        and counts.get("tool_definition_present_rows", 0)
    ):
        # Unparsed answers alongside tools may be native calls or valid direct replies.
        # Their applicability is unknown until a compatible adapter establishes it.
        references_present = None
    values = {
        "records": (total, total, counts.get("non_object_rows")),
        "duplicates": (
            total,
            total if "duplicate_record_rows" in counts else None,
            counts.get("duplicate_record_rows"),
        ),
        "conversations": (
            counts.get("conversation_present_rows"),
            conversations_checked,
            counts.get("conversation_findings_rows"),
        ),
        "tools": (
            counts.get("tool_definition_present_rows", 0) if total else None,
            tools_checked,
            counts.get("tool_schema_findings_rows"),
        ),
        "references": (
            references_present,
            counts.get("call_reference_fully_checked_rows"),
            counts.get("reference_with_structural_findings_rows"),
        ),
    }
    checks = {}
    for key, (eligible, checked, findings) in values.items():
        status = (
            "not_measured"
            if not total
            else "unavailable"
            if eligible is None
            else "not_applicable"
            if eligible == 0
            else "unavailable"
            if not checked
            else "partial"
            if checked < eligible
            else "checked"
        )
        checks[key] = {
            "label": AUDIT_CHECK_LABELS[key],
            "status": status,
            "eligible_rows": eligible,
            "checked_rows": checked,
            "finding_rows": findings,
        }
    return checks


def audit_finding_groups(audit):
    """Keep data findings, repetition, unsupported checks and resource limits distinct.

    Counts are occurrences and may overlap; they are not a dataset quality score.
    """
    groups = {
        "Data findings": {},
        "Repeated records": {},
        "Unsupported checks": {},
        "Resource limits": {},
    }
    for key, value in (audit.get("issues") or {}).items():
        group = (
            "Unsupported checks"
            if key in UNSUPPORTED_FINDINGS or "unsupported" in key
            else "Resource limits"
            if "limit" in key
            else "Data findings"
        )
        if value:
            groups[group][key] = value
    counts = audit.get("counts") or {}
    for key in ("non_object_rows", "parse_errors"):
        if counts.get(key):
            groups["Data findings"][key] = counts[key]
    if counts.get("duplicate_record_rows"):
        groups["Repeated records"]["duplicate_record_rows"] = counts["duplicate_record_rows"]
    return groups
