# Expanding model coverage and supporting valid comparisons

Agreed eligibility rules remain in `EVALUATION_PROTOCOL.md`. Three models are the pipeline pilot, not the final research cohort. The original 13 records came from the newest 100 text-generation repositories plus a 100-download threshold; they were not a count of all eligible HF models.

## Discovery now implemented

`python -m src.models.discovery --limit-per-query 200` collects public, ungated text-generation metadata through 11 bounded queries:

- One recent-model query without a size filter, retaining models with missing indexed size.
- Downloads and likes queries in each of three size ranges: 0.5–2B, 2–4B, and 4–8B.
- Four model-ID keyword searches: instruct, tool, function, and agent, without a size filter.

The SDK follows result pagination within each query's limit. Up to 2,200 results may be observed before overlap is removed; the unique count is determined by the API response. Discovery no longer requires 100 downloads. Size-filtered listings improve yield, while the unfiltered searches retain candidates needing size review. Filters, sorting, pagination and returned metadata are supported by the [Hub API](https://huggingface.co/docs/huggingface_hub/en/package_reference/hf_api).

The collector records query provenance, query counts/caps, model ID/SHA, Hub-reported safetensors parameter total, license/base-model card fields and config metadata where present. Model-ID/SHA pairs preserve revision history. Queries that fail are recorded as partial; the process exits unsuccessfully and retains the last fully completed catalog. No weights are fetched.

Outputs (gitignored):

| File | Meaning |
|---|---|
| `data/raw/huggingface/models_<timestamp>.json` | Per-query observations and failures |
| `data/processed/hf_model_catalog_latest.json` | Latest completed deduplicated catalog |
| `data/processed/hf_model_discovery_summary.json` | Latest completed search counts and coverage limits |
| `data/processed/hf_model_discovery_attempt_latest.json` | Most recent attempt, including failures |
| `data/processed/known_hf_models.json` | Previously observed repository revisions, including successful observations from partial searches |
| `data/processed/new_hf_models.json` | Revisions newly observed in the latest completed run |

The preliminary screen distinguishes outside-cohort size/access evidence, missing metadata, and a reported size/access/license-presence match. **A match is not eligibility approval:** reported tensor totals require review for completeness/quantization, a license string is not a terms review, and architecture, instruction/tool interface, context, runtime and smoke checks remain unverified. `evaluation_status` remains `needs_review` for discovered records.

This is a broad candidate pool, not a census or a representative random sample. Keyword search matches repository IDs, tags may be missing, top-k rankings favor popular projects, and query caps can omit candidates. Further expansion should add curated publisher sources, benchmark-supported model lists, missing-tag searches, and a backfill strategy. Never label bounded-search results “all HF models.”

## First expanded collection result

The completed public API collection on December 3, 2026 (America/New_York; stored observation timestamps are UTC) returned **1,806 unique repositories** across 11 queries and 2,200 observed query results. Initial screen counts:

| Preliminary result | Repository count |
|---|---:|
| Reported size/access and license-presence match | 758 |
| Missing size/access/license metadata requiring review | 815 |
| Outside initial size/access cohort | 233 |
| Approved for evaluation | 0 |

Among the 758 preliminary matches, size-band counts are **0.5–<2B: 267, 2–<4B: 225, 4–8B: 266**. These are reported tensor totals, not a completed verification of full-model parameters or dense/instruction/tool eligibility. License presence does not establish permission review. No API query failed; all reached their 200-result caps, so coverage is bounded. Detailed evidence remains in the raw and processed artifacts above.

## Candidate review completed

See [MODEL_REVIEW.md](MODEL_REVIEW.md): all 758 preliminary matches now have cached source cards/configs/file inventories; 500 have a supported single-family mapping, 97 are priority review candidates, and a 48-model queue spans 16 family groups. No model is evaluation-approved.

## Recommended full-study design

Target **30–60 eligible checkpoints**, if the reviewed pool and HPC budget permit. This is a practical coverage target, not a statistical sample-size guarantee.

- Aim for 10–20 checkpoints in each of the three size strata; separate general instruction models from specialist tool/agent fine-tunes where evidence supports the distinction.
- Seek at least six distinct base-model families, preferably eight or more. Record exact parent checkpoints as well as broader family labels.
- Avoid dominance by one family: aim for no more than 25% of the main cohort from one family, and no more than three fine-tuned derivatives of the same exact parent checkpoint. Extra variants can be analyzed in a separate within-family study.
- Do not count revisions, mirrors, quantized copies or LoRA adapters as independent base models. Different fine-tunes are legitimate checkpoints, but they are related observations.
- Freeze the review-complete candidate pool at a recorded cutoff. Apply declared quotas and a recorded random seed within each available stratum; do not choose final models after viewing their test accuracy.
- Report shortages rather than relaxing accepted access/license/size rules or inventing family diversity. Report selected/eligible/discovered counts, selection probabilities if defined, and each exclusion reason.
- Keep the initial 200-example pilot for debugging. For final measurements, determine test-set size from desired precision, task diversity, paired differences and measured compute cost. A bigger model cohort does not make 50 examples/category precise.

## What makes the comparison credible

There are different units of evidence:

1. **Test examples:** determine precision of a particular model's measured task performance. More diverse, adequately sized held-out tasks help here.
2. **Model checkpoints and families:** determine the breadth of model comparisons. Many fine-tunes of one parent do not establish broad family coverage.
3. **Datasets/tasks:** determine how far performance findings can generalize across tasks and benchmark construction methods.

Thirteen well-reviewed diverse models can support valid comparisons about those models. Sixty closely related or selectively chosen models can still support biased conclusions. The study should describe its target as the eligible, discovered and reviewed population under the stated rules/date, and acknowledge omissions.

Use the same frozen test examples for each directly compared model and report per-task scores, denominators, uncertainty and failures. Use paired comparisons because models see the same tasks. Account for related test examples and model families when claiming broader effects, and adjust for multiple comparisons if testing many pairwise hypotheses. Size and fine-tuning differences are descriptive associations unless the design actually controls the other factors.

If model inspection/debugging uses the scored pilot outcomes, create a separately frozen held-out set for final confirmatory results. A final cohort too large for the common context pool may require a new protocol/sample manifest; do not silently alter the original pilot examples when adding models.

## Execution stages

| Stage | Goal | Initial budget |
|---|---|---|
| Broad discovery | Build candidate metadata pool | Bounded API queries; no model downloads |
| Review/screening | Apply accepted rules and map parent/family relationships | Review all usable size candidates and unknown-size relevant candidates |
| Pipeline pilot | Validate adapters, resource estimates and scoring | 3 models × 200 shared examples |
| Full study | Compare a frozen diverse eligible cohort | Target 30–60 checkpoints; example count and datasets determined before final runs |
| Weekly additions | Maintain a growing catalog/results history | Evaluate reviewed new/changed revisions within measured HPC budget |

Weekly additions should not silently redefine the frozen study cohort. Keep a reproducible study snapshot alongside the dashboard's growing observational catalog. Record actual GPU minutes per case during the pilot before promising a full-study completion date.
