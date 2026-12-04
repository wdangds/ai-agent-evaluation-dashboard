# Model candidate review and family map

Reviewed December 3, 2026 (America/New_York). Source timestamps are UTC. This is a metadata review of the **758 preliminary matches**, rather than all 1,806 discovered repositories or a completed GPU evaluation.

## Results

| Outcome | Candidates |
|---|---:|
| Priority for runtime/interface review | 97 |
| Needs further metadata/lineage/purpose review | 287 |
| Deferred under the initial cohort rules | 374 |
| Total reviewed | 758 |
| Evaluation-approved | 0 |

**500 candidates** have a metadata-supported single-family mapping. The remaining **258** comprise 255 unresolved, two partial-lineage cases, and one mixed-family case. There are **25 broad family groups** represented among mapped records; this is not a claim of 25 independent training lineages.

The **48-model review shortlist spans 16 families**: 17 models at 0.5–<2B, 18 at 2–<4B, and 13 at 4–8B reported parameters. It is a priority queue for completing checks, not a frozen final study cohort. Its maximum representation from any one family is 4 checkpoints.

## Work performed and evidence

- Retrieved the model card, full configuration and file inventory for every candidate at its discovered commit SHA. All 758 have those three documents cached; no weights were downloaded and no remote model code was executed.
- Followed structured card/tag parent references through the catalog; retrieved metadata for 164 additional parent repositories. Five parent references remain inaccessible/invalid in public API responses (401); their cause is not assumed.
- Separated declared parent checkpoint, broader source family, architecture class and artifact type. A shared `LlamaForCausalLM` implementation does not establish Llama ancestry.
- Classified model layouts using config and file evidence, and examined instruction/context/reasoning evidence. Heuristic signals are recorded, not treated as proof of task performance.
- Added 9 revision- and content-bound source-review exceptions in `config/model_lineage_overrides.json`. These document specific card evidence for missing lineage, shared-card purpose or metadata conflicts, rather than silently rewriting upstream claims.
- Cached recognized top-level license files where available for the initial review shortlist. A missing top-level file does not establish that no license exists: card links and upstream terms can live elsewhere. License clearance remains pending.

Family mapping follows declared ancestry plus an explicit publisher-anchor registry in `config/model_family_rules.json`. The registry uses known publisher repository prefixes, not general community-model name guessing. Inherited publisher claims are metadata evidence, not independent proof of how a model was trained. Parent SHA fields are **observed metadata revisions**, not verified historical training-parent revisions.

## Artifact findings

| Primary artifact classification | Candidates |
|---|---:|
| Full-weight candidates requiring remaining checks | 560 |
| Structured quantized artifacts | 112 |
| Multimodal/conditional-generation artifacts | 46 |
| Mixture-of-experts models | 21 |
| Adapter artifacts | 17 |
| Other non-causal task | 1 |
| Unconfirmed weight layout | 1 |

These mutually exclusive primary artifact labels total 758. They do not mean every full-weight candidate fits the instruction/context rules. Other reason codes overlap: 133 configurations have a context below 8,192 tokens; 71 lack a recognized context field; 144 declare custom-code mappings; and 25 have quantization-tag conflicts needing review. `auto_map` is a review requirement, not proof that remote code must be executed or that the model is unsupported in a modern runtime.

## Important source-review cases

- **SmolLM2-1.7B-Instruct:** grouped under SmolLM despite a Llama-compatible architecture. Its quantization tag conflicts with a main config declaring bfloat16 and normal full-weight files alongside optional export formats. The conflict is retained, with a source-review exception allowing priority review; tensor/header and runtime checks remain pending.
- **DeepSeek-R1-Distill-Qwen:** the card's source-model table identifies Qwen student checkpoints. Map those to Qwen ancestry, with DeepSeek distillation provenance kept separate; do not count the teacher as an independent student base family. The initial non-thinking protocol still requires a compatible mode.
- **xLAM-1b-fc-r:** its card identifies DeepSeek-Coder lineage and a function-calling purpose. The broad family is supported, but the exact historical parent checkpoint/revision is not invented. Its noncommercial license declaration requires a separate terms/use review.
- **Hermes 3 / DeepHermes 3B:** cards support broad Llama lineage, while a declared parent identifier is inaccessible. Preserve both the source-supported family and the unresolved exact parent reference.
- **Qwen3-4B-Thinking-2507:** the card explicitly states thinking-only behavior. Mentioning an `enable_thinking` flag is not evidence that thinking can be disabled; this candidate is deferred from the agreed non-thinking cohort.
- **Base models with chat templates:** shared cards/templates can contain instruction examples. Explicit base-checkpoint evidence takes precedence; a template alone never approves instruction eligibility.

These examples illustrate the review method, not endorsements or measured rankings. Source URLs, content hashes, effective/reported parent lists, reason codes, and exception records are available in the detailed artifacts.

## Family summary

The supported column counts candidates with a single supported family assignment. Partial/mixed records can appear in family memberships but are not counted as supported single-family models. The shortlist column is a review queue count.

| Broad family group | Supported single-family candidates | Priority review | In 48-model review queue |
|---|---:|---:|---:|
| Qwen | 236 | 35 | 4 |
| LFM | 33 | 12 | 4 |
| Llama | 24 | 5 | 4 |
| Mistral | 23 | 8 | 4 |
| Phi | 23 | 2 | 2 |
| Gemma | 22 | 2 | 2 |
| Granite | 21 | 6 | 4 |
| OLMo | 16 | 3 | 3 |
| MiniCPM | 15 | 7 | 4 |
| SmolLM | 10 | 4 | 4 |
| BLOOM | 9 | 0 | 0 |
| Pythia | 9 | 0 | 0 |
| Falcon | 8 | 2 | 2 |
| StableLM | 8 | 1 | 1 |
| TinyLlama | 7 | 0 | 0 |
| DeepSeek-Coder | 6 | 3 | 3 |
| EXAONE | 6 | 1 | 1 |
| Danube | 5 | 4 | 4 |
| Nanbeige | 5 | 2 | 2 |
| Yi | 4 | 0 | 0 |
| OpenELM | 3 | 0 | 0 |
| GPT-2 | 2 | 0 | 0 |
| GPT-Neo | 2 | 0 | 0 |
| InternLM | 2 | 0 | 0 |
| Aion | 1 | 0 | 0 |

## Deliverables

Generated local files are gitignored and should be backed up with raw evidence before cleanup:

| File | Purpose |
|---|---|
| [Full review CSV](../data/processed/model_reviews/model_candidate_reviews.csv) | All 758 candidates with metadata decisions, families, parents, reasons and source references |
| [Full review JSON](../data/processed/model_reviews/model_candidate_reviews.json) | Structured evidence and ancestry paths for programmatic use |
| [Family summary](../data/processed/model_reviews/model_family_summary.csv) | Family-level counts and review priorities |
| [48-model review queue](../data/processed/model_reviews/model_review_shortlist.csv) | Diverse next-stage queue with model revisions |
| [Lineage edges](../data/processed/model_reviews/model_lineage_edges.csv) | 1387 graph edges, including parent records and explicit historical-revision uncertainty |
| [Run summary](../data/processed/model_reviews/review_summary.json) | Counts and SHA-256 hashes of catalog, policy, rules, overrides, parent metadata and implementation |

The tracked [candidate manifest](../data/manifests/model_review_candidates_2026-12-03.json) freezes all 758 candidate IDs/SHAs and reported counts. A complete catalog snapshot is retained locally at `data/processed/model_reviews/snapshots/5df4dc168fbf5364f65bc38237589e29a27ed034dd5a81195d46c9cd2f21275e.json`. The manifest is an audit trail, not an evaluation manifest; it does not pin task examples or approve models.

Generated CSVs are exports. Preserve future manual decisions in a versioned review/override store, rather than editing exports that regeneration will replace.

## Reproduce within this workspace

```bash
# Original frozen catalog/evidence are already available locally.
python -m src.models.evidence --workers 4
python -m src.models.lineage
python -m src.models.review
python -m src.models.evidence --licenses-only --workers 4
python -m src.models.review
python -m pytest -q
```

These commands use the latest catalog. When weekly discovery changes it, compare catalog hashes and restore/use the retained snapshot for this exact review; do not describe a rerun on different inputs as the same snapshot. No database migration or load is performed by this review.

## What remains before model evaluation

1. Complete model and upstream license/terms checks. The current queue includes 27 standard-license declarations and 21 custom/restricted declarations; neither is automatic clearance.
2. Validate adapters/templates and native-versus-prompted mode using disjoint development fixtures. Confirm the non-thinking setting where applicable.
3. Check actual parameter accounting, precision, architecture/runtime support and the 8,192-token budget. Treat reported tensor totals and configured context as provisional evidence.
4. Run a small one-GPU smoke test, recording load/generation success and peak memory. Custom-code declarations must be reviewed without casually enabling remote execution.
5. Check likely repacks/mirrors and related fine-tunes. File inventories do not prove distinct weights; do not count copies as independent models.
6. Choose three pilot revisions and freeze the dataset/evaluator/sample manifest; subsequently select the final 30–60 model study from a review-complete pool.

## Current 48-model review queue

This list is a queue for further review. It is **not** a set of evaluation-approved or independently trained models. Families, sizes and choices remain based on the metadata snapshot.

| Model at reviewed revision | Family group | Reported size band |
|---|---|---|
| [h2oai/h2o-danube-1.8b-chat](https://huggingface.co/h2oai/h2o-danube-1.8b-chat/tree/ff4789b36ed0875184b8c67697e434dbd63bb04f) | Danube | 0.5–<2B |
| [deepseek-ai/deepseek-coder-6.7b-instruct](https://huggingface.co/deepseek-ai/deepseek-coder-6.7b-instruct/tree/e5d64addd26a6a1db0f9b863abf6ee3141936807) | DeepSeek-Coder | 4–8B |
| [LGAI-EXAONE/EXAONE-4.0-1.2B](https://huggingface.co/LGAI-EXAONE/EXAONE-4.0-1.2B/tree/3abf2810673c7c0778df64a73c2d52eab32d91c4) | EXAONE | 0.5–<2B |
| [tiiuae/Falcon3-3B-Instruct](https://huggingface.co/tiiuae/Falcon3-3B-Instruct/tree/411bb94318f94f7a5735b77109f456b1e74b42a1) | Falcon | 2–<4B |
| [Efficient-Large-Model/gemma-2-2b-it](https://huggingface.co/Efficient-Large-Model/gemma-2-2b-it/tree/569d9809d0c8b6722d4d31b5a77a2ec7a400650a) | Gemma | 2–<4B |
| [ibm-granite/granite-4.1-3b](https://huggingface.co/ibm-granite/granite-4.1-3b/tree/c0650403e44e78ec0262dab1c90914c65b196c4e) | Granite | 2–<4B |
| [LiquidAI/LFM2-700M](https://huggingface.co/LiquidAI/LFM2-700M/tree/86f49fc9a3800c3a325b7320bde179c318062583) | LFM | 0.5–<2B |
| [nvidia/Llama-3.1-Nemotron-Nano-4B-v1.1](https://huggingface.co/nvidia/Llama-3.1-Nemotron-Nano-4B-v1.1/tree/d552708a9d575fa8d4a690b988fd870d65279f98) | Llama | 4–8B |
| [openbmb/MiniCPM5-1B](https://huggingface.co/openbmb/MiniCPM5-1B/tree/ac83f813ba7da263c51a9f3ec37c2072597e54af) | MiniCPM | 0.5–<2B |
| [mistralai/Mistral-7B-Instruct-v0.2](https://huggingface.co/mistralai/Mistral-7B-Instruct-v0.2/tree/f34bdf28eac2f42ef39caa783a0790ca99ba9bc8) | Mistral | 4–8B |
| [heretic-org/Nanbeige4.1-3B-heretic](https://huggingface.co/heretic-org/Nanbeige4.1-3B-heretic/tree/9a164e45e9587fdb99e550ae058f7febc3d454b9) | Nanbeige | 2–<4B |
| [allenai/Olmo-3-7B-Instruct](https://huggingface.co/allenai/Olmo-3-7B-Instruct/tree/6e5971d9eba42665f5bd5a0fcf047f299ce1dccc) | OLMo | 4–8B |
| [microsoft/MediPhi-Instruct](https://huggingface.co/microsoft/MediPhi-Instruct/tree/8a52461577949784b8c447d557fa6b98a7d272df) | Phi | 2–<4B |
| [Qwen/Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507/tree/cdbee75f17c01a7cc42f958dc650907174af0554) | Qwen | 4–8B |
| [HuggingFaceTB/SmolLM2-1.7B-Instruct](https://huggingface.co/HuggingFaceTB/SmolLM2-1.7B-Instruct/tree/31b70e2e869a7173562077fd711b654946d38674) | SmolLM | 0.5–<2B |
| [stabilityai/stable-code-instruct-3b](https://huggingface.co/stabilityai/stable-code-instruct-3b/tree/20e21f0e817b72499c8585d86a139c0fd011adba) | StableLM | 2–<4B |
| [h2oai/h2o-danube2-1.8b-chat](https://huggingface.co/h2oai/h2o-danube2-1.8b-chat/tree/6d8114cb4160755a092babed10a7d383cc10b1db) | Danube | 0.5–<2B |
| [deepseek-ai/deepseek-coder-1.3b-instruct](https://huggingface.co/deepseek-ai/deepseek-coder-1.3b-instruct/tree/e063262dac8366fc1f28a4da0ff3c50ea66259ca) | DeepSeek-Coder | 0.5–<2B |
| [tiiuae/Falcon3-1B-Instruct](https://huggingface.co/tiiuae/Falcon3-1B-Instruct/tree/28ba2251970a01dd1edc7ba7dad2eb71216ccfdf) | Falcon | 0.5–<2B |
| [unsloth/gemma-3-1b-it](https://huggingface.co/unsloth/gemma-3-1b-it/tree/5b11413a10db4e486ef16a20101fd028f8f2499c) | Gemma | 0.5–<2B |
| [ibm-granite/granite-3.2-2b-instruct](https://huggingface.co/ibm-granite/granite-3.2-2b-instruct/tree/641593c3b25bec0b1efe9f0f7d7a67f7243f86a3) | Granite | 2–<4B |
| [LiquidAI/LFM2-2.6B](https://huggingface.co/LiquidAI/LFM2-2.6B/tree/36ed799f7024ef169ba92ffe184821835e15cc66) | LFM | 2–<4B |
| [unsloth/Llama-3.2-3B-Instruct](https://huggingface.co/unsloth/Llama-3.2-3B-Instruct/tree/006f5dcd1393c3add266de40994ba96225e9689d) | Llama | 2–<4B |
| [openbmb/MiniCPM5-2B-SFT](https://huggingface.co/openbmb/MiniCPM5-2B-SFT/tree/9db063584f59cda95a5bef6bb7a4b4eda1ebd33e) | MiniCPM | 2–<4B |
| [Intel/neural-chat-7b-v3-3](https://huggingface.co/Intel/neural-chat-7b-v3-3/tree/7506dfc5fb325a8a8e0c4f9a6a001671833e5b8e) | Mistral | 4–8B |
| [Nanbeige/Nanbeige4.1-3B](https://huggingface.co/Nanbeige/Nanbeige4.1-3B/tree/9c4555c37921c0982af8fffeee1e0a6e6b953c4f) | Nanbeige | 2–<4B |
| [allenai/Olmo-3-7B-Instruct-DPO](https://huggingface.co/allenai/Olmo-3-7B-Instruct-DPO/tree/b33130b7de49f0c2553b5c2b3bc8409ff3e627d1) | OLMo | 4–8B |
| [unsloth/Phi-3.5-mini-instruct](https://huggingface.co/unsloth/Phi-3.5-mini-instruct/tree/e2a5ff0249e5054a2a67ab3b6a4f30abb737c7c4) | Phi | 2–<4B |
| [Qwen/CodeQwen1.5-7B-Chat](https://huggingface.co/Qwen/CodeQwen1.5-7B-Chat/tree/7b0cc3380fe815e6f08fe2f80c03e05a8b1883d8) | Qwen | 4–8B |
| [webAI-Official/TwIL-LM](https://huggingface.co/webAI-Official/TwIL-LM/tree/39dc16b470906718d61f9036e4c10b4e65fbbe0d) | SmolLM | 0.5–<2B |
| [h2oai/h2o-danube3-500m-chat](https://huggingface.co/h2oai/h2o-danube3-500m-chat/tree/c202f976c26875541e738ea978c8158fa536da9a) | Danube | 0.5–<2B |
| [Salesforce/xLAM-1b-fc-r](https://huggingface.co/Salesforce/xLAM-1b-fc-r/tree/20e8e2d0d15a9a26b179ec5bba0c51521a4664a4) | DeepSeek-Coder | 0.5–<2B |
| [ibm-granite/granite-3.3-2b-instruct](https://huggingface.co/ibm-granite/granite-3.3-2b-instruct/tree/707f574c62054322f6b5b04b6d075f0a8f05e0f0) | Granite | 2–<4B |
| [LiquidAI/LFM2-1.2B](https://huggingface.co/LiquidAI/LFM2-1.2B/tree/40f3da0d0164913923aee9462c23077868b816a3) | LFM | 0.5–<2B |
| [huihui-ai/Llama-3.2-3B-Instruct-abliterated](https://huggingface.co/huihui-ai/Llama-3.2-3B-Instruct-abliterated/tree/ba0be3c4683117ffe70be5cc767723e0210e437e) | Llama | 2–<4B |
| [GnLOLot/MiniCPM5-1B-Claude-Opus-Fable5-V2-Thinking](https://huggingface.co/GnLOLot/MiniCPM5-1B-Claude-Opus-Fable5-V2-Thinking/tree/ae621032de21e5229215e5b882dd5534049b4eda) | MiniCPM | 0.5–<2B |
| [openchat/openchat-3.5-1210](https://huggingface.co/openchat/openchat-3.5-1210/tree/801f5459b7577241500785f11c2b026912badd6e) | Mistral | 4–8B |
| [allenai/Olmo-3-7B-Instruct-SFT](https://huggingface.co/allenai/Olmo-3-7B-Instruct-SFT/tree/e1452fc572d51966ff4aaeb25118b891eb93e549) | OLMo | 4–8B |
| [Qwen/Qwen1.5-7B-Chat](https://huggingface.co/Qwen/Qwen1.5-7B-Chat/tree/5f4f5e69ac7f1d508f8369e977de208b4803444b) | Qwen | 4–8B |
| [HuggingFaceTB/SmolLM3-3B](https://huggingface.co/HuggingFaceTB/SmolLM3-3B/tree/a07cc9a04f16550a088caea529712d1d335b0ac1) | SmolLM | 2–<4B |
| [h2oai/h2o-danube3-4b-chat](https://huggingface.co/h2oai/h2o-danube3-4b-chat/tree/1e5c6fa6620f8bf078958069ab4581cd88e0202c) | Danube | 2–<4B |
| [ibm-granite/granite-4.2-3b](https://huggingface.co/ibm-granite/granite-4.2-3b/tree/4e9c275e232f10211ec88644d106a1f6a1b60e06) | Granite | 2–<4B |
| [LiquidAI/LFM2-1.2B-Tool](https://huggingface.co/LiquidAI/LFM2-1.2B-Tool/tree/6d24c6b7471fcbcec084935e377a5302f4b84389) | LFM | 0.5–<2B |
| [unsloth/Llama-3.2-1B-Instruct](https://huggingface.co/unsloth/Llama-3.2-1B-Instruct/tree/5a8abab4a5d6f164389b1079fb721cfab8d7126c) | Llama | 0.5–<2B |
| [GnLOLot/MiniCPM5-1B-Claude-Opus-Fable5-Thinking](https://huggingface.co/GnLOLot/MiniCPM5-1B-Claude-Opus-Fable5-Thinking/tree/c876d62d63cd8b585d14b096c701fc4151a6ca95) | MiniCPM | 0.5–<2B |
| [mistralai/Mistral-7B-Instruct-v0.1](https://huggingface.co/mistralai/Mistral-7B-Instruct-v0.1/tree/b1e7b9fc50d01ccbe4a30510386aba6f6adb1806) | Mistral | 4–8B |
| [arman-52/qwen3-4b-toolcall-dpo-merged](https://huggingface.co/arman-52/qwen3-4b-toolcall-dpo-merged/tree/1d57b1c367a6d015623eb01bc3c02249303def46) | Qwen | 4–8B |
| [webAI-Official/TwIL-LM3](https://huggingface.co/webAI-Official/TwIL-LM3/tree/8ae76904e5d23c09b5eb23bf13370fa950355eb5) | SmolLM | 2–<4B |

Validation: 32 offline tests pass, including regressions for architecture versus ancestry, absent/cyclic/mixed parent graphs, adapters, quantization conflicts, inherited templates, short context and thinking-only behavior. Ruff lint/format checks pass. No HPC job or model inference has been run.
