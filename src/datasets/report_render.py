"""One readable report template for every dataset and every evidence scope."""

from html import escape
from urllib.parse import urlsplit

from src.catalog.dataset_metadata import dataset_taxonomy
from src.catalog.reviews import DECISIONS
from src.dashboard.data import PURPOSES
from src.dashboard.profiles import DISTRIBUTIONS
from src.dashboard.views import label
from src.datasets.measurements import MEASUREMENTS

DEFINITIONS = [
    "The catalog counts repositories and recorded immutable versions separately. Overview statistics select one evidence-preferred version per repository, exactly as Dataset Profiles does; alternate versions remain in the JSON inventory.",
    "One dataset may have multiple selected-file profiles. Each profile is an observation; selected files, full supported-file manifests, partial manifests and nonrandom samples retain separate scopes and purposes.",
    "Rows are physical scanned records in that scope, not globally unique questions. Alternate exports and mirrors may overlap. No global unique-example total is inferred.",
    "Numeric completeness means a recorded value is available. Observed zero is available; null, absent fields and a repetition denominator of zero are unavailable. Availability is not semantic correctness or approval.",
    "Input-token p95 statistics below summarize per-profile p95 values, not pooled row-level token lengths. Tokenizers and input-recognition methods must be checked before interpreting comparisons.",
    "Repeated-input rate is repeated initial inputs / eligible inputs within each profile. Schema-specific checks use scanned rows; generic diagnostics use recognized inputs. Rates are not pooled between profiles.",
    "Reference coverage measures presence under the recorded reference rule. An assistant response in training data is not a verified correct answer. Full generic scanning does not validate task schemas, gold answers or model evaluation eligibility.",
    "Declared splits, languages, columns and licenses are source declarations; observed columns and computed counts are separate. Missing declarations are not guessed from repository names or mirrors.",
    "Capability labels are reviewed descriptions, not performance scores. Categories may overlap; their counts should not be summed into a dataset total.",
    "Failed or deferred latest attempts do not erase older successful exact-version evidence. Their separate provenance is retained. No new API downloads, source execution, model inference, training or scored-result publication occurs during reporting.",
]
FIELD_LABELS = {
    "description": "Description",
    "purpose": "Purpose",
    "license": "License declaration",
    "languages": "Languages declared",
    "declared_splits": "Split declarations",
    "declared_columns": "Declared columns",
    "observed_columns": "Observed columns",
    "source_modified_at": "Source modification date",
    "review_decision": "Documentation decision recorded",
    "classified_capabilities": "Capability classification",
    "rows": "Rows scanned",
    "invalid_rows": "Invalid-row checks",
    "duplicate_rate_pct": "Repeated-input rate",
    "reference_coverage": "Reference presence checks",
    "input_tokens_p95": "Input tokens · p95",
}


def text(value):
    if value is None or value == "" or value == []:
        return "Not measured / not reported"
    if isinstance(value, float):
        if 0 < abs(value) < 0.01:
            return f"{value:.3g}"
        return f"{value:,.2f}".rstrip("0").rstrip(".")
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, list):
        return ", ".join(text(v) for v in value) or "Not reported"
    if isinstance(value, dict):
        return "; ".join(f"{text(k)}: {text(v)}" for k, v in value.items()) or "Not reported"
    return escape(str(value)).replace("|", "\\|").replace("\n", " ")


def link(url):
    parsed = urlsplit(url or "")
    return (
        f"[Source]({url.replace(')', '%29').replace(' ', '%20')})"
        if parsed.scheme == "https" and parsed.netloc and not parsed.username
        else "Source unavailable"
    )


def table(headers, rows):
    return [
        "| " + " | ".join(headers) + " |",
        "|" + "|".join("---" for _ in headers) + "|",
        *["| " + " | ".join(text(v) for v in row) + " |" for row in rows],
        "",
    ]


def markdown(summary):
    counts = summary["counts"]
    lines = [
        "# Database-wide dataset report",
        "",
        f"Generated: {summary['generated_at']}. This report describes published dataset metadata and profiling evidence; it contains no new model evaluation results.",
        "",
        f"**{counts['repositories']:,} datasets · {counts['recorded_versions']:,} recorded versions · {counts['preferred_profiles']:,} preferred-version profiles.**",
        "",
        "All datasets, including the original reviewed sources, use the same reporting path. Full per-dataset sheets are in [DATASET_PROFILES.md](DATASET_PROFILES.md). JSON and CSV exports accompany each generated report bundle.",
        "",
        "## Completeness",
        "",
        "A missing measurement can mean unavailable access, an incomplete scan, an unsupported input shape, no eligible inputs, or a check that was not run. Metadata-only and outside-scope sources are retained rather than assigned invented measurements.",
        "",
    ]
    lines += table(
        ["Population", "Field", "Available", "Missing", "Total", "Available (%)"],
        [
            [
                r["group"],
                FIELD_LABELS[r["field"]],
                *[r[k] for k in ("available", "missing", "total", "available_pct")],
            ]
            for r in summary["completeness"]
        ],
    )
    lines += [
        "### Why measurements are unavailable",
        "",
        "Each missing value has one evidence-based primary reason. Counts reconcile to the completeness table; reasons are not inferred from dataset names. A recognition gap does not establish that a source has no usable tasks.",
        "",
    ]
    lines += table(
        [
            "Measurement",
            "Category",
            "Recorded reason",
            "Missing profiles",
            "Interpretation",
            "Next action",
        ],
        [
            [
                MEASUREMENTS[r["metric"]],
                r["category"],
                r["code"],
                r["profiles"],
                r["explanation"],
                r["action"],
            ]
            for r in summary["missing_measurements"]
        ],
    )
    attempts = [
        a
        for a in summary["scan_attempts"]
        if a["status"] in {"error", "deferred", "schema_preview", "not_attempted"}
    ]
    lines += [
        "### Scan investigation",
        "",
        "The following inventory uses the last recorded attempt for each immutable version, including alternate versions. It is distinct from the preferred-profile population above and may include retained older successful measurements. Exception names do not establish root cause by themselves. Full details are in scan_attempts.csv and summary.json.",
        "",
    ]
    lines += table(
        [
            "Dataset",
            "Preferred version",
            "Attempt status",
            "Category",
            "Recorded reason",
            "Retained evidence",
            "Next action",
        ],
        [
            [
                a["repository"],
                a["preferred"],
                a["status"],
                a["category"],
                a["reason"],
                a["retained_evidence_status"],
                a["action"],
            ]
            for a in attempts
        ],
    )
    lines += ["## Dataset purposes and review outcomes", ""]
    lines += table(
        ["Purpose", "Datasets"],
        [[PURPOSES.get(k, k.replace("_", " ")), v] for k, v in sorted(summary["purposes"].items())],
    )
    lines += table(
        ["Documentation decision", "Datasets"],
        [[DECISIONS.get(k, k), v] for k, v in sorted(summary["review_decisions"].items())],
    )
    lines += [
        "## Shared capabilities",
        "",
        "Counts use the preferred dataset version once per category, not file profiles. Not applicable means the source has no relevant task; pending means evidence is insufficient.",
        "",
    ]
    taxonomy = dataset_taxonomy()
    lines += table(
        ["Category", "Datasets"],
        [[taxonomy.categories[k]["label"], v] for k, v in summary["categories"].items()],
    )
    lines += table(
        ["Disposition", "Recorded versions"],
        sorted(summary["capability_dispositions_all_versions"].items()),
    )
    lines += [
        "## Distributions of profile measurements",
        "",
        "These are descriptive statistics across profile values within each scope and purpose. The p95 of per-profile input-token p95 values is not a pooled token quantile. Small groups and nonrandom samples are reported as recorded, without claims of population representativeness.",
        "",
    ]
    for key, name in (
        ("rows", "Rows scanned per profile"),
        ("tokens", "Input tokens · per-profile p95"),
        ("duplicates", "Repeated-input rate per profile (%)"),
    ):
        lines += [f"### {name}", ""]
        lines += table(
            ["Scope", "Purpose", "Measured profiles", "Missing", "Min", "Median", "p95", "Max"],
            [
                [
                    r["scope"].replace("_", " "),
                    PURPOSES.get(r["purpose"], r["purpose"]),
                    r["n"],
                    r["missing"],
                    r.get("min"),
                    r.get("p50"),
                    r.get("p95"),
                    r.get("max"),
                ]
                for r in summary["statistics"]
                if r["metric"] == key
            ],
        )
    lines += [
        "## Quality findings and incomplete evidence",
        "",
        "Counts below retain their original meanings. A parse finding is not a failed model prediction, and absence of a recorded issue is not proof of semantic correctness.",
        "",
    ]
    findings = []
    for dataset in summary["datasets"]:
        for p in dataset["profiles"]:
            if (
                p["issues"]
                or p["invalid_rows"]
                or p["parse_errors"]
                or p["rows"] is None
                or (
                    p["reason"]
                    and p["scope"] not in {"Full supported-file manifest", "complete_selected_file"}
                )
                or p["latest_attempt"]
            ):
                findings.append(
                    [
                        dataset["name"],
                        p["name"],
                        label(p["status"]),
                        p["rows"],
                        p["invalid_rows"],
                        p["parse_errors"],
                        "; ".join(f"{k}: {v}" for k, v in (p["issues"] or {}).items())
                        or p["reason"]
                        or "See profile provenance",
                    ]
                )
    lines += table(
        [
            "Dataset",
            "Profile",
            "Status",
            "Rows",
            "Invalid rows",
            "Parse errors",
            "Recorded finding / scope note",
        ],
        findings,
    )
    lines += [
        "## Recorded exact-input overlap",
        "",
        "The original schema-specific pairs below retain their original definitions and scope. Missing pairs are not zero. Exact normalized-input equality does not establish training contamination. A separate CPU quality audit, when present below, extends coverage using explicitly different request-only and request/tool-context definitions.",
        "",
    ]
    lines += table(
        ["Left profile", "Right profile", "Shared unique initial inputs"],
        [
            [r["left"], r["right"], r["shared_unique_initial_inputs"]]
            for r in summary["exact_input_overlaps"]
        ],
    )
    quality = summary.get("broader_quality") or {}
    if quality.get("state") == "ready":
        from src.dashboard.names import DisplayNames

        quality_names = DisplayNames({**row, "kind": "dataset"} for row in quality["records"])
        measured = quality["summary"]
        lines += [
            "",
            f"Broader CPU audit: {quality['observed_at']}. {measured['dataset_versions']} recorded versions; {measured['audited_files']:,} / {measured['inventoried_files']:,} files audited; {measured['byte_mirror_groups']} byte-identical file groups across repositories; {measured['cross_repository_exact_pairs']} cross-repository version pairs with exact request matches; {measured['split_overlap_pairs']} split pairs with exact request matches; {measured['near_dataset_pairs']} version pairs with verified lexical-near matches.",
            "",
        ]
        lines += table(
            [
                "Dataset version",
                "Files audited / inventory",
                "Status",
                "Recognized requests",
                "Tool-schema rows inspected",
                "Call-reference rows inspected",
                "Outstanding scope",
            ],
            [
                [
                    quality_names.artifact("dataset", r["repository"], r["revision"]),
                    f"{r['audited_files']} / {r['manifest_files']}",
                    r["audit_status"],
                    r["counts"].get("recognized_request_rows"),
                    r["counts"].get("tool_schema_checked_rows"),
                    r["counts"].get("call_reference_checked_rows"),
                    r["unavailable_reasons"],
                ]
                for r in quality["records"]
            ],
        )
        lines += ["", *["- " + line for line in quality["limitations"]], ""]
    else:
        lines += [
            "",
            "Broader CPU quality evidence has not been published in this report input. Near-duplicate and semantic overlap are not inferred from the original bundle.",
            "",
        ]
    lines += [
        "## Measurement definitions and limitations",
        "",
        *[f"- {line}" for line in DEFINITIONS],
        "",
        "### Definitions retained from the selected-file profiler",
        "",
        *[f"- {line}" for line in summary["selected_file_definitions"]],
        "",
        "## Source and report provenance",
        "",
    ]
    lines += table(
        ["Publication", "Recorded identity / timestamp"], sorted(summary["publications"].items())
    )
    lines += [
        f"Input SHA-256: `{summary['input_sha256']}`. Taxonomy: `{summary['taxonomy_id']}`. Artifact hashes are in `manifest.json`; `input.json.gz` supports offline regeneration. Full revisions and source/profile identities are retained in the sheets and machine-readable files.",
        "",
        "Regenerate from PostgreSQL with `python -m src.datasets.reporting --target hosted`, or replay the saved input with `python -m src.datasets.reporting --snapshot PATH/input.json.gz`. The weekly Prefect flow uses the same generator after profiling publication.",
        "",
    ]
    return "\n".join(lines)


def profile_markdown(summary):
    taxonomy = dataset_taxonomy()
    lines = [
        "# Dataset profiles",
        "",
        "Automatically generated from the same evidence and selection rules as the database-wide report. Every dataset uses the following template. Missing fields stay explicit; selected files are not whole-dataset totals.",
        "",
    ]
    for d in summary["datasets"]:
        lines += [
            f"## {text(d['name'])}",
            "",
            text(d["description"]),
            "",
            f"{link(d['source_url'])} · {text(d['repository'])}",
            "",
        ]
        lines += table(
            ["Information", "Recorded value"],
            [
                ["Purpose", PURPOSES.get(d["purpose"], "Unreviewed")],
                ["Documentation review", DECISIONS.get(d["review_decision"], "Unreviewed")],
                [
                    "Capabilities",
                    [taxonomy.categories[k]["label"] for k in d["categories"]]
                    or d["capability_status"],
                ],
                ["Capability evidence scope", d["capability_mapping"].get("scope")],
                ["License declaration", d["license"]],
                ["Languages declared", d["languages"]],
                [
                    "Declared splits",
                    [
                        f"{s.get('configuration', 'default')} / {s.get('split', 'unknown')}: {text(s.get('rows'))} rows"
                        for s in d["declared_splits"]
                    ],
                ],
                ["Declared columns", d["declared_columns"]],
                ["Observed columns (up to 100)", d["observed_columns"]],
                ["Source update", d["source_modified_at"]],
                ["Reference interpretation", d["reference_notes"]],
                ["Limitations", d["limitations"]],
                ["Next review step", d["next_step"]],
                ["Access review", (d.get("access_review") or {}).get("reason")],
                [
                    "Documentation gaps",
                    (d.get("documentation_findings") or {}).get("missing_fields"),
                ],
            ],
        )
        lines += ["### Validation findings", ""]
        lines += table(
            [
                "Profile",
                "Scope",
                "Status",
                "Rows",
                "Invalid",
                "Parse errors",
                "Repeated inputs",
                "Eligible inputs",
                "Repeat (%)",
                "Repeated records",
            ],
            [
                [
                    p[k]
                    for k in (
                        "unit_key",
                        "scope",
                        "status",
                        "rows",
                        "invalid_rows",
                        "parse_errors",
                        "duplicate_inputs",
                        "eligible_inputs",
                        "duplicate_rate_pct",
                        "duplicate_records",
                    )
                ]
                for p in d["profiles"]
            ],
        )
        lines += table(
            ["Profile", "Unavailable measurement", "Reason", "Next action"],
            [
                [p["name"], MEASUREMENTS[key], value["explanation"], value["action"]]
                for p in d["profiles"]
                for key, value in p["measurement_availability"].items()
                if not value["available"]
            ],
        )
        lines += [
            "### Reference coverage",
            "",
            "Presence under the recorded rule does not verify correct answers.",
            "",
        ]
        lines += table(
            ["Profile", "Reference rule", "Present", "Checked", "Presence fraction"],
            [
                [
                    p[k]
                    for k in (
                        "unit_key",
                        "reference_kind",
                        "reference_present_rows",
                        "reference_checked_rows",
                        "reference_coverage",
                    )
                ]
                for p in d["profiles"]
            ],
        )
        lines += [
            "### Measured distributions",
            "",
            "Each row preserves one profile's measurements; quantiles are not pooled.",
            "",
        ]
        lengths = []
        for p in d["profiles"]:
            for key in dict.fromkeys([*DISTRIBUTIONS, *p["distributions"]]):
                values = p["distributions"].get(key) or {}
                lengths.append(
                    [
                        p["name"],
                        key.replace("_", " "),
                        *[values.get(k) for k in ("n", "p50", "p95", "max")],
                    ]
                )
        lines += table(["Profile", "Measurement", "Measured rows", "Median", "p95", "Max"], lengths)
        lines += [
            "### Provenance",
            "",
            f"Recorded dataset revision: `{d['revision']}`. Review date: {text(d['reviewed_on'])}.",
            "",
        ]
        lines += table(
            [
                "Profile",
                "Method",
                "Profile run",
                "Observed at",
                "Profile identity",
                "Manifest files",
                "Scanned files",
                "Latest attempt",
            ],
            [
                [
                    p["name"],
                    p["method"],
                    p["run_id"],
                    p["observed_at"],
                    p["profile_id"],
                    p["manifest_files"],
                    p["scanned_files"],
                    p["latest_attempt"],
                ]
                for p in d["profiles"]
            ],
        )
        for p in d["profiles"]:
            lines += [
                f"- {text(p['name'])}: {link(p['source_url'])}; input SHA-256: {text(p['input_sha256'])}; reference SHA-256: {text(p['gold_sha256'])}; manifest SHA-256: {text(p['manifest_sha256'])}."
            ]
            if p["issues"]:
                lines += [f"  Recorded checks: {text(p['issues'])}."]
            if p["reason"]:
                lines += [f"  Scope/outcome note: {text(p['reason'])}."]
        lines += [""]
    return "\n".join(lines)
