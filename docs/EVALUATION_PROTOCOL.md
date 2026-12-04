# Eligibility rules and evaluation protocol v0.1

The active two-model baseline amendment and completed CPU preparation are documented in [EVALUATION_PREPARATION.md](EVALUATION_PREPARATION.md) and `config/pilot_evaluation.json` (v0.2). The three-model proposal below is retained as the historical v0.1 design.

Defined December 3, 2026. This document sets the initial project policy and pilot design. Numerical budgets are project choices, not UVA allocation limits. The policy is recorded in `config/evaluation_policy.json`; the user has accepted the rules, and discovery performs a preliminary size/access/metadata screen only; full eligibility checks are not yet enforced. No model or dataset is approved just because this document exists.

For expansion beyond the three-model pipeline pilot, see [MODEL_COHORT.md](MODEL_COHORT.md): target 30–60 reviewed checkpoints with family/size diversity. The counts below describe the original local snapshot before expanded discovery.

## 1. Current evidence and gaps

| Decision | What the code/data provides | What is missing |
|---|---|---|
| Model selection | 13 local candidates; IDs, SHA, text-generation tag, access flags, downloads/likes/tags | Verified total parameters, license/terms, instruction/tool interface, supported runtime, context capacity and resource smoke test |
| Original model filter | Text generation; public; ungated; at least 100 downloads | Task-specific eligibility; popularity currently substitutes for relevance |
| Dataset selection | 299 candidate repositories; all locally unreviewed; tags/URLs and observation history | Canonical identity, task relevance, purpose/splits, content/schema validation, license/access and runnable evaluator |
| Dataset review | `verified` / `rejected` / `unreviewed` identity review and canonical benchmark mapping | Separate catalog eligibility, evaluation eligibility, evidence and exclusion reasons |
| Evaluation | SHA-pinned model downloads | Dataset/evaluator pins, sample manifest, model adapter, decoding protocol, per-example outputs and metric computation |

Some existing names contain `27B`, `30B`, `GGUF`, or `adapter`; some dataset IDs describe results or course certificates. These are screening signals only. Verify the underlying metadata rather than inferring eligibility from names. The current HF benchmark flag and keyword matches do not establish quality or author provenance.

## 2. Research questions and task taxonomy

Model question: **How do accessible, moderate-size instruction/tool models differ in function-call correctness and resource use under the same task inputs and a recorded inference protocol?**

Dataset question: **Which agent/tool-use datasets exist, what do they cover, how usable and reproducible are they, and where are their quality/coverage gaps?**

| Task code | Meaning | Initial model pilot |
|---|---|---|
| `single_call` | One tool supplied; produce the appropriate call and arguments | Included |
| `tool_selection` | Several tools supplied; select the appropriate tool | Included |
| `parallel_calls` | Produce multiple independent calls for one request | Included |
| `abstention` | Available tools cannot satisfy the request; make no tool call | Included |
| `multi_turn` | Use tool results across conversation turns | Later |
| `planning_task_completion` | Complete a goal through multiple dependent actions | Later |
| `environment_agent` | Interact with a browser, code environment, simulator or other stateful environment | Later |

All seven categories can enter the dataset catalog now. A dataset may carry multiple labels. Generic QA, sentiment, image classification, ordinary code completion and datasets merely mentioning “agent” do not qualify without an actual action/tool/task component. An agent coding benchmark can qualify; a collection of unrelated code snippets does not automatically qualify.

Function calling is one component of agent behavior. The pilot cannot substantiate claims about end-to-end agent competence.

## 3. Model eligibility

A model revision enters the main v0.1 cohort only when all applicable checks pass:

| Rule | v0.1 decision |
|---|---|
| Source/access | Downloadable HF weights and tokenizer/config; public and ungated for unattended initial runs. Gated candidates can be revisited after access is established. |
| Size | **500,000,000–8,000,000,000 total parameters inclusive**, evidenced by Hub tensor metadata/config and a recorded source. Do not use repository file size or name as the estimate. |
| Architecture | Dense text-generation model for the initial cohort. MoE is deferred; record total and active parameters separately when later supported. |
| Checkpoint | Complete pretrained/instruction/tool checkpoint. Adapter-only repositories need a pinned compatible base and are deferred from the initial cohort. |
| Interface | Instruction/chat capable, with either a supported native tool interface or a documented generic prompting adapter. Specialist tool fine-tuning is not required. |
| License | Record the actual license and terms, with a source URL; verify the intended evaluation and artifact use. Missing/unclear terms mean `needs_review`. |
| Revision | Immutable commit SHA for weights, tokenizer and configuration; retain a download manifest. |
| Runtime | Supported by the chosen pinned inference runtime; model-specific code/dependencies require explicit reproducibility review. |
| Context | Supports the pilot's 8,192-token context; all final pilot inputs plus output reservation must fit for every selected model. |
| Resources | Load and generate on one pilot GPU with the recorded precision/context configuration, within the job budget. |

Use BF16 when the common hardware/runtime supports it; otherwise define one FP16 protocol for the compared cohort. v0.1 excludes quantized/GGUF-only artifacts from the main cohort to keep precision consistent. Quantization and base-model experiments can be separate tracks later. Do not treat a model failing the current cohort constraints as a generally bad model.

**Remove the 100-download hard threshold from evaluation eligibility.** Retain downloads as a descriptive field or scheduling priority. A new or specialized model can be valuable; a popular model may be unrelated.

Do not require a minimum evaluation accuracy to remain eligible. A valid adapter with poor model outputs is a result, not a reason to remove a model. Smoke checks establish loading, valid inputs and output capture; they must not screen out weak models based on held-out performance.

Select three pilot models, aiming for one each in [0.5B, 2B), [2B, 4B), and [4B, 8B]. Prefer at least two model families when eligible choices exist. This is a small feasibility sample, not a representative estimate of all HF models. Freeze the selected revisions before examining pilot scores. Specific model IDs remain unbound until metadata review.

## 4. Dataset eligibility: catalog versus model evaluation

### Broad catalog

Include a source when it has verifiable agent/tool/action-task relevance, an identifiable source/version, and enough evidence to describe its purpose. Retain original-language and modality labels; English/text-only is a pilot execution restriction, not a catalog restriction.

Training-only, multilingual, multimodal, environment-dependent and currently inaccessible datasets can be cataloged with explicit limitations. Missing licenses or inaccessible content permit a metadata-only entry with `download_allowed=false` pending review. A missing card, label or field is a finding, not an invitation to invent the value.

Exclude unrelated keyword hits, certificates, directories, pure leaderboard score tables, generated evaluation outputs without task inputs, and unrelated repositories from the task-dataset catalog. Record the exclusion reason. A useful results dataset can be retained as a different source type, rather than counted as another task benchmark.

Group mirrors and reformattings under a canonical benchmark identity, while preserving source/version relationships. Treat translated/filtered/extended derivatives as labeled variants; do not silently count them as independent benchmarks or equivalent copies.

### Runnable evaluation suite

A catalog entry must additionally satisfy:

- The exact version/config/split and content hashes can be pinned and retrieved under the recorded terms.
- It supplies task inputs, tool definitions/action spaces, and gold answers or a reproducible evaluator.
- Its held-out status and any known relationship to model training data are documented. Unknown pretraining exposure is `unknown`, not `clean`.
- A pinned adapter and evaluator handle the selected task without untracked external services.
- The initial slice is text-based, English, offline and deterministically scoreable. Live paid APIs, LLM judges, browser environments and multi-turn simulation are deferred from this pilot.
- Required fields parse successfully, stable example IDs exist or are reproducibly generated, and source counts reconcile. Invalid items are recorded during preflight, before model outputs are seen.
- The same frozen example manifest is used for every compared model.

Training-only data can remain in the catalog but must not be relabeled a held-out test set. Public benchmark exposure means contamination cannot be ruled out; known direct fine-tuning on the selected test examples gets a separately labeled contaminated result, outside the main comparison table. Keep unknown-exposure findings visible in all reporting.

### Review states

Keep these separate from the existing canonical identity field:

| Field | Allowed values | Meaning |
|---|---|---|
| `verification_status` | Existing unreviewed / verified / rejected | Existing source-to-benchmark identity review |
| `catalog_status` | needs_review / included / excluded | Fits the dataset catalog |
| `evaluation_status` | needs_review / eligible / deferred / excluded | Fits a named evaluation cohort/protocol |
| `content_status` | metadata_only / sampled / complete | What content has actually been examined |

Use `deferred` for a known temporary incompatibility (for example, the pilot does not run browsers). Use `excluded` for a documented rule failure. Missing evidence means `needs_review`. Every decision requires policy version, reviewer, timestamp, reason codes and evidence URLs/artifact references. A dataset being `verified` does not automatically make it evaluation-eligible.

## 5. Pilot: a project-specific BFCL subset

Use author-maintained **Berkeley Function Calling Leaderboard** data/evaluator as the first candidate to bind, subject to access/license/content checks. BFCL distinguishes native function calling and prompting and provides an AST-based evaluator; its code supports selected test IDs. These features fit a small offline pilot. [BFCL project](https://github.com/ShishirPatil/gorilla/tree/main/berkeley-function-call-leaderboard), [leaderboard methodology](https://gorilla.cs.berkeley.edu/leaderboard.html)

Proposed categories: `simple_python`, `multiple`, `parallel`, and `irrelevance`. Keep their exact upstream names, but inspect their pinned definitions: the original BFCL description defines `multiple` as selecting among several supplied functions. Do not confuse this with multi-turn planning. [Category names](https://raw.githubusercontent.com/ShishirPatil/gorilla/main/berkeley-function-call-leaderboard/TEST_CATEGORIES.md), [original category definitions](https://gorilla.cs.berkeley.edu/blogs/8_berkeley_function_calling_leaderboard.html)

Pilot design:

- **Three models × 200 shared examples = 600 scored model/example cases**, for one interface track and one generation each.
- Select **50 examples per category**, with seed `42`, after integrity, language and shared-context preflight. Require at least 50 eligible examples in each category; otherwise revise/version the design before inference.
- Stable selection: sort each category's eligible IDs by SHA-256 of the UTF-8 string `42:<category>:<example_id>` (hex digest ascending, example ID as tie-break), then take the first 50. Persist IDs, canonical parent IDs, source/evaluator commits, exclusions and hashes.
- Check exact/known derivative duplicates before sampling; keep one deterministically chosen representative per duplicate group. Freeze the selected manifest for all models. Publish exclusion counts and the effect of a short-context slice on coverage.
- Freeze the upstream data/evaluator commit before execution, and check that the chosen category names/semantics exist there. `main` and a benchmark name alone are insufficient pins.
- This is a **project pilot subset**, not an official BFCL leaderboard score. Category-balanced sampling changes the benchmark's natural category proportions.

## 6. Inference and fairness rules

| Setting | Initial policy |
|---|---|
| Training | Evaluate released checkpoints first; no project fine-tuning for baseline |
| Examples | Frozen shared manifest; no demonstration examples in prompts |
| Generation | Greedy (`do_sample=false`), one output per item, seed 42 recorded |
| Context | 8,192 tokens total; at most 7,680 rendered input tokens with 512 reserved output tokens |
| Output limit | 512 new tokens; truncation retained and marked as a model/budget failure |
| Reasoning mode | Use a documented non-thinking mode for the main cohort; do not strip hidden/tokenized reasoning heuristically. Models without a compatible mode are deferred or get a distinct protocol. |
| Precision | Common BF16, or one explicitly selected FP16 protocol; no silent quantization fallback |
| Resources | One GPU, concurrency 1, batch size 1 for pilot; proposed A100 40 GB, 4 CPU cores, 32 GB host RAM, 2-hour job limit per model |
| Item deadline | 120 seconds of inference per item; loading and Slurm queue time reported separately |
| Tool behavior | Permit no-call responses; no forced tool selection. No live tool execution for the AST pilot. |
| Retries | Up to two infrastructure retries, logged under the same logical case. No retry/repair for an incorrect model response. |
| Tuning | Freeze prompts, adapter, parser and limits using disjoint development/synthetic fixtures; no per-model prompt tuning on the scored items |

These resource/time limits must survive a small development smoke run; adjust and version them before the scored run if needed. Greedy generation reduces sampling variation but does not promise bitwise agreement across GPU/runtime versions.

Use two explicitly identified interfaces:

1. **Prompted track (primary):** the same tool schema, task and tool-use instructions, rendered through each model's documented chat template; use the pinned upstream prompting adapter where possible. Preserve the exact prompt/template/hash and parsing rules.
2. **Native track (extension):** each model's documented native tool interface/template. Keep the same tasks and schema meanings, but record a distinct protocol/adapter ID and report separately.

Choose which track a model supports before seeing scores. Native support is not required for the prompted track. Do not silently fall back between modes or rewrite malformed arguments to improve a score. Model-specific delimiters/parsers are permitted only as declared, versioned interface handling. Hugging Face documents that tool formats and chat templates vary by model. [Transformers tool-use guide](https://huggingface.co/docs/transformers/chat_extras)

Tokenization differs across models. Determine the common pool using the fully rendered inputs for all three tokenizers before sampling; do not drop long examples independently per model. Record per-model input/output token counts, since identical text does not imply identical token budgets.

## 7. Metrics and failure accounting

Primary results are **per-category pass rates**, with correct-call categories scored by the pinned upstream evaluator and abstention by its category-specific logic. Preserve the official matching rules; do not replace them with raw string equality or a similarity metric.

| Metric | Denominator / interpretation |
|---|---|
| Correct-call rate | Official category passes / all selected items in that call category |
| Correct abstention | Correct no-call decisions / all selected irrelevance items |
| False tool-call rate | Items emitting any tool call / all selected irrelevance items |
| Output parseability | Parseable calls or valid no-call responses / all selected items, using the declared parser |
| Schema validity (diagnostic) | Call-required items with a nonempty set of emitted calls that all conform to the supplied tool schemas / all call-required items; missing or malformed responses count as invalid; keep separate from evaluator correctness |
| Failure counts | Malformed output, wrong tool, wrong/missing argument, unwanted call, truncation and inference timeout; categories may overlap, so do not sum them as exclusive counts |
| Runtime | Median/p95 completed-item inference latency, output tokens/second, peak GPU memory, plus timeout counts. Fix hardware/runtime for speed comparisons. |
| Coverage | Scored / selected count, with separate infrastructure failures and incomplete jobs |

An empty response on a call-required item is wrong. A malformed/incorrect output, budget truncation or healthy-worker item timeout is a recorded model/budget failure and remains in the accuracy denominator. A model producing bad but fully captured outputs can still have a complete published run.

Node failure, missing files, OOM, adapter bugs and evaluator errors are operational failures, not evidence of incorrect function selection. Retry only infrastructure failures under the recorded limits. Persistent infrastructure failure makes the run `failed` or `partial`; retain its artifacts and coverage, but do not publish a comparable headline accuracy until every selected item has a valid scoring outcome. Do not average only successful cases and hide the rest.

Report numerator/denominator and a 95% Wilson interval for each category's binary accuracy. These are descriptive item-level intervals; related examples reduce independence, and they do not represent training-seed or generation variance. With 50 examples/category, uncertainty will be substantial. Do not claim small ranking differences are conclusive. A later full study can add paired, appropriately grouped comparisons using the shared examples.

No universal cross-dataset agent score in v0.1. Report dataset/task/protocol-specific results. Do not equate AST matching with successful real-world tool execution or claim a pilot subset reproduces an official leaderboard.

## 8. Dataset benchmarking measurements

Profile the catalog independently of the three-model pilot:

- Provenance, canonical/variant identity, licenses, access, task taxonomy, language/domain/modality and training/evaluation purpose.
- Exact rows/configs/splits when fully scanned; source-reported versus measured counts kept separate.
- Missing required fields, malformed rows, gold-label/evaluator availability, duplicate rates and train/test overlap under a documented normalizer.
- Tool-count, argument-type/schema-complexity, conversation-turn and task-step distributions where those fields exist.
- Prompt/output lengths (characters and tokens), using one pinned reference tokenizer for cross-dataset profiles and model tokenizers for run budgeting; report median, p90/p95 and maximum.
- Documentation completeness and reproducibility evidence; publish individual checks rather than an unexplained quality score.

Every statistic records dataset/config/split revision, profiler/normalizer/tokenizer version, full scan versus sample, denominator, seed and sample method. Unknown/inapplicable values stay distinct from zero. Metadata-only entries have no invented content statistics. Generate both per-dataset data sheets and a comparative report with coverage/exclusion tables.

## 9. Training and contamination

Training remains a separate follow-on experiment after the baseline works. If included, start with LoRA/SFT using a separately reviewed training dataset, disjoint development data and the unchanged frozen evaluation manifest. Pin training inputs, base checkpoint, adapter, hyperparameters and software/hardware. Check known exact/near overlap before training and document what that check cannot detect.

Compare base and adapted checkpoints under the same evaluation settings; label the adapted checkpoint as a new model version. Do not train, tune prompts, select checkpoints or select models using the pilot test scores and then describe the same set as untouched held-out evidence. After test-driven development, freeze a new held-out evaluation manifest for confirmatory comparison.

## 10. Immediate implementation checklist

- [x] Record the initial rules and pilot settings in versioned documentation/configuration.
- [ ] Add model metadata enrichment for parameters, licenses, instruction interface, runtime and context; review the 13 existing candidates. No model is approved by discovery metadata alone.
- [ ] Implement a policy checker returning decision + reason codes + missing evidence; remove download-count rejection and retain broad discovery results.
- [ ] Store review evidence and independent catalog/evaluation states without repurposing canonical `verification_status`.
- [ ] Seed and review the author-maintained BFCL source; bind data/evaluator SHAs and terms.
- [ ] Select three model revisions, a primary interface/precision/runtime, and test them with disjoint fixtures on one UVA GPU.
- [ ] Build and freeze the common 200-example manifest, exact prompts, adapter/parser versions and resource limits.
- [ ] Validate the evaluator with known correct, wrong, malformed and no-call fixtures; then launch the scored pilot.

Definition work is complete for v0.1; operational eligibility and evaluation remain pending until the review evidence, immutable bindings and smoke checks above are recorded. Changes to cohort, sample, prompt, evaluator, precision or budget require a new protocol identity. Keep the full resolved run manifest alongside predictions and results.
