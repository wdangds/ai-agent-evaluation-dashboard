"""BFCL-style publisher collection overview and scoped, reproducible analysis."""

from dash import html

from src.dashboard.catalog import STATUS
from src.dashboard.data import PURPOSES
from src.dashboard.dataset_group_analysis import analyze_collection
from src.dashboard.dataset_groups import evidence_rank
from src.dashboard.names import ExperimentNames, names_for
from src.dashboard.provenance import run_details
from src.dashboard.views import count_text, number, source_link, table


def collection_checks(analysis):
    counts = analysis["quality_counts"]
    reviewed = counts.get(0, 0) + counts.get(1, 0)
    full = counts.get(2, 0)
    other = analysis["repositories"] - reviewed - full
    return f"{reviewed} reviewed · {full} full scans · {other} other/pending"


def collection_profile(snapshot, group):
    # Reuse the individual-profile vocabulary without changing metadata ingestion.
    from src.dashboard.datasets import LANGUAGES, TASKS, text_values

    analysis = analyze_collection(snapshot, group)
    names = names_for(snapshot)
    experiments = ExperimentNames(snapshot.get("dataset_coverage", []))
    selected = {r["entry_id"] for r in analysis["representatives"]}
    members = sorted(
        group["members"],
        key=lambda r: (evidence_rank(r), r["repository"].casefold(), r["revision"]),
    )

    def declarations(field):
        values = []
        for row in members:
            reported = row.get(field)
            values.extend(reported if isinstance(reported, list) else [reported])
        return sorted({value for value in values if isinstance(value, str) and value})

    return html.Article(
        [
            html.P("Publisher collection", className="eyebrow"),
            html.H2(group["owner"] + " · datasets"),
            html.P(group["provider"] + " publisher / namespace", className="muted"),
            html.P(
                "Related by publishing account. Shared ownership does not establish the same task, independent examples, or common licensing."
            ),
            html.Div(
                [
                    html.Article(
                        [html.P(label), html.Strong(number(value)), html.Span(note)],
                        className="stat-card",
                    )
                    for value, label, note in (
                        (analysis["repositories"], "Member datasets", "Distinct repositories"),
                        (
                            analysis["versions"],
                            "Recorded versions",
                            "Immutable identities retained",
                        ),
                        (
                            analysis["evaluated_repositories"],
                            "Datasets evaluated",
                            "At least one imported complete scored run",
                        ),
                        (
                            analysis["complete_model_versions"],
                            "Evaluated model versions",
                            "Unique checkpoints across members",
                        ),
                    )
                ],
                className="stat-grid",
            ),
            html.H3("What it contains"),
            html.P(
                f"{count_text(analysis['repositories'], 'dataset')} from {group['owner']}. {collection_checks(analysis)}. Select a member profile below to inspect its evidence."
            ),
            table(
                ["Publisher declarations", "Reported values"],
                [
                    ["Languages", text_values(declarations("languages_reported"), LANGUAGES)],
                    ["Task categories", text_values(declarations("tasks_reported"), TASKS)],
                    ["Licenses across members", text_values(declarations("license_reported"))],
                ],
            ),
            html.P(
                "Declarations are combined for browsing; they do not apply to every member. Individual versions keep their own metadata, access terms and license declarations.",
                className="footnote",
            ),
            html.H3("Aggregate analysis · separated by measurement scope"),
            html.P(
                "One revision per repository contributes to this analysis. Preference: reviewed file schemas, complete manifests, samples, partial scans, then metadata. Ties use the latest metadata observation and a stable identity. An older profiled revision can be selected ahead of an unprofiled update."
            ),
            table(
                [
                    "Evidence / scope",
                    "Purpose",
                    "Profiles with row counts",
                    "Physical rows observed",
                    "Within-profile repeats / eligible inputs",
                    "Repeat rate",
                ],
                [
                    [
                        html.Div(
                            [
                                html.Strong(b["kind"]),
                                html.Span(b["scope"].replace("_", " "), className="cell-subtitle"),
                            ]
                        ),
                        PURPOSES.get(b["purpose"], "Unreviewed"),
                        f"{b['measured_profiles']} / {b['profiles']}",
                        number(b["rows"]),
                        f"{number(b['repeated_inputs'])} / {number(b['eligible_inputs'])} ({count_text(b['repeat_profiles'], 'profile')})",
                        f"{b['repeat_rate']:.1%}"
                        if b["repeat_rate"] is not None
                        else "Not measured",
                    ]
                    for b in analysis["scopes"]
                ],
            ),
            html.P(
                "Full, partial and nonrandom sample counts remain separate. Rows are physical records and can repeat across exports or repositories. Repeat rates sum stored within-profile counts over eligible inputs in the same scope; duplication between profiles or datasets is unmeasured. Reviewed files use scanned rows; generic profiles use recognized inputs. Missing measurements stay unknown.",
                className="footnote",
            ),
            html.H3("Length & repetition comparisons"),
            html.P(
                "The charts below compare member profiles. Token p95 values retain their own observation counts and measurement scopes; percentiles are never averaged into a collection percentile. No common tool schema or gold-answer coverage is inferred from the publishing account."
            ),
            html.Details(
                [
                    html.Summary(f"Member datasets & exact revisions ({analysis['versions']})"),
                    table(
                        [
                            "Dataset",
                            "Revision",
                            "Included in analysis",
                            "Data checks",
                            "Scored evaluation",
                            "License declaration",
                        ],
                        [
                            [
                                source_link(r.get("source_url"), r["repository"]),
                                html.Code(r["revision"]),
                                "Yes"
                                if r["entry_id"] in selected
                                else "Other revision · available separately",
                                r["structure_status"],
                                STATUS.get(r.get("evaluation_status"), "Evidence unavailable"),
                                text_values(
                                    r.get("license_reported")
                                    or (r.get("license_evidence") or {}).get("license")
                                ),
                            ]
                            for r in members
                        ],
                    ),
                    html.P(
                        "The dataset selector also lists every exact member version for its full publisher description and metadata. The profile selector below shows the versions included in this aggregate.",
                        className="footnote",
                    ),
                ]
            ),
            html.H3("Evaluation coverage"),
            table(
                [
                    "Dataset",
                    "Model",
                    "Run coverage",
                    "Accuracy on frozen sample",
                ],
                [
                    [
                        names.artifact("dataset", r["dataset_id"], r["dataset_revision"])
                        + experiments.suffix(r),
                        names.artifact("model", r["model_id"], r["model_revision"]),
                        "Complete" if r["complete"] else "Partial",
                        f"{r['accuracy']:.1%}" if r.get("accuracy") is not None else "Pending",
                    ]
                    for r in analysis["coverage"]
                ],
            )
            if analysis["coverage"]
            else html.P(
                "No exact-version scored runs are available for this collection. Unknown evidence is not a zero score."
            ),
            run_details(analysis["coverage"]),
            html.P(
                "Scores remain tied to each model, dataset revision, frozen sample and protocol. A run on one member does not mark the other members evaluated; no collection-wide accuracy is calculated.",
                className="footnote",
            ),
        ],
        className="panel",
        id="dataset-profile-card",
    )
