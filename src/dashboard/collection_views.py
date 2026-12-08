"""BFCL-style publisher collection overview and scoped, reproducible analysis."""

from dash import html

from src.catalog.dataset_metadata import dataset_taxonomy
from src.catalog.reviews import DECISIONS
from src.dashboard.capabilities import dataset_category_mapping
from src.dashboard.catalog import STATUS
from src.dashboard.collections import analyze_collection, evidence_rank
from src.dashboard.components import stat_strip
from src.dashboard.data import PURPOSES
from src.dashboard.names import ExperimentNames, names_for
from src.dashboard.performance import profile_performance
from src.dashboard.profiles import explorer_units
from src.dashboard.quality_views import badges, overview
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
    review_counts = {}
    mapping_counts, capability_counts = {}, {}
    for row in analysis["representatives"]:
        decision = (row.get("documentation_review") or {}).get("decision")
        label = DECISIONS.get(decision, "Awaiting review")
        review_counts[label] = review_counts.get(label, 0) + 1
        mapping = dataset_category_mapping(row)
        state = mapping["status"].replace("_", " ")
        mapping_counts[state] = mapping_counts.get(state, 0) + 1
        for key in mapping["categories"]:
            capability_counts[key] = capability_counts.get(key, 0) + 1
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
            html.H2(group["owner"] + " · datasets"),
            badges([collection_checks(analysis), "Grouped by publisher"]),
            stat_strip(
                [
                    ("Member datasets", analysis["repositories"]),
                    ("Recorded versions", analysis["versions"]),
                    ("Datasets evaluated", analysis["evaluated_repositories"]),
                    ("Evaluated model versions", analysis["complete_model_versions"]),
                ]
            ),
            html.Details(
                [
                    html.Summary("Publisher declarations & capability mapping"),
                    html.P(
                        "Shared ownership does not establish independent examples, common licensing "
                        "or measured capabilities."
                    ),
                    table(
                        ["Publisher declarations", "Reported values"],
                        [
                            [
                                "Languages",
                                text_values(declarations("languages_reported"), LANGUAGES),
                            ],
                            ["Task categories", text_values(declarations("tasks_reported"), TASKS)],
                            [
                                "Licenses across members",
                                text_values(declarations("license_reported")),
                            ],
                            [
                                "Source review",
                                "; ".join(
                                    f"{label}: {count}"
                                    for label, count in sorted(review_counts.items())
                                ),
                            ],
                            [
                                "Capabilities across members",
                                "; ".join(
                                    f"{dataset_taxonomy().categories[key]['label']}: {count}"
                                    for key, count in capability_counts.items()
                                )
                                or "None established",
                            ],
                            [
                                "Capability mapping",
                                "; ".join(
                                    f"{state}: {count}"
                                    for state, count in sorted(mapping_counts.items())
                                )
                                + ". Counts describe member task topics, not measured model capabilities.",
                            ],
                        ],
                    ),
                ],
                open=True,
            ),
            html.H3("Aggregate analysis · separated by measurement scope"),
            overview(
                snapshot,
                rows=analysis["representatives"],
                units=explorer_units(snapshot, group["group_id"]),
            ),
            html.Details(
                [
                    html.Summary("Exact counts by measurement scope"),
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
                                        html.Span(
                                            b["scope"].replace("_", " "), className="cell-subtitle"
                                        ),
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
                ],
                open=True,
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
                ],
                open=True,
            ),
            html.H3("Evaluation coverage"),
            profile_performance(
                snapshot,
                "dataset",
                {(row["repository"], row["revision"]) for row in group["members"]},
            ),
            html.Details(
                [
                    html.Summary("Imported run details"),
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
                                f"{r['accuracy']:.1%}"
                                if r.get("accuracy") is not None
                                else "Pending",
                            ]
                            for r in analysis["coverage"]
                        ],
                    )
                    if analysis["coverage"]
                    else html.P(
                        "No exact-version scored runs are available for this collection. Unknown evidence is not a zero score."
                    ),
                ],
                open=True,
            ),
        ],
        className="panel",
        id="dataset-profile-card",
    )
