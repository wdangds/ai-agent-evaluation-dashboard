"""Implemented architecture, evaluation semantics, attribution and contribution guidance."""

import json
from functools import lru_cache

import plotly.graph_objects as go
from dash import dcc, html

from src.config import PROJECT_ROOT
from src.dashboard.capabilities import METRICS, TASK_MAP, capability_category, capability_label
from src.dashboard.components import figure
from src.dashboard.views import source_link, table

REPOSITORY = "https://github.com/wdangds/ai-agent-evaluation-dashboard"


def architecture():
    diagram = figure("Implemented data flow")
    diagram.add_trace(
        go.Sankey(
            hoverinfo="none",
            node={
                "label": [
                    "HF / GitHub APIs",
                    "Raw snapshots & pinned files",
                    "Validation & profiling",
                    "PostgreSQL / Supabase",
                    "Frozen evaluation inputs",
                    "Manual UVA Slurm jobs",
                    "Verified scored results",
                    "Dash / Render",
                ],
                "color": "lightgray",
                "pad": 24,
            },
            link={
                "source": [0, 1, 2, 1, 4, 5, 6, 3],
                "target": [1, 2, 3, 4, 5, 6, 3, 7],
                "value": [2, 1, 1, 1, 1, 1, 1, 2],
            },
            arrangement="snap",
        )
    )
    return html.Div(
        dcc.Graph(figure=diagram, config={"displayModeBar": False, "responsive": True}),
        className="chart-scroll",
    )


def pipeline_methodology():
    mapping = [
        [
            METRICS[scorer]["label"],
            task.replace("_", " "),
            capability_category(cap)["label"],
            capability_label(cap),
        ]
        for scorer, tasks in TASK_MAP.items()
        for task, cap in tasks.items()
    ]
    return html.Div(
        [
            html.H2("Pipeline & Methodology"),
            architecture(),
            html.P("Arrows show architecture, not measured data volumes."),
            html.H3("Data engineering pipeline"),
            table(
                ["Stage", "Implemented behavior"],
                [
                    [
                        "Discovery",
                        "Weekly GitHub Actions invoke Prefect flows to collect public Hugging Face model/dataset metadata and pinned GitHub benchmark sources.",
                    ],
                    [
                        "Raw storage",
                        "API observations, source manifests and cached files retain timestamps, revisions and checksums. Large source data, model weights and private prediction journals stay outside the dashboard database.",
                    ],
                    [
                        "Validation & transformation",
                        "Normalize metadata, resolve source identities, check schemas, deduplicate supported inputs and profile files. Unsupported, partial and deferred sources retain explicit status.",
                    ],
                    [
                        "HPC evaluation",
                        "Prepare common pinned inputs and tokenizer templates; manually upload and submit Slurm arrays on UVA. Workers download pinned weights into a shared cache and checkpoint each generated response.",
                    ],
                    [
                        "Result collection",
                        "Return private archives; verify checksums, request/runtime identities and frozen answer keys. Score locally and combine disjoint chunks with retained provenance.",
                    ],
                    [
                        "Database integration",
                        "CPU Prefect flows load validated results transactionally into PostgreSQL. Immutable dataset samples connect collections to exact model revisions and per-case assessments. Discovery and profiling history remain separate.",
                    ],
                    [
                        "Analytical serving",
                        "Dash reads compact SQL projections through a shared hourly cache. A 15-minute browser poll checks delivery state; unchanged database publications avoid full reloads. Saved evidence remains available during outages.",
                    ],
                ],
            ),
            html.P(
                [
                    "GPU submission and result transfer remain manual. Weekly metadata/profiling refreshes do not launch model training or HPC evaluation.",
                    html.Br(),
                    html.Span(id="pipeline-publication-status"),
                ]
            ),
            html.H3("Evaluation protocols"),
            table(
                ["Source", "Success criterion", "Reported metric / scope"],
                [
                    [
                        "BFCL",
                        "Strict JSON call envelope, then pinned Python AST checking of function names and arguments. Irrelevance requires a valid empty calls list.",
                        "Accuracy on the frozen Python single-call, selection, parallel and abstention categories. No generated tools are executed.",
                    ],
                    [
                        "Glaive / ToolACE",
                        "Strict JSON and an exact reference-call multiset match: call order ignored, duplicate calls and argument values preserved.",
                        "Training-reference accuracy for the supported first assistant tool action; separate from benchmark-test evidence.",
                    ],
                    [
                        "APIGen",
                        "Exact reference-call multiset match for the first supported action, given preceding dialogue and policy.",
                        "Training-reference accuracy, not multi-turn task completion.",
                    ],
                    [
                        "When2Call",
                        "Generate the correct multiple-choice response option through the strict JSON select-response interface.",
                        "Generated response-choice accuracy. Different from the publisher likelihood-based scorer and from argument accuracy.",
                    ],
                ],
            ),
            html.P(
                "All reported accuracy measures range from 0 to 100%; higher values indicate more correct responses under that protocol."
            ),
            html.H3("Capability mapping"),
            table(
                ["Measure", "Original task", "Capability category", "Measured task type"], mapping
            ),
            html.P(
                "Performance and dataset profiles share the same category taxonomy. All categories are selectable; only protocol-verified scored tasks receive values. Dataset tags describe content and never assign scores to a model. Detailed call and decision metrics stay separate within their parent category."
            ),
            html.H3("Scores and aggregation"),
            dcc.Markdown(
                r"$$\mathrm{Accuracy}(c)=100\times\frac{\sum_{i\in c}\mathbf{1}(\mathrm{correct}_i)}{N_c}$$",
                mathjax=True,
            ),
            html.Ul(
                [
                    html.Li(
                        "Each measured task type uses passed / expected counts from a complete frozen task group. Several disjoint response-choice labels within the same sample are combined by summing their counts. This weights examples equally, rather than averaging unequal task percentages. Parent categories group these task types without creating a new score."
                    ),
                    html.Li(
                        "Repeated identical model/revision/sample/protocol results count once. Disagreeing repeats are withheld. For each source and metric, choose the frozen comparison panel with the most evaluated models, then the largest sample; ties use a deterministic identity, never the scores."
                    ),
                    html.Li(
                        "Reference panels are fixed before display filters. All models in a panel use the same expected task counts. Different revisions and potentially overlapping samples are never added together. Full eligible extensions can replace smaller panels when they offer at least the same model coverage."
                    ),
                    html.Li(
                        "Capabilities measured by incompatible metrics or multiple unreviewed source populations are not pooled. Training-reference diagnostics remain in dataset profiles rather than being treated as independent held-out benchmarks. No cross-benchmark overall score is reported."
                    ),
                    html.Li(
                        "Model Profiles lists complete dataset-version counts for each exact checkpoint, including reference diagnostics, and shows evaluated checkpoints first. Dataset performance plots retain separate samples and protocols; there is no universal model rating."
                    ),
                    html.Li(
                        "Missing or incomplete evaluations remain unavailable, not zero. Zero is a valid measured accuracy. Task score coverage counts available scores / measured task types in the selected category, or across all categories when unfiltered. Timeouts, malformed outputs and truncated responses remain failed quality outcomes; infrastructure failures remain missing."
                    ),
                ]
            ),
            html.H3("Interpretation and limitations"),
            html.P(
                "Scores describe the recorded adapter, frozen sample and decoding settings. Joint call correctness does not isolate argument quality or prove execution success. Training contamination, shared dataset ancestry, sample difficulty and related model families limit broader comparisons. Catalog timestamps record metadata observations, not user views. Profile counts describe their displayed scan scope; publisher split counts and token quantiles are not pooled."
            ),
        ]
    )


@lru_cache(maxsize=1)
def sources():
    return json.loads((PROJECT_ROOT / "config/dashboard_sources.json").read_text())


def about():
    license_path = next(
        (
            p
            for p in (
                PROJECT_ROOT / "LICENSE",
                PROJECT_ROOT / "LICENSE.md",
                PROJECT_ROOT / "LICENSE.txt",
            )
            if p.is_file()
        ),
        None,
    )
    license_text = (
        "The project source-code license is defined by the repository LICENSE file."
        if license_path
        else "No project-level LICENSE file is present in this checkout. No source-code license is inferred or added by this dashboard."
    )
    return html.Div(
        [
            html.H2("About & Contributions"),
            html.P(
                "A data engineering project for comparing supported AI agent capabilities and examining model and benchmark metadata with reproducible evaluation evidence."
            ),
            html.P(
                [
                    source_link(REPOSITORY, "Project repository"),
                    " · ",
                    source_link(REPOSITORY + "/graphs/contributors", "Project contributors"),
                ]
            ),
            html.H3("Sources and citations"),
            table(
                ["Resource", "Attribution / citation", "Terms"],
                [
                    [
                        source_link(r["source"], r["name"]),
                        html.Div(
                            [r["attribution"], html.Br(), source_link(r["url"], r["citation"])]
                        ),
                        r["license"],
                    ]
                    for r in sources()
                ],
            ),
            html.P(
                "Model providers include HuggingFaceTB, IBM Granite, NousResearch, Qwen, Microsoft, H2O.ai and OpenBMB for the imported cohort. Model Profiles links to the original repositories and recorded license declarations; metadata discovery is not an endorsement or evaluation approval."
            ),
            html.H3("Software and infrastructure"),
            html.Ul(
                [
                    html.Li(source_link(url, name))
                    for name, url in [
                        ("Hugging Face Hub / Transformers", "https://huggingface.co/docs"),
                        ("Dash and Plotly", "https://dash.plotly.com/"),
                        ("SQLAlchemy", "https://www.sqlalchemy.org/"),
                        ("PyTorch", "https://pytorch.org/"),
                        ("GitHub REST API", "https://docs.github.com/en/rest"),
                        ("PostgreSQL", "https://www.postgresql.org/"),
                        ("Prefect", "https://docs.prefect.io/"),
                        ("Slurm", "https://slurm.schedmd.com/"),
                        ("Apptainer", "https://apptainer.org/"),
                        ("UVA Research Computing", "https://www.rc.virginia.edu/"),
                        ("Supabase", "https://supabase.com/"),
                        ("Render", "https://render.com/"),
                    ]
                ]
            ),
            html.H3("Licensing and copyright"),
            html.P(license_text),
            html.P(
                "External datasets, model weights, documentation and software retain their own licenses and copyright. The pinned BFCL checker retains its upstream Apache-2.0 license and attribution under third_party/bfcl. Dataset declarations do not license dashboard code or model weights; individual repository terms govern each resource."
            ),
            html.H3("Contribute"),
            html.P(
                [
                    source_link(
                        REPOSITORY + "/issues", "Report an issue or suggest a dataset/model"
                    ),
                    " or ",
                    source_link(REPOSITORY + "/pulls", "submit a pull request"),
                    ".",
                ]
            ),
            html.P(
                "Include source references and licensing evidence for new sources, reproducible task/scorer mappings for new capabilities, and focused checks for pipeline or scoring changes. Never commit credentials, model weights, raw datasets or private prediction journals."
            ),
        ]
    )
