# Supabase publication and Prefect orchestration

## Verified state on December 4, 2026

- Supabase PostgreSQL is connected. The initial saved bundle was published and replayed with **1 run / 6 profile versions / 6 links**.
- A fresh **online** Prefect flow then checked source APIs, profiled all six selected files, loaded Supabase and verified its links. Its run is `20261204T050937813567Z`, with **2 runs / 6 versions / 12 links** in the hosted database. A new run adds links but reuses unchanged profile identities; this is expected, not duplication.
- Your existing Prefect Cloud profile was already authenticated. Both a saved-report replay and the fresh complete flow finished successfully there. No database URI or API key is a flow/task parameter or persisted task result.
- The dashboard supports `--hosted` and reads Supabase with per-transaction read-only settings. The live connection reports `transaction_read_only=on`.
- The implementation was published through [PR #1](https://github.com/wdangds/ai-agent-evaluation-dashboard/pull/1). The weekly GitHub workflow is active on `main`, and all three encrypted secrets are configured. [Its first manual hosted run](https://github.com/wdangds/ai-agent-evaluation-dashboard/actions/runs/47277151696) passed in 1 minute 29 seconds, with Prefect Cloud reporting Completed and a 10.2 MB report artifact retained.
- That GitHub run published bundle `20261204T055352697263Z`. Supabase now has **3 runs / 6 profile versions / 18 links**, with the same 125,300 rows represented in each full scan. The first scheduled Monday execution remains to be observed; the cron is active. All **76 tests** passed locally, in an isolated checkout, and in GitHub CI.
- This is still the initial three-dataset profiling bundle. Publishing it does not approve or profile the 299 discovery candidates, run model evaluation, or deploy the web application to Render.

## Responsibilities

```mermaid
flowchart LR
    GH[GitHub Actions: weekly clock] --> PF[Prefect flow: stages and retries]
    PF --> API[HF and GitHub source APIs]
    API --> PROFILE[Bundle validation and profiles]
    PROFILE --> DB[(Supabase PostgreSQL)]
    PF --> CLOUD[Prefect Cloud: run and task states]
    DB --> DASH[Dash: read-only explorer]
```

GitHub is the one scheduled trigger: Monday **07:17 UTC** (02:17 EST / 03:17 EDT). Prefect handles task state and database retries. Do not also create a Prefect cron for the same work. GitHub runners do not depend on your laptop staying awake. A local Prefect server/worker is not required when Cloud credentials are provided.

## Private configuration

Supabase API keys authenticate its Data API and are not database passwords. Our SQLAlchemy loader uses a PostgreSQL URI instead. In Supabase **Connect**, choose **Session pooler**, port **5432**, for IPv4 connectivity. Replace the database-password placeholder and URL-encode reserved password characters. Keep TLS parameters; the helper adds `sslmode=require` in memory if absent and rejects explicitly insecure modes. [Supabase connection documentation](https://supabase.com/docs/guides/database/connecting-to-postgres)

The helper resolves `DATASET_DATABASE_URL` in this order:

1. The process environment, including a GitHub encrypted secret.
2. The private `.env.hosted` file.
3. The existing private project `.env` file (when using the default configuration path).

It never substitutes the local `DATABASE_URL`. Your supplied hosted URI is currently in `.env`; that local database configuration remains intact. `.env` and `.env.*` private files are excluded from Git and Docker builds. `.env.hosted.example` is a blank configuration template, not a credential.

Keep the Supabase session/direct connection for this pipeline and dashboard. Port 6543 transaction pooling is deliberately not accepted by this helper. Neon PostgreSQL URIs are also supported, but the current project uses Supabase.

## Check, publish and inspect

Use the existing `.venv`, or install `requirements-orchestration.txt` in a separate Python 3.12 environment. It includes the minimal CPU profiling requirements and Prefect 3.8.6; no GPU/model runtime is installed.

```bash
# Read-only connectivity and table-count check:
.venv/bin/python -m src.datasets.hosted_database --check

# First hosted schema initialization and saved-bundle upload only:
.venv/bin/python -m src.datasets.hosted_database --publish --init-db

# Read-only comparison of stored links with the latest saved bundle:
.venv/bin/python -m src.datasets.hosted_database --verify

# Full API -> profile -> Supabase run through Prefect:
.venv/bin/python -m src.orchestration.dataset_flow --target hosted --workers 2

# Read hosted profiles in the local dashboard:
.venv/bin/python -m src.app --hosted
```

Open <http://localhost:8050>. If a local preview already occupies that port, add `--port 8051`. On Render, set `DASHBOARD_DATABASE_TARGET=hosted` and `DATASET_DATABASE_URL` in the service environment. Gunicorn still uses `src.app:server`. Render deployment has not been performed.

`--report PATH` replays a saved report without extracting again and without replacing the latest-complete pointer. The target can also be `none` for reports only or `local-compose` for the local Docker database. `--offline` prevents source HTTP requests using the validated cache; it does not disable the database connection or Prefect Cloud monitoring.

## Flow stages and failure behavior

1. **validate-bundle:** check pinned inputs and runtime options.
2. **extract-validate-profile-bundle:** run the existing bundle profiler; HTTP retries and per-source isolation stay in the shared implementation.
3. **verify-saved-report:** inspect its pipeline status and identity.
4. **persist-and-verify-bundle:** one idempotent database transaction, followed by link/count verification; two retries at 5/15 seconds for task failures.
5. **publish-latest-complete-pointer:** promote only after successful requested database publication. Failed extraction does not replace the previous complete pointer.

Data-quality findings remain `completed_with_findings`, not a successful accuracy benchmark or a software failure. Failed scans can be stored for audit and still fail the flow. Database failures fail the flow and preserve the previous pointer. `orchestration.json` beside each report records the latest flow ID, target, outcome and verified database counts. Raw files remain outside PostgreSQL; hosted reports retain source hashes and source metadata.

For Supabase only, `--init-db` also applies checksum-recorded migration `002_supabase_profile_rls.sql`, enabling row-level security on this project's four profiling tables. No anonymous/authenticated Data API policies are added. Server-side loading uses the database owner; browser requests go through Dash. Existing unrelated tables are not changed.

## Weekly operations and setup for another installation

The workflow and its source, configuration, requirements and migrations are now published on the default branch. The scheduled trigger is active for Monday 07:17 UTC. A manual GitHub/Prefect/Supabase run is verified; a scheduled Monday run has not occurred yet. For another installation, publish the complete implementation rather than only the YAML.

The three encrypted secrets are already configured. To configure another authorized installation or replace credentials later, use stdin rather than copying credentials into shell arguments or chat:

```bash
.venv/bin/python -m src.orchestration.github_setup --apply --include-prefect-cloud
```

This writes `DATASET_DATABASE_URL`, `PREFECT_API_URL` and `PREFECT_API_KEY` to `wdangds/ai-agent-evaluation-dashboard` through the authenticated GitHub CLI, passing values only on stdin. It prints secret names only. It reads the already configured Prefect Cloud profile; a separate Prefect login is needed only if that profile is unavailable.

The first manual run has passed. Trigger another on demand with:

```bash
gh workflow run dataset-profiles.yml --repo wdangds/ai-agent-evaluation-dashboard
gh run list --workflow dataset-profiles.yml --repo wdangds/ai-agent-evaluation-dashboard --limit 5
```

Verify its success in GitHub and Prefect Cloud, the new run in Supabase, and that Dash displays it. The workflow retains report evidence for 30 days and serializes overlapping runs. Without a database secret it generates reports only; without Cloud secrets it uses a temporary local Prefect API, so run states are not retained in your Cloud workspace. GitHub scheduling is best effort and runs the default branch. [Prefect workflow documentation](https://www.prefect.io/docs/v3/how-to-guides/workflows/write-and-run), [GitHub scheduled workflows](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)

## Model evidence branch

The same weekly clock now has an independent CPU-only model evidence job and Prefect flow. It replays the two-model deployment cohort and existing smoke observations; newly collected original reports can be imported separately without waiting for another GPU job. See [MODEL_PIPELINE.md](MODEL_PIPELINE.md) for the exact boundary, schema and collection commands. Scored GPU evaluation and automatic UVA queue polling remain pending.

## Discovery and coverage branch

The same Monday clock also runs `src.orchestration.catalog_flow`: bounded HF model/dataset discovery, explicit curated head checks, immutable metadata snapshots and Supabase publication. The dashboard's Discovery & coverage view combines those snapshots with imported scored results by exact revision. Metadata refreshes do not submit UVA jobs or download all weights; selected Slurm jobs own weight downloads. See [DISCOVERY_CATALOG.md](DISCOVERY_CATALOG.md) for status definitions, first schema initialization, limits and replay commands.

## Database-wide report

After the catalog and both profiling branches finish, the same weekly workflow runs `python -m src.orchestration.profiles report --target hosted`. The `agent-dataset-database-report` Prefect flow reads compact published aggregates and exports the shared report, dataset sheets and completeness summary. BFCL, Glaive and ToolACE are included through the same evidence adapters. A manual `report_only=true` dispatch skips source and model jobs. See [DATASET_REPORTING.md](DATASET_REPORTING.md) for outputs, provenance and limitations.
