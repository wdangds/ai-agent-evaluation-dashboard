"""One dataset catalog, with readable profiles and exact-version measured evidence."""

from copy import deepcopy

from dash import html

from src.catalog.coverage import annotate
from src.catalog.discovery import curated_entries
from src.catalog.reviews import DECISIONS, dataset_reviews
from src.catalog.reviews import PURPOSES as REVIEW_PURPOSES
from src.dashboard.capabilities import (
    capability_label,
    dataset_capabilities,
    dataset_capability_text,
    dataset_category_text,
    dataset_task_mapping,
)
from src.dashboard.catalog import STATUS
from src.dashboard.collection_views import collection_profile
from src.dashboard.collections import find_collection, publisher_collections, representatives
from src.dashboard.data import NAMES, PURPOSES
from src.dashboard.names import ExperimentNames, names_for
from src.dashboard.performance import profile_performance
from src.dashboard.profiles import PREVIEW_LABELS, explorer_units
from src.dashboard.quality_views import badges, profile_visuals
from src.dashboard.views import date_text, empty_state, number, source_link, table
from src.evaluation.execution_bundle import digest

LANGUAGES = {
    "en": "English",
    "zh": "Chinese",
    "es": "Spanish",
    "fr": "French",
    "de": "German",
    "ja": "Japanese",
    "ko": "Korean",
    "ar": "Arabic",
    "hi": "Hindi",
    "pt": "Portuguese",
    "ru": "Russian",
    "it": "Italian",
    "tr": "Turkish",
    "vi": "Vietnamese",
    "nl": "Dutch",
    "pl": "Polish",
    "th": "Thai",
    "id": "Indonesian",
    "ta": "Tamil",
    "te": "Telugu",
    "bs": "Bosnian",
    "da": "Danish",
    "fo": "Faroese",
    "is": "Icelandic",
    "nb": "Norwegian Bokmål",
    "nn": "Norwegian Nynorsk",
    "sv": "Swedish",
    "ms": "Malay",
    "skr": "Saraiki",
    "multilingual": "Multiple languages",
}
TASKS = {
    "text-generation": "Text generation",
    "question-answering": "Question answering",
    "conversational": "Conversation",
    "text-classification": "Text classification",
    "translation": "Translation",
    "feature-extraction": "Feature extraction",
    "other": "Other (publisher category)",
}

SIZES = {
    "n<1K": "Fewer than 1,000 examples",
    "1K<n<10K": "1,000–10,000 examples",
    "10K<n<100K": "10,000–100,000 examples",
    "100K<n<1M": "100,000–1 million examples",
    "1M<n<10M": "1–10 million examples",
    "10M<n<100M": "10–100 million examples",
    "100M<n<1B": "100 million–1 billion examples",
    "1B<n<10B": "1–10 billion examples",
    "10B<n<100B": "10–100 billion examples",
    "100B<n<1T": "100 billion–1 trillion examples",
    "n>1T": "More than 1 trillion examples",
}


def title(row):
    return (
        row.get("title_reported")
        or NAMES.get(row.get("canonical_id"))
        or row["repository"].split("/")[-1]
    )


def identity(repository, revision):
    return digest({"kind": "dataset", "repository": repository, "revision": revision})


def configured_catalog(catalog):
    """Keep configured pinned sources visible in both the dashboard and report."""
    catalog = deepcopy(catalog)
    if catalog.get("state") == "ready" and catalog.get("metadata_backend") != "core":
        known = {r["entry_id"] for r in catalog.get("records", [])}
        missing = [
            r for r in curated_entries() if r["kind"] == "dataset" and r["entry_id"] not in known
        ]
        evidence = (
            catalog.get("coverage", [])
            if catalog.get("evaluation_evidence_state") == "ready"
            else None
        )
        missing_ids = {r["entry_id"] for r in missing}
        catalog.setdefault("records", []).extend(
            r for r in annotate(missing, evidence, None) if r["entry_id"] in missing_ids
        )
    return catalog


def merge_snapshot(snapshot, catalog):
    """Presentation-only join; metadata or scores never transfer between versions/mirrors."""
    result = deepcopy(snapshot)
    pins = {r["profile_source_key"]: r for r in curated_entries() if r.get("profile_source_key")}
    rows = {
        r["entry_id"]: deepcopy(r) for r in catalog.get("records", []) if r["kind"] == "dataset"
    }
    for unit in result.get("units", []):
        source = unit["spec"].get("source_key")
        pin = pins.get(source, {})
        repository = unit["spec"].get("repository") or pin.get("repository", source)
        revision = unit["spec"].get("revision")
        key = identity(repository, revision)
        unit["catalog_entry_id"] = key
        if key not in rows:
            rows[key] = {
                **(pin if pin.get("revision") == revision else {}),
                "entry_id": key,
                "kind": "dataset",
                "repository": repository,
                "revision": revision,
                "canonical_id": unit["canonical_id"],
                "source": unit["spec"].get("source"),
                "evaluation_status": "unknown",
                "completed_counterparts": None,
            }
    previews = catalog.get("dataset_previews", {})
    preview_rows = {r["entry_id"]: r for r in previews.get("records", [])}
    quality = catalog.get("dataset_quality", {})
    quality_rows = {r["entry_id"]: r for r in quality.get("records", [])}
    for row in rows.values():
        audit = quality_rows.get(row["entry_id"])
        if audit and (audit["repository"], audit["revision"]) == (
            row["repository"],
            row["revision"],
        ):
            row["quality_audit"] = {
                **audit,
                "run_id": quality.get("run_id"),
                "observed_at": quality.get("observed_at"),
                "method_signature": quality.get("method_signature"),
            }
        review = (
            row.get("documentation_review")
            if row.get("_metadata_source") == "core"
            else dataset_reviews().get(row["repository"], row["revision"])
        )
        if review:
            row["documentation_review"] = review
            if not row.get("purpose") and review.get("purpose"):
                row["purpose"] = review["purpose"]
            for field, value in (
                {} if row.get("_metadata_source") == "core" else review.get("metadata_fill", {})
            ).items():
                if not row.get(field):
                    row[field] = deepcopy(value)
        preview = preview_rows.get(row["entry_id"])
        if preview and (preview["repository"], preview["revision"]) == (
            row["repository"],
            row["revision"],
        ):
            row.update(
                content_preview=preview,
                preview_run_id=preview.get("evidence_run_id", previews.get("run_id")),
                preview_observed_at=previews.get("observed_at"),
            )
        units = [u for u in result.get("units", []) if u["catalog_entry_id"] == row["entry_id"]]
        row["selected_file_count"] = len(units)
        row["structure_status"] = (
            "Structure validated"
            if units and all(u.get("status") == "validated" for u in units)
            else "Profiled · findings to review"
            if units
            else "Previously profiled"
            if row.get("profile_status") == "profiled"
            else PREVIEW_LABELS.get((preview or {}).get("status"), "Metadata only · unverified")
        )
    priority = {
        "Structure validated": 0,
        "Profiled · findings to review": 1,
        "Previously profiled": 2,
        "Full manifest profiled · unverified": 2,
        "Full manifest profiled · parse findings": 2,
        "Sample profiled · unverified": 3,
        "Schema preview · rows deferred": 4,
        "Preview deferred": 5,
        "Preview failed · retry needed": 6,
        "Existing full-file profile": 2,
        "Metadata only · unverified": 7,
    }
    result["dataset_records"] = sorted(
        rows.values(),
        key=lambda r: (
            priority[r["structure_status"]],
            title(r).casefold(),
            r["repository"],
            r["revision"],
        ),
    )
    result["dataset_coverage"] = catalog.get("coverage", [])
    result["evaluation_evidence_state"] = catalog.get("evaluation_evidence_state", "unavailable")
    result["dataset_quality"] = quality
    result["catalog_state"] = catalog.get("state", "unavailable")
    result["catalog_observed_at"] = catalog.get("observed_at")
    result["report_publications"] = {
        "catalog_run_id": catalog.get("run_id"),
        "catalog_observed_at": catalog.get("observed_at"),
        "profiles_run_id": result.get("run_id"),
        "profiles_completed_at": result.get("completed_at"),
        "discovery_profiles_run_id": previews.get("run_id"),
        "discovery_profiles_observed_at": previews.get("observed_at"),
        "latest_discovery_attempt_counts": previews.get("latest_attempt_counts", {}),
        "quality_run_id": quality.get("run_id"),
    }
    return result


def catalog_data(snapshot):
    names = names_for(snapshot)
    groups = publisher_collections(snapshot)
    options = [{"label": "Choose a publisher or dataset", "value": "all"}]
    data = []
    for group in groups:
        options.append(
            {
                "label": f"{group['owner']} · {group['provider']} (publisher)",
                "value": group["group_id"],
            }
        )
        for row in representatives(group):
            profiles = explorer_units(snapshot, row["entry_id"])
            # Physical scanned records in this version, not a claim of unique examples.
            observed = [u["metrics"].get("rows_seen") for u in profiles]
            license_value = row.get("license_reported") or (row.get("license_evidence") or {}).get(
                "license"
            )
            data.append(
                {
                    "id": row["entry_id"],
                    "name": names.artifact("dataset", row["repository"], row["revision"]),
                    "publisher": group["owner"],
                    "source": f"[Repository]({row['source_url']})"
                    if isinstance(row.get("source_url"), str)
                    and row["source_url"].startswith("https://")
                    else "N/A",
                    "structure": row["structure_status"],
                    "capabilities": dataset_category_text(row),
                    "rows": sum(observed)
                    if observed and all(n is not None for n in observed)
                    else None,
                    "completed": row.get("completed_counterparts"),
                    "updated": date_text(row.get("source_modified_at")),
                    "license": text_values(license_value),
                }
            )
        options.extend(
            {
                "label": "\u00a0\u00a0\u00a0↳ "
                + names.artifact("dataset", r["repository"], r["revision"]),
                "value": r["entry_id"],
            }
            for r in group["members"]
        )
    note = f"{len(data)} datasets · {len(snapshot.get('dataset_records', []))} recorded versions"
    if snapshot.get("catalog_state") != "ready":
        note += " · discovery metadata unavailable"
    return data, options, note


def measurement_options(snapshot, selected):
    """Publisher choices use one evidence-preferred revision per member repository."""
    group = find_collection(snapshot, selected)
    rows = (
        representatives(group)
        if group
        else [r for r in snapshot.get("dataset_records", []) if r["entry_id"] == selected]
    )
    names = names_for(snapshot)
    return [
        {
            "label": names.artifact("dataset", row["repository"], row["revision"]),
            "value": row["entry_id"],
        }
        for row in rows
    ]


def selected_summary(snapshot, selected):
    """A single metadata row for the chosen publisher or exact dataset version."""
    group = find_collection(snapshot, selected)
    rows = (
        representatives(group)
        if group
        else [r for r in snapshot.get("dataset_records", []) if r["entry_id"] == selected]
    )
    if not rows:
        return None
    units = explorer_units(snapshot, selected)
    counts = [u["metrics"].get("rows_seen") for u in units]
    observed = sum(counts) if counts and all(n is not None for n in counts) else None
    if group:
        fields = [
            ("Publisher", group["owner"]),
            ("Source", group["provider"]),
            ("Datasets", len(rows)),
            ("Profiles", len(units)),
            ("Rows scanned across profiles", number(observed)),
        ]
    else:
        row = rows[0]
        fields = [
            (
                "Dataset",
                names_for(snapshot).artifact("dataset", row["repository"], row["revision"]),
            ),
            ("Publisher", row["repository"].removeprefix("github:").split("/")[0]),
            ("Repository", source_link(row.get("source_url"), row["repository"])),
            ("Data checks", row.get("structure_status") or "Not reviewed"),
            ("Capabilities", dataset_category_text(row)),
            ("Rows scanned", number(observed)),
            ("Evaluated models", number(row.get("completed_counterparts"))),
            (
                "License",
                text_values(
                    row.get("license_reported")
                    or (row.get("license_evidence") or {}).get("license")
                ),
            ),
        ]
    return html.Div(
        html.Table(
            [
                html.Thead(html.Tr([html.Th(label, scope="col") for label, _ in fields])),
                html.Tbody(html.Tr([html.Td(value) for _, value in fields])),
            ],
            id="dataset-profile-summary",
        ),
        className="table-scroll",
    )


def text_values(value, mapping=None):
    values = value if isinstance(value, list) else [value]
    return (
        ", ".join(
            (mapping or {}).get(v, v.replace("_", " ")) for v in values if isinstance(v, str) and v
        )
        or "Not reported"
    )


def observed_columns(row, profiles):
    """Use measured column names without rewriting publisher declarations."""
    columns = [
        c.get("name")
        for c in ((row.get("content_preview") or {}).get("metrics") or {}).get("columns", [])
        if isinstance(c, dict)
    ]
    for profile in profiles:
        columns.extend((profile.get("metrics", {}).get("top_level_field_types") or {}).keys())
    return sorted({c for c in columns if isinstance(c, str) and c})[:100]


def dataset_profile(snapshot, selected):
    if selected == "all" or not selected:
        return html.Div()
    group = find_collection(snapshot, selected)
    if group is not None:
        return collection_profile(snapshot, group)
    row = next((r for r in snapshot.get("dataset_records", []) if r["entry_id"] == selected), None)
    if row is None:
        return empty_state(
            "Dataset profiles",
            "Choose a publisher or dataset above to see its metadata, data checks and evaluation coverage.",
        )
    units = [u for u in snapshot.get("units", []) if u.get("catalog_entry_id") == selected]
    coverage = [
        r
        for r in snapshot.get("dataset_coverage", [])
        if r["dataset_id"] == row["repository"] and r["dataset_revision"] == row["revision"]
    ]
    names = names_for(snapshot)
    experiments = ExperimentNames(snapshot.get("dataset_coverage", []))
    review = row.get("documentation_review") or {}
    about = row.get("description_reported") or review.get("summary")
    if not about and units:
        categories = sorted(
            {u["spec"].get("category", u["unit_key"]).replace("_", " ") for u in units}
        )
        about = "Our selected files cover: " + ", ".join(categories) + "."
    about = (
        about
        or "The publisher has not supplied a readable description in the metadata collected for this revision. Inspect the linked source before deciding whether it fits your task."
    )
    declared_splits = row.get("splits_reported") or []
    profiles = explorer_units(snapshot, selected)
    checks = table(
        ["Profile", "Measurement scope", "Check status", "Rows observed", "Invalid rows"],
        [
            [
                u["spec"].get("category", u["unit_key"]).replace("_", " "),
                u.get("coverage", "Unknown").replace("_", " "),
                u.get("status", "unknown").replace("_", " "),
                number(u["metrics"].get("rows_seen")),
                number(u["metrics"].get("invalid_rows")),
            ]
            for u in profiles
        ],
    )
    return html.Article(
        [
            html.H2(names.artifact("dataset", row["repository"], row["revision"])),
            badges(
                [
                    row["structure_status"],
                    "Evaluation: "
                    + STATUS.get(row.get("evaluation_status"), "Evidence unavailable"),
                    "Purpose: "
                    + PURPOSES.get(
                        row.get("purpose"),
                        REVIEW_PURPOSES.get(review.get("decision"), "Unreviewed"),
                    ),
                    dataset_category_text(row),
                ]
            ),
            html.Details(
                [
                    html.Summary("Description & intended use"),
                    html.P(about, className="dataset-description"),
                ],
                open=True,
            ),
            html.H3("What we have checked"),
            profile_visuals(snapshot, row, profiles),
            html.Details(
                [html.Summary("Profile checks & exact measurement scopes"), checks], open=True
            ),
            html.Details(
                [
                    html.Summary("Publisher metadata & data organization"),
                    html.Div(
                        [
                            html.Div(
                                [
                                    html.H3("Publisher information"),
                                    table(
                                        ["Field", "Meaning"],
                                        [
                                            [
                                                "Languages",
                                                text_values(
                                                    row.get("languages_reported"), LANGUAGES
                                                ),
                                            ],
                                            [
                                                "Task categories",
                                                text_values(row.get("tasks_reported"), TASKS),
                                            ],
                                            [
                                                "Approximate size",
                                                text_values(
                                                    row.get("size_categories_reported"), SIZES
                                                ),
                                            ],
                                            [
                                                "License declaration",
                                                text_values(
                                                    row.get("license_reported")
                                                    or (row.get("license_evidence") or {}).get(
                                                        "license"
                                                    )
                                                ),
                                            ],
                                            [
                                                "Access",
                                                {
                                                    "public": "Public",
                                                    "gated": "Publisher access approval required",
                                                }.get(row.get("access"), "Not confirmed"),
                                            ],
                                            [
                                                "Last source update",
                                                date_text(row.get("source_modified_at")),
                                            ],
                                            *review_fields(review),
                                            [
                                                "Detailed capability tags",
                                                dataset_capability_text(row),
                                            ],
                                            [
                                                "Capability mapping",
                                                dataset_task_mapping(row)["rationale"],
                                            ],
                                            [
                                                "Measured task types",
                                                ", ".join(
                                                    capability_label(key, grouped=True)
                                                    for key in dataset_capabilities(
                                                        row["repository"],
                                                        measurements=coverage,
                                                        revision=row["revision"],
                                                    )
                                                )
                                                or "No exact-version protocol-verified scored capability evidence is available.",
                                            ],
                                        ],
                                    ),
                                ]
                            ),
                            html.Div(
                                [
                                    html.H3("Data organization"),
                                    table(
                                        ["Configuration", "Split", "Publisher-reported rows"],
                                        [
                                            [s["configuration"], s["split"], number(s.get("rows"))]
                                            for s in declared_splits
                                        ],
                                    )
                                    if declared_splits
                                    else html.P(
                                        "Split names and row counts were not reported in the collected metadata."
                                    ),
                                    html.P(
                                        "Reported columns: "
                                        + text_values(row.get("fields_reported"))
                                    )
                                    if row.get("fields_reported")
                                    or not observed_columns(row, profiles)
                                    else html.P(
                                        "Observed columns (profiled files): "
                                        + ", ".join(observed_columns(row, profiles))
                                        + ". These are measured field names, not publisher declarations or schema approval."
                                    ),
                                ]
                            ),
                        ],
                        className="dataset-profile-grid",
                    ),
                ],
                open=True,
            ),
            html.H3("Evaluation coverage"),
            profile_performance(snapshot, "dataset", {(row["repository"], row["revision"])}),
            html.Details(
                [
                    html.Summary("Imported run details"),
                    html.P(
                        f"{row['completed_counterparts']} model {'version has' if row['completed_counterparts'] == 1 else 'versions have'} a complete scored run for this dataset revision."
                        if row.get("completed_counterparts") is not None
                        else "Scored evaluation evidence is unavailable; the completed model count is unknown."
                    ),
                    table(
                        ["Model", "Run coverage", "Accuracy on frozen sample"],
                        [
                            [
                                names.artifact("model", r["model_id"], r["model_revision"])
                                + experiments.suffix(r),
                                "Complete" if r["complete"] else "Partial",
                                f"{r['accuracy']:.1%}"
                                if r.get("accuracy") is not None
                                else "Pending",
                            ]
                            for r in coverage
                        ],
                    )
                    if coverage
                    else html.P("Awaiting imported UVA results for this version."),
                ],
                open=True,
            ),
            html.Details(
                [
                    html.Summary("Source, revision & review evidence"),
                    source_link(row.get("source_url"), "Open this dataset revision"),
                    *[
                        source_link(
                            e["url"],
                            "Review source: " + e.get("kind", "source document").replace("_", " "),
                        )
                        for e in review.get("evidence", [])
                    ],
                    html.P(
                        ["Revision: ", html.Code(row["revision"])], className="dataset-revision"
                    ),
                ],
                open=True,
            ),
        ],
        className="panel",
        id="dataset-profile-card",
    )


def review_fields(review):
    """Fill the existing information table; keep source review distinct from validation."""
    if not review:
        return [["Source review", "This exact version is awaiting review."]]
    return [
        ["Source review", DECISIONS[review["decision"]] + " · " + review["reviewed_on"]],
        ["Useful for", review.get("use_case") or "Not established"],
        *(
            [
                [
                    "Access checked",
                    review["access_review"]["checked_on"]
                    + " · "
                    + review["access_review"]["reason"],
                ]
            ]
            if review.get("access_review")
            else []
        ),
        *(
            [
                [
                    "Documentation gaps",
                    ", ".join(review["documentation_findings"]["missing_fields"]).replace("_", " ")
                    + ". "
                    + review["documentation_findings"]["reason"],
                ]
            ]
            if review.get("documentation_findings")
            else []
        ),
        ["References and answers", review["reference_notes"]],
        ["Limitations", review["limitations"]],
        ["Next step", review["next_step"]],
    ]
