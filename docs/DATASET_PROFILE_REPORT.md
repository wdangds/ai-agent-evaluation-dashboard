Generated from run `20261204T024921323007Z` on 2026-12-03 (America/New_York). Rebuild with `python scripts/export_dataset_profile_report.py` after a pipeline run.

Total source rows scanned: **125,300**. Canonical datasets profiled: **3**; selected files: **6**. Counts concern these pinned released files, not all datasets or all BFCL categories. The full selected-file scans do not require sampling confidence intervals; selection/generalizability limitations remain.

# Dataset bundle agent-dataset-profile-v0.1

Run: `20261204T024921323007Z`; status: **completed_with_findings**.

Complete scans of selected files; these counts are not whole-benchmark totals. Training sources remain training data. No benchmark model scores are computed.

| Benchmark | Unit | Purpose | Rows | Invalid | Duplicate inputs | Reference coverage | Status |
|---|---|---|---:|---:|---:|---:|---|
| bfcl | bfcl_v4_irrelevance | evaluation | 240 | 0 | 0 | 1.0 | validated |
| bfcl | bfcl_v4_multiple | evaluation | 200 | 0 | 0 | 1.0 | validated |
| bfcl | bfcl_v4_parallel | evaluation | 200 | 0 | 0 | 1.0 | validated |
| bfcl | bfcl_v4_simple_python | evaluation | 400 | 0 | 0 | 1.0 | validated |
| glaive | glaive_train | training | 112960 | 7 | 27642 | 1.0 | needs_review |
| toolace | toolace_train | training | 11300 | 0 | 39 | 1.0 | needs_review |

## Measurement definitions

- Initial input = canonical JSON of messages before the first assistant response plus parsed tool definitions, excluding system prose. Token lengths use the pinned tokenizer without special/chat-template tokens; they do not establish model context fit.
- Conversation characters = system text plus every parsed message's content, including reference responses. Glaive roles are recovered heuristically from transcript markers.
- Input duplicates/overlap hash NFC text with collapsed whitespace, sorted object keys and preserved list order; exact initial-input equality is not proof of training contamination. Record duplicates use the full source row except its id.
- Reference coverage denominator = structurally valid rows. BFCL uses joined gold IDs or the explicit no-call category rule; training datasets use assistant-response presence, not verified gold semantics.
- Schema validation checks container/message/tool structure and required-argument definitions. It does not execute functions, check tool availability or establish official benchmark pass rates.
- Native IDs are retained for BFCL; training files use revision-bound source-row positions. Unknown statistics are null, never inferred zero.

## Sources

- bfcl_github_v4: ready; https://api.github.com/repos/ShishirPatil/gorilla/git/commits/f7cf7359b7ac615a0b294831c5ba2bc95ee4a000
- toolace: ready; https://huggingface.co/api/datasets/Team-ACE/ToolACE/revision/6bda777c88d21e5a204703c1ee45597a8fa4f734
- glaive: ready; https://huggingface.co/api/datasets/glaiveai/glaive-function-calling-v2/revision/e7f4b6456019f5d8bcb991ef0dd67d8ff23221ac
- bfcl_hf: metadata_only; https://huggingface.co/api/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard/revision/61fc0608cfd831fcfbbaa676ebdfef0ed963eeda
- xlam: metadata_only; https://huggingface.co/api/datasets/Salesforce/xlam-function-calling-60k/revision/26d14ebfe18b1f7b524bd39b404b50af5dc97866

## Lengths and task structure

Token lengths are diagnostic initial-input lengths, not rendered model contexts.

| Unit | Input tokens p50 | Input tokens p95 | Input tokens max | Tools p50 | Record duplicates |
|---|---:|---:|---:|---:|---:|
| bfcl_v4_irrelevance | 166.0 | 212.04999999999998 | 298 | 1.0 | 0 |
| bfcl_v4_multiple | 389.0 | 617.05 | 803 | 3.0 | 0 |
| bfcl_v4_parallel | 210.0 | 316.2999999999999 | 361 | 1.0 | 0 |
| bfcl_v4_simple_python | 173.0 | 240.0 | 332 | 1.0 | 0 |
| glaive_train | 127.0 | 262.0 | 6081 | 1.0 | 8917 |
| toolace_train | 441.0 | 992.0 | 2494 | 3.0 | 3 |

## Quality findings

- glaive_train: `{"invalid_required_argument_schema": 6, "invalid_tool_structure": 7, "required_argument_not_in_properties": 4}`. Row positions are retained in its issues.jsonl file.
- toolace_train: `{"required_argument_not_in_properties": 1}`. Row positions are retained in its issues.jsonl file.

## Exact initial-input overlap

- bfcl_v4_irrelevance vs bfcl_v4_multiple: 0 shared unique normalized initial inputs. This test does not measure near-duplicate or semantic overlap.
- bfcl_v4_irrelevance vs bfcl_v4_parallel: 0 shared unique normalized initial inputs. This test does not measure near-duplicate or semantic overlap.
- bfcl_v4_irrelevance vs bfcl_v4_simple_python: 0 shared unique normalized initial inputs. This test does not measure near-duplicate or semantic overlap.
- bfcl_v4_irrelevance vs glaive_train: 0 shared unique normalized initial inputs. This test does not measure near-duplicate or semantic overlap.
- bfcl_v4_irrelevance vs toolace_train: 0 shared unique normalized initial inputs. This test does not measure near-duplicate or semantic overlap.
- bfcl_v4_multiple vs bfcl_v4_parallel: 0 shared unique normalized initial inputs. This test does not measure near-duplicate or semantic overlap.
- bfcl_v4_multiple vs bfcl_v4_simple_python: 0 shared unique normalized initial inputs. This test does not measure near-duplicate or semantic overlap.
- bfcl_v4_multiple vs glaive_train: 0 shared unique normalized initial inputs. This test does not measure near-duplicate or semantic overlap.
- bfcl_v4_multiple vs toolace_train: 0 shared unique normalized initial inputs. This test does not measure near-duplicate or semantic overlap.
- bfcl_v4_parallel vs bfcl_v4_simple_python: 0 shared unique normalized initial inputs. This test does not measure near-duplicate or semantic overlap.
- bfcl_v4_parallel vs glaive_train: 0 shared unique normalized initial inputs. This test does not measure near-duplicate or semantic overlap.
- bfcl_v4_parallel vs toolace_train: 0 shared unique normalized initial inputs. This test does not measure near-duplicate or semantic overlap.
- bfcl_v4_simple_python vs glaive_train: 0 shared unique normalized initial inputs. This test does not measure near-duplicate or semantic overlap.
- bfcl_v4_simple_python vs toolace_train: 0 shared unique normalized initial inputs. This test does not measure near-duplicate or semantic overlap.
- glaive_train vs toolace_train: 0 shared unique normalized initial inputs. This test does not measure near-duplicate or semantic overlap.

## Scope and limitations

- Only manifest-selected files are profiled; the broader discovery catalog remains unreviewed.
- Languages and dataset purposes are publisher labels; no language detector or near-duplicate search is applied.
- Dataset code and generated tools are never executed. Official BFCL scoring, model-training exposure and semantic gold validation remain separate work.
- Metadata-only and gated sources are counted separately from successfully profiled canonical datasets.
