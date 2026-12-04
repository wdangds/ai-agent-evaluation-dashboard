# Target architecture

This is the design for the revised project, not a claim that every component exists. See [ROADMAP.md](ROADMAP.md) for implementation status and acceptance criteria.

## Data flow

```mermaid
flowchart TD
    HF[Hugging Face Hub API] --> RAW[Immutable raw observations and manifests]
    GH[Benchmark authors: GitHub REST API] --> RAW
    DV[Dataset Viewer API and pinned dataset files] --> RAW
    RAW --> ETL[Normalize, validate, resolve canonical identities]
    ETL --> PG[(PostgreSQL: local Docker / hosted Neon or Supabase)]
    PG --> REVIEW[Dataset and model eligibility review]
    REVIEW --> PROFILE[Dataset content profiling and data sheets]
    PROFILE --> PG
    REVIEW --> QUEUE[Revision-aware evaluation queue]
    QUEUE --> BRIDGE[Approved HPC submission / polling worker]
    BRIDGE --> SLURM[UVA Slurm GPU jobs]
    SLURM --> ART[Predictions, logs, manifests and optional checkpoints]
    ART --> COLLECT[Validate completed artifacts and import results]
    COLLECT --> PG
    PG --> DASH[Dash app.py on Render]
    PG --> REPORT[Statistical tables and dataset documentation]
    WEEKLY[Weekly GitHub Actions trigger] --> FLOW[Prefect flow or pipeline CLI]
    FLOW --> RAW
    FLOW --> PROFILE
    FLOW --> QUEUE
    FLOW --> COLLECT
```

The current implementation covers Hub discovery, normalization, metadata loading, card enrichment, manual benchmark review, model downloading, and a pinned HF/GitHub dataset profiling bundle with transactional profile storage. The Dash explorer reads those stored profiles and source evidence from local PostgreSQL or Supabase; see [DASHBOARD.md](DASHBOARD.md). A complete Prefect Cloud flow refreshed source APIs, profiled the bundle and published Supabase successfully on December 4, 2026. The weekly/manual GitHub trigger is active on the default branch; its first hosted run passed and published a third bundle run to Supabase. Scored model evaluation, a general HPC bridge and Render web hosting remain planned. See [ORCHESTRATION.md](ORCHESTRATION.md).

## Keep the two research outputs distinct

**Dataset benchmarking** measures the data: coverage, splits, schema, missingness, duplicates, tool/turn complexity, documentation and reproducibility. It produces data sheets and a comparative statistical report. It does not require every discovered dataset to run against every model.

**Model benchmarking** measures model behavior against a reviewed evaluation subset: valid calls, argument accuracy, tool selection, execution/task success, and runtime under a pinned protocol. Broadly discovered training data can inform the catalog without becoming held-out evaluation data.

A weekly batch should refresh discovery and profiles, enqueue changed approved evaluation inputs, and collect completed results. Training is a separate, explicitly labeled experimental stage if required by the project; trained checkpoints must retain their training-data provenance and baseline comparison.

## Storage and keys

The implemented schema is in `src/db.py`, `src/datasets/profile_store.py`, migration 001 and `database_schema.dbml`. Seven legacy tables record dataset repository identities, observations, tags, current card enrichment, and canonical benchmarks. Four additional tables preserve migration history, profile runs, immutable profile versions and run/profile links. The dashboard queries the latest completed run and its linked versions with read-only PostgreSQL transactions.

Planned additions:

| Entity | Grain / key | Purpose |
|---|---|---|
| Pipeline run | Run UUID | Stage states, counts, errors and freshness |
| Raw artifact / API request | Run + request/artifact identity | Request parameters, timestamps, hashes, source URL, durable location |
| Dataset version | Canonical/source identity + repo SHA | Preserve historical inputs; distinguish mirrors and versions |
| Dataset split | Dataset version + config + split | Exact counts, schema, train/eval purpose |
| Dataset profile | Split + profiler version + sample specification | Reproducible measurements, coverage and method |
| Review history | Source/version + review event | Evidence, reviewer, time and inclusion/exclusion reason |
| Model version | HF model ID + SHA | Parameters, architecture, license, tool support and storage manifest |
| Evaluation protocol | Version/hash | Adapter/evaluator revision, prompt, decoding, seeds and metric definitions |
| Evaluation job/run | Model version + split version + protocol + replicate | Unique queued work, Slurm ID, state, attempt and completion |
| Metric result | Completed run + metric + slice | Numerator/denominator, unit, uncertainty and hardware context |
| Training run (if used) | Run UUID + training configuration | Base model, train/validation data, checkpoint, hyperparameters |

Keep full weights, datasets and prediction files on durable HPC/artifact storage, with database references and checksums. Do not place them in Render's image or attempt to fit them into a small hosted PostgreSQL tier. A shared queue needs atomic claims, leases, deduplication and explicit retry state.

## Hosting decision

Use **Neon** by default because the course already uses it and this application needs hosted PostgreSQL. **Supabase** is a valid alternative when its additional storage/auth features are useful. Both can be accessed through SQLAlchemy/psycopg with the provider's TLS and connection settings; neither requires rewriting the relational model.

At the December 3, 2026 review, Neon advertises a free plan with **1 GB storage and 100 CU-hours per project**. Budget around metadata and aggregates and recheck limits before provisioning. [Neon pricing](https://neon.com/pricing)

Supabase advertises a **500 MB free database**; free projects may pause after low activity over a week. A weekly batch alone should not be assumed to prevent pausing. [Supabase pricing](https://supabase.com/pricing), [pausing policy](https://supabase.com/docs/guides/platform/free-project-pausing)

Use Render for the Dash web service. Free web services sleep after 15 idle minutes and lose local filesystem changes on restart/redeploy; free Render PostgreSQL expires after 30 days. Keep durable data in the external database/artifact store, and treat cold-start delay as a demo constraint. [Render free-service documentation](https://render.com/docs/free)

## Scheduling and integration boundaries

Proposed weekly cron: Monday 07:17 UTC (`17 7 * * 1`). GitHub Actions can invoke a pipeline entry point or a Prefect flow. Choose one scheduler, and keep orchestration state outside a temporary runner. Scheduled runs may be delayed; show last-success timestamps in the dashboard. [GitHub schedule documentation](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)

UVA GPU computation runs through Slurm. An approved worker or SSH bridge submits jobs and later collects results; unattended access, network reachability, credentials and MFA policies must be confirmed. Hosted CI must not assume it can authenticate to the cluster. Batch submission and collection should be separate stages so the web service and a GitHub runner do not wait through HPC queues.

Raw extraction should preserve each observation. Revision-pinned enrichment can reuse cached inputs. Transformation must be deterministic; loads must be transactional and replay-safe. Publish completed validated results, retain the last good dashboard data on failure, and expose stale/failed state.

For reproducible profiling, use immutable dataset revisions or retain the retrieved files and hashes. Dataset Viewer endpoints are useful for split/schema/statistics discovery, but their availability is not universal and a live API response alone does not pin historical content. [Dataset Viewer API](https://huggingface.co/docs/dataset-viewer/quick_start), [statistics support](https://huggingface.co/docs/dataset-viewer/statistics)
