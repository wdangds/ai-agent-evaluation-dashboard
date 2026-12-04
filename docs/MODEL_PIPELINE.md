# Two-model deployment pilot

December 4, 2026. The engineering pilot uses **SmolLM2-1.7B-Instruct** and **Granite-3.3-2B-Instruct**, with their existing immutable revisions. Hermes remains deferred because of shared HPC queue time. This deployment selection is separate from eligibility approval and the larger research cohort.

`config/model_deployment_pilot.json` selects the cohort without changing the earlier three-model preflight manifest or invalidating its report hashes. The accepted evaluation policy still describes the originally proposed three-model scored pilot. A scored two-model experiment needs a new resolved protocol, with all shared examples and scoring bindings frozen before inference. The present bundle contains **no benchmark scores**.

Verified locally on December 4: **87 tests passed**; Supabase publication and idempotent replay returned **1 bundle / 3 versions / 3 links**; all four model tables have RLS enabled; hosted read transactions report `transaction_read_only=on`. The CPU-only Prefect Cloud model flow completed successfully. Original report files have not yet been collected from UVA.

## Implemented pipeline

```mermaid
flowchart LR
    PLAN[Pinned two-model plan] --> VALIDATE[CPU validation and evidence collection]
    OLD[Existing user-transcribed smoke observations] --> VALIDATE
    REPORTS[Original reports collected from UVA] --> VALIDATE
    VALIDATE --> DB[(PostgreSQL / Supabase)]
    DB --> DASH[Dash model evidence view]
    GH[Weekly GitHub clock] --> PF[Prefect model evidence flow]
    PF --> VALIDATE
```

The weekly model job is independent of dataset profiling. It validates/replays the committed observation evidence and stores one immutable bundle per content identity. It does not submit Slurm jobs, wait for the queue, download weights, train, or infer model accuracy. New remote HPC results require collection and explicit import; unattended UVA authentication/SSH/polling has not been configured.

`src.evaluation.model_bundle` validates pinned cohort membership, revisions, preflight manifest/fixture/runner hashes, report mode/status, pinned runtime settings and development-task completeness. One invalid file fails the bundle before database writes. Identical copied reports are deduplicated. JSON envelopes and task correctness are not scored by this importer.

Original report hash checks establish integrity against recorded inputs, not independent authentication of the reporting machine. Existing observations are explicitly marked **user transcription**, with `original_report_verified=false`. Original reports imported later remain distinguishable. Source report hashes and resource summaries are retained; private remote paths, prompts, generated text and credentials are omitted from the dashboard payload.

Migrations 003/004 add four tables: migration history, immutable bundles, pinned model versions and bundle/model evidence links. Publication is transactional and idempotent, verifies persisted links, rejects identity collisions and preserves earlier evidence. On Supabase, row-level security is enabled before evidence is inserted, with no anonymous/authenticated policies. Existing tables are unchanged. The dashboard only reads; it merges matching historical evidence for the same model version and preflight hashes so weekly transcription replay cannot hide an already imported original report.

## Use the pipeline now

From the Mac project root:

```bash
# Validate the complete cohort/evidence bundle without database access or GPU use:
.venv/bin/python -m src.evaluation.model_pipeline

# First model schema creation and bundled hosted publication:
.venv/bin/python -m src.evaluation.model_pipeline --target hosted --init-db

# Subsequent imports reuse existing schema and identities:
.venv/bin/python -m src.evaluation.model_pipeline --target hosted

# Or populate the local Docker database (start db first):
.venv/bin/python -m src.evaluation.model_pipeline --target local-compose --init-db

# View Model evaluations in the dashboard:
.venv/bin/python -m src.app --hosted
```

A fresh installation with only the supplied observations should show **1 model bundle / 3 pinned versions / 3 links**: two selected plus one deferred. These are different tables from the dataset pipeline's run/profile/link counts. Repeating unchanged input preserves these counts. New original reports create another bundle and links while reusing model versions.

CPU reports and receipts are under `data/processed/model_pilot/` (gitignored). No credentials are CLI arguments. Hosted connections use the existing private `DATASET_DATABASE_URL` configuration.

## Collect both original reports without another GPU allocation

Upload `scripts/hpc/export_preflight.sh` into the existing UVA project at the same relative path. A small transfer archive is available locally at `data/processed/model_pilot/model-evidence-collection.tar.gz`.

In the **UVA login terminal**, after uploading that archive to your home directory:

```bash
cd "$HOME/agent-preflight-upload/agent-dashboard-preflight"
tar -xzf "$HOME/model-evidence-collection.tar.gz"
bash scripts/hpc/export_preflight.sh
```

This collects matching SmolLM2 and Granite GPU report JSON files from the existing scratch reports directory into `$HOME/agent-preflight-results.tar.gz`. Both models must have a report; the script fails instead of producing an incomplete bundle. It does not resubmit either model.

Download `agent-preflight-results.tar.gz` through Open OnDemand Files to your Mac Downloads folder. In the **Mac project terminal**:

```bash
mkdir -p data/raw/model_reports
tar -xzf "$HOME/Downloads/agent-preflight-results.tar.gz" -C data/raw/model_reports
.venv/bin/python -m src.evaluation.model_pipeline --target hosted
.venv/bin/python -m src.app --hosted
```

Keep that directory for report JSON files from this pinned preflight only. Mixed protocols, altered revisions, missing tasks or mismatched hashes fail the import. Reports with captured infrastructure errors are retained as error evidence, not promoted to a smoke pass. Raw reports remain private and gitignored. Future scored benchmark artifacts need a distinct schema/parser and scoring gate; do not send them through this smoke importer.

## Weekly orchestration and next research step

`python -m src.orchestration.model_flow --target hosted` runs the same import through Prefect, with two publication retries. The existing Monday 07:17 UTC GitHub workflow includes a separate CPU-only model evidence job; it uses the already configured encrypted secrets and uploads its validated bundle artifact. It replays the committed observations until new evidence is deliberately supplied. A scheduled import does not imply a new model evaluation occurred.

CPU preparation update: [EVALUATION_PREPARATION.md](EVALUATION_PREPARATION.md) documents the completed v0.2 protocol, shared 200-example manifest and 27-case scorer validation. Scored generation remains pending.

The staged checklist is:

1. Finish model/source eligibility and terms reviews; bind the upstream evaluator revision.
2. Freeze the shared BFCL manifest: 50 examples from each of the four categories, after validation/deduplication and rendered-context checks for both pinned tokenizers.
3. Validate the prompted adapter/parser and upstream scorer on correct, wrong, malformed and no-call development fixtures. Record hashes, environment and failure semantics.
4. Submit the two models as an array using a scored runner, then collect completed outputs separately. The current `submit_preflight.sh` remains a development smoke helper, not a scored runner.
5. Import predictions and verified scoring outcomes into separate evaluation tables. Publish category denominators, coverage and uncertainty before comparative accuracy.

This deployment step provides model versioning, evidence validation, database persistence, orchestration and a dashboard. Scored model generation, training and automated UVA queue polling remain pending. The [Render dashboard](https://ai-agent-evaluation-dashboard-dio8.onrender.com/) now serves Supabase data successfully.
