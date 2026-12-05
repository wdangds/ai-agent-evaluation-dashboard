"""CSV exports retain reproducible profile identities outside the main interface."""

import csv
import io


def comparison_csv(units):
    output = io.StringIO()
    columns = [
        "canonical_dataset",
        "file",
        "purpose",
        "status",
        "rows_seen",
        "valid_rows",
        "invalid_rows",
        "duplicate_initial_input_rows",
        "duplicate_record_rows",
        "reference_coverage",
        "reference_present_rows",
        "reference_kind",
        "initial_input_tokens_p95",
        "revision",
        "profile_id",
        "measurement_scope",
        "profile_kind",
        "duplicate_input_denominator",
        "member_repository",
    ]
    writer = csv.DictWriter(output, fieldnames=columns)
    writer.writeheader()
    for unit in units:
        metrics = unit["metrics"]
        row = {key: metrics.get(key) for key in columns if key in metrics}
        row.update(
            canonical_dataset=unit["canonical_id"],
            file=unit["unit_key"],
            purpose=unit.get("purpose"),
            status=unit.get("status"),
            initial_input_tokens_p95=metrics.get("distributions", {})
            .get("initial_input_tokens", {})
            .get("p95"),
            revision=unit["spec"].get("revision"),
            profile_id=unit["profile_id"],
            member_repository=unit.get("member_repository")
            or (unit.get("discovery_row") or {}).get("repository"),
            reference_kind=unit["spec"].get("reference_kind"),
            measurement_scope=unit.get("coverage"),
            profile_kind="generic_discovery" if "discovery_row" in unit else "reviewed_file",
            duplicate_input_denominator=metrics.get("duplicate_input_denominator")
            if "discovery_row" in unit
            else metrics.get("rows_seen"),
        )
        writer.writerow(row)
    return output.getvalue()
