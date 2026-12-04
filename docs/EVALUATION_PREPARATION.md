# Frozen two-model evaluation preparation

Verified December 4, 2026. The CPU-side preparation pipeline is implemented and has run against the actual pinned BFCL files and both publisher tokenizers. It selects **200 shared examples** for SmolLM2 and Granite: **50 each** from `simple_python`, `multiple`, `parallel`, and `irrelevance`. This prepares **400 model/example cases**; no scored model generation has occurred.

The active baseline amendment is `config/pilot_evaluation.json`, protocol **agent-tool-eval-two-model-v0.2**. The earlier v0.1 three-model design and development preflight manifest remain historical records; they are not silently overwritten. Hermes stays deferred. Eligibility bounds and failure-accounting principles remain those of v0.1.

## Verified preparation

| Measurement | Observed |
|---|---:|
| Pinned BFCL source rows | 1,040 |
| Valid common-context pool | 1,040 |
| Selected rows | 200 |
| Selected per category | 50 |
| Structural/duplicate/context exclusions | 0 |
| Longest selected rendered SmolLM2 input | 780 tokens |
| Longest selected rendered Granite input | 781 tokens |
| Maximum permitted rendered input | 7,680 tokens |
| Reserved output budget | 512 tokens |
| Synthetic scorer/adapter cases passed | 27 / 27 |
| Project tests passed | 104 |
| Model weights downloaded / GPU jobs submitted | 0 / 0 |

Both chat-template hashes match the user-supplied GPU smoke observations. Real tokenizer checks used Transformers 5.25.1, Hub 2.5.0, tokenizers 0.23.3 and Jinja 3.1.6 in an isolated Python 3.12 environment. The web app's environment/dependencies were not changed. These selected prompt lengths are actual rendered inputs; they replace the descriptive profiling tokenizer lengths for this experiment's context checks.

The public aggregate evidence record is `data/manifests/evaluation_preparation_2026-12-04.json`. The complete frozen artifacts are private, gitignored, under `data/processed/evaluation/<freeze_id>/`. `latest_prepared.json` points to the current artifact directory. Preparation code/configuration changes produce another content identity; an existing frozen directory is never overwritten. No model output or score was used in selection.

## Pipeline and artifacts

1. Check the active protocol, exact two selected checkpoint revisions, publisher metadata/public access, dense architecture, reported size, context configuration, license declarations and publisher chat templates. Pin file hashes and the local research review scope. Parameter counts remain based on user-supplied actual GPU smoke counts; unknown pretraining contamination remains unknown.
2. Verify cached BFCL inputs/gold and Apache-2.0 license evidence at commit `f7cf7359b7ac615a0b294831c5ba2bc95ee4a000`. Bind the matcher to that same commit. The project reviewed pinned publisher cards and repository terms for local baseline evaluation and aggregate reporting; raw task/weight redistribution is outside this workflow.
3. Validate all 27 synthetic scorer/adapter cases before selection. These development fixtures contain no BFCL questions or answers.
4. Validate single-turn user messages, tool schemas, stable IDs and gold coverage. Deduplicate normalized initial user messages plus ordered function definitions across the entire pool, using the lexicographically first category/ID representative. No semantic or near-duplicate/contamination claim follows from zero exact duplicates.
5. Render each candidate through **both** pinned chat templates, without truncation and without adding duplicate special tokens. Reject the candidate for the shared pool if either model exceeds the declared input/total context limit. Template/tokenizer errors fail preparation rather than silently shrinking the pool.
6. Sort eligible IDs in each category by SHA-256 of UTF-8 `42:<category>:<example_id>`, then ID; take the first 50. Insufficient pool size fails preparation rather than shrinking a category.
7. Write artifacts atomically, verify hashes and shared IDs, then publish the local `latest_prepared.json` pointer. Preparation failure preserves the previous pointer.

| File in frozen directory | Purpose |
|---|---|
| `manifest.json` | Content identity, resolved protocol, source/model/tokenizer/code hashes, selected IDs, versions, counts and remaining runtime gate |
| `items.jsonl` | Evaluation inputs with IDs/categories/provenance; **no gold field** |
| `gold.jsonl` | Separate scoring references; never included in model messages |
| `prompts-smollm2.jsonl`, `prompts-granite33.jsonl` | Exact rendered prompts, token counts and prompt hashes; identical ordered example IDs |
| `exclusions.jsonl` | Structural, duplicate and shared-context exclusions with reasons; empty on this run |
| `scorer_validation.json` | Synthetic case outcomes and exact upstream scorer provenance |
| `preparation_report.json` | Pool, quota, exclusion and rendered-length counts |

The independent verifier checks all recorded artifact hashes, ID/order consistency across inputs/gold/both models, category quotas, duplicate initial inputs, absence of gold fields in inference inputs, prompt hashes/budgets and scorer validation status. Offline preparation additionally reloads/rechecks the pinned tokenizers and source cache. The verifier alone does not retokenize prompts or regenerate the sample.

## Scoring and interface boundaries

`src/evaluation/adapter.py` defines the new shared prompted interface. Both models receive the same task/tool content through their own publisher chat templates; Granite uses `thinking=false`. Native tool templates are a separate future track. Responses must be finite, duplicate-key-free JSON with exactly a `calls` list, and each call must have exactly `name` and object-valued `arguments`. Empty `calls` expresses abstention. Markdown fences, top-level arrays, explanatory text, invented envelopes and output repair are not accepted. No generated call is executed. The scorer’s `parseable` flag means compliance with this declared calls format, rather than JSON syntax alone; a top-level array can be valid JSON and still fail this interface.

For the three call-required categories, `src/evaluation/bfcl_scorer.py` invokes the **unmodified pinned upstream Python AST matching code**. `third_party/bfcl/` retains its exact source hashes, license and attribution. Local import wiring supplies only Python constants and a project registry entry with dotted function names preserved; unused Java/JS conversion paths fail closed. The full upstream provider/inference registry is not loaded. Matching retains upstream argument alternatives, string normalization, type rules and order-independent parallel matching; raw string equality is not substituted. Unexpected checker failures propagate as infrastructure errors.

**Abstention deliberately uses a stricter project rule:** only valid `{"calls": []}` earns credit for irrelevance. The pinned upstream relevance runner can credit decoding failures; this pilot counts malformed/text-only output as a failure, consistent with the project's malformed-output policy. The JSON interface and this rule are versioned explicitly. Results must be labeled **project-specific BFCL subset**, never official BFCL leaderboard scores. [Pinned upstream matcher](https://github.com/ShishirPatil/gorilla/blob/f7cf7359b7ac615a0b294831c5ba2bc95ee4a000/berkeley-function-call-leaderboard/bfcl_eval/eval_checker/ast_eval/ast_checker.py), [upstream relevance runner](https://github.com/ShishirPatil/gorilla/blob/f7cf7359b7ac615a0b294831c5ba2bc95ee4a000/berkeley-function-call-leaderboard/bfcl_eval/eval_checker/eval_runner.py).

Synthetic validation covers correct/wrong tool choice, wrong/missing/extra arguments, bool/integer distinction, unrequested calls, reordered parallel calls, duplicate-call multiplicity, dotted names, upstream string normalization, no-call decisions, malformed/wrapped/ambiguous/non-finite JSON and code-like text. Passing 27 cases validates these behaviors; it does not establish exhaustive correctness or model accuracy.

## Commands

The existing `.venv-evaluation` is installed separately from the dashboard environment. For a fresh installation with Python 3.12:

```bash
python3.12 -m venv .venv-evaluation
.venv-evaluation/bin/python -m pip install -r requirements-evaluation.txt

# First preparation: public pinned tokenizer/card metadata and missing source files only.
.venv-evaluation/bin/python -m src.evaluation.prepare --online

# Complete offline replay using hash-verified cached source files and pinned tokenizers:
.venv-evaluation/bin/python -m src.evaluation.prepare

# Standalone synthetic validation (no Transformers or GPU needed):
.venv/bin/python -m src.evaluation.validate_scorer

# Independent frozen artifact verification (no tokenizer downloads):
.venv/bin/python -m src.evaluation.prepare --verify data/processed/evaluation/FREEZE_ID
```

Use the directory shown in `latest_prepared.json` in place of `FREEZE_ID`. Successful unchanged offline replay reuses the same freeze ID and selected IDs. There is no new weekly preparation schedule: the evaluation sample stays fixed while weekly dataset profiles and model evidence imports continue independently. A newly discovered source revision is not automatically substituted into a held-out evaluation.

## Next GPU work

Build a scored runner that consumes this frozen bundle, checks every binding and records a separate resolved run manifest. Before inference, it must verify the actual UVA container/software/template identities, record the container hash and GPU, enforce generation budgets/deadlines, and checkpoint every prediction. The existing site container was observed during development, but its mutable filename is not an immutable image hash. Model loading/generation and full scored-run environment validation remain pending.

Submit two array tasks with one GPU at a time by default, then collect results separately from queue submission. Preserve bad/truncated/timeout outputs as model/budget failures; retry only infrastructure failures under recorded limits. Gold remains in the scoring stage. Add scored prediction/result storage and per-category denominators, uncertainty and coverage to the dashboard afterward. Existing smoke evidence is not converted into benchmark accuracy. Collect the original smoke reports alongside this work; they have not been imported yet.
