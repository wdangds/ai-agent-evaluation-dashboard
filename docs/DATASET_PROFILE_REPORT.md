# Database-wide dataset report

Generated: 2026-12-06T05:30:29.985230+00:00. This report describes published dataset metadata and profiling evidence; it contains no new model evaluation results.

**286 datasets · 312 recorded versions · 289 preferred-version profiles.**

All datasets, including the original reviewed sources, use the same reporting path. Full per-dataset sheets are in [DATASET_PROFILES.md](DATASET_PROFILES.md). JSON and CSV exports accompany each generated report bundle.

## Completeness

A missing measurement can mean unavailable access, an incomplete scan, an unsupported input shape, no eligible inputs, or a check that was not run. Metadata-only and outside-scope sources are retained rather than assigned invented measurements.

| Population | Field | Available | Missing | Total | Available (%) |
|---|---|---|---|---|---|
| Preferred datasets | Description | 286 | 0 | 286 | 100 |
| Preferred datasets | Purpose | 227 | 59 | 286 | 79.37 |
| Preferred datasets | License declaration | 190 | 96 | 286 | 66.43 |
| Preferred datasets | Languages declared | 150 | 136 | 286 | 52.45 |
| Preferred datasets | Split declarations | 34 | 252 | 286 | 11.89 |
| Preferred datasets | Declared columns | 36 | 250 | 286 | 12.59 |
| Preferred datasets | Observed columns | 246 | 40 | 286 | 86.01 |
| Preferred datasets | Source modification date | 252 | 34 | 286 | 88.11 |
| Preferred datasets | Documentation decision recorded | 286 | 0 | 286 | 100 |
| Preferred datasets | Capability classification | 275 | 11 | 286 | 96.15 |
| Profiles | Rows scanned | 249 | 40 | 289 | 86.16 |
| Profiles | Invalid-row checks | 6 | 283 | 289 | 2.08 |
| Profiles | Repeated-input rate | 128 | 161 | 289 | 44.29 |
| Profiles | Reference presence checks | 6 | 283 | 289 | 2.08 |
| Profiles | Input tokens · p95 | 127 | 162 | 289 | 43.94 |

### Why measurements are unavailable

Each missing value has one evidence-based primary reason. Counts reconcile to the completeness table; reasons are not inferred from dataset names. A recognition gap does not establish that a source has no usable tasks.

| Measurement | Category | Recorded reason | Missing profiles | Interpretation | Next action |
|---|---|---|---|---|---|
| Repeated-input rate | access_restriction | restricted_source | 16 | The source requires access not available to this anonymous worker. | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
| Repeated-input rate | not_applicable | no_recognized_initial_inputs | 70 | No initial inputs were recognized in the recorded rows. The documentation review classifies this source as artifacts or outside the task scope. | Keep task-input metrics unavailable for this reviewed purpose. |
| Repeated-input rate | pending_review | not_attempted | 1 | No sufficiently specific scan diagnosis is recorded. | Inspect the recorded file outcomes or schedule the normal profiling pipeline; do not infer a measurement. |
| Repeated-input rate | resource_limit | dataset_read_budget | 2 | The recorded scan exceeded a download, inventory, time, record-size or memory bound. | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| Repeated-input rate | resource_limit | dataset_size_limit | 1 | The recorded scan exceeded a download, inventory, time, record-size or memory bound. | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| Repeated-input rate | resource_limit | parquet_row_group_memory_limit | 1 | The recorded scan exceeded a download, inventory, time, record-size or memory bound. | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| Repeated-input rate | resource_limit | repository_tree_limit | 3 | The recorded scan exceeded a download, inventory, time, record-size or memory bound. | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| Repeated-input rate | resource_limit | run_time_limit | 1 | The recorded scan exceeded a download, inventory, time, record-size or memory bound. | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| Repeated-input rate | source_unavailable | RepositoryNotFoundError | 5 | The pinned repository was unavailable to the worker. This error does not distinguish deletion, renaming and private access. | Check the pinned source identity and permitted access; retain the old evidence until verified. |
| Repeated-input rate | unsupported_input | no_recognized_initial_inputs | 51 | No initial inputs were recognized in the recorded rows. This is a recognition gap, not proof that the source contains no usable tasks. | Review observed columns and a pinned example; define the initial input and tool context before adding an adapter and rescanning. |
| Repeated-input rate | unsupported_source | unsupported_files | 10 | No supported row files were selected, or the JSON container is unsupported. Excluded metadata and executable loaders are not scanned as task rows. | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| Rows scanned | access_restriction | restricted_source | 16 | The source requires access not available to this anonymous worker. | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
| Rows scanned | pending_review | not_attempted | 1 | No sufficiently specific scan diagnosis is recorded. | Inspect the recorded file outcomes or schedule the normal profiling pipeline; do not infer a measurement. |
| Rows scanned | resource_limit | dataset_read_budget | 2 | The recorded scan exceeded a download, inventory, time, record-size or memory bound. | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| Rows scanned | resource_limit | dataset_size_limit | 1 | The recorded scan exceeded a download, inventory, time, record-size or memory bound. | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| Rows scanned | resource_limit | parquet_row_group_memory_limit | 1 | The recorded scan exceeded a download, inventory, time, record-size or memory bound. | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| Rows scanned | resource_limit | repository_tree_limit | 3 | The recorded scan exceeded a download, inventory, time, record-size or memory bound. | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| Rows scanned | resource_limit | run_time_limit | 1 | The recorded scan exceeded a download, inventory, time, record-size or memory bound. | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| Rows scanned | source_unavailable | RepositoryNotFoundError | 5 | The pinned repository was unavailable to the worker. This error does not distinguish deletion, renaming and private access. | Check the pinned source identity and permitted access; retain the old evidence until verified. |
| Rows scanned | unsupported_source | unsupported_files | 10 | No supported row files were selected, or the JSON container is unsupported. Excluded metadata and executable loaders are not scanned as task rows. | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| Input tokens · p95 | access_restriction | restricted_source | 16 | The source requires access not available to this anonymous worker. | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
| Input tokens · p95 | not_applicable | no_recognized_initial_inputs | 70 | No initial inputs were recognized in the recorded rows. The documentation review classifies this source as artifacts or outside the task scope. | Keep task-input metrics unavailable for this reviewed purpose. |
| Input tokens · p95 | pending_review | not_attempted | 1 | No sufficiently specific scan diagnosis is recorded. | Inspect the recorded file outcomes or schedule the normal profiling pipeline; do not infer a measurement. |
| Input tokens · p95 | resource_limit | dataset_read_budget | 2 | The recorded scan exceeded a download, inventory, time, record-size or memory bound. | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| Input tokens · p95 | resource_limit | dataset_size_limit | 1 | The recorded scan exceeded a download, inventory, time, record-size or memory bound. | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| Input tokens · p95 | resource_limit | input_character_limit | 1 | The sole recognized input exceeds the 100,000-character tokenization cap. | Retain the repetition measurement. Review tokenization separately; do not truncate inputs silently or invent token lengths. |
| Input tokens · p95 | resource_limit | parquet_row_group_memory_limit | 1 | The recorded scan exceeded a download, inventory, time, record-size or memory bound. | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| Input tokens · p95 | resource_limit | repository_tree_limit | 3 | The recorded scan exceeded a download, inventory, time, record-size or memory bound. | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| Input tokens · p95 | resource_limit | run_time_limit | 1 | The recorded scan exceeded a download, inventory, time, record-size or memory bound. | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| Input tokens · p95 | source_unavailable | RepositoryNotFoundError | 5 | The pinned repository was unavailable to the worker. This error does not distinguish deletion, renaming and private access. | Check the pinned source identity and permitted access; retain the old evidence until verified. |
| Input tokens · p95 | unsupported_input | no_recognized_initial_inputs | 51 | No initial inputs were recognized in the recorded rows. This is a recognition gap, not proof that the source contains no usable tasks. | Review observed columns and a pinned example; define the initial input and tool context before adding an adapter and rescanning. |
| Input tokens · p95 | unsupported_source | unsupported_files | 10 | No supported row files were selected, or the JSON container is unsupported. Excluded metadata and executable loaders are not scanned as task rows. | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |

### Scan investigation

The following inventory uses the last recorded attempt for each immutable version, including alternate versions. It is distinct from the preferred-profile population above and may include retained older successful measurements. Exception names do not establish root cause by themselves. Full details are in scan_attempts.csv and summary.json.

| Dataset | Preferred version | Attempt status | Category | Recorded reason | Retained evidence | Next action |
|---|---|---|---|---|---|---|
| github:ShishirPatil/gorilla/bfcl-v4 | 1 | deferred | unsupported_source | GitHub source retains reviewed selected-file profiling; repository-wide passive manifest is unavailable. | existing_full_profile | Use the existing selected-file pipeline; do not replace its measurements with generic manifest coverage. |
| dougalldeepmind/2026-12-04-am-qwen36-0-da-tools-15-a | 1 | deferred | unsupported_source | No supported non-metadata data files in the complete pinned tree. | sample_profiled | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| Episte/agent-memory | 1 | deferred | unsupported_source | No supported non-metadata data files in the complete pinned tree. | sample_profiled | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| Salesforce/APIGen-MT-5k | 1 | deferred | resource_limit | run_time_limit | sample_profiled | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| lemonhat/APIGen_5k_cleaned_tau2tool_nothink_replacedv3 | 1 | deferred | resource_limit | run_time_limit | sample_profiled | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| lemonhat/APIGen_5k_processed_replacedv3 | 1 | deferred | resource_limit | run_time_limit | sample_profiled | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| cccxi/apigen_zhtw_done | 1 | deferred | resource_limit | run_time_limit | sample_profiled | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| Agentic-Robotics-Group-28/Assignment-2 | 1 | deferred | resource_limit | run_time_limit | sample_profiled | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| Miwa-Keita/azooKey-agentic-corpus | 0 | deferred | resource_limit | dataset_time_limit | sample_profiled | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| ezosa/bfcl | 1 | deferred | resource_limit | run_time_limit | sample_profiled | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| annon124816/bfcl | 1 | deferred | resource_limit | dataset_time_limit | sample_profiled | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| clementepasti/bfcl-activations-think | 1 | deferred | resource_limit | parquet_row_group_memory_limit | sample_profiled | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| postylem/bfcl-index | 1 | deferred | resource_limit | dataset_time_limit | sample_profiled | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| khursani8/bfcl-ms | 1 | deferred | resource_limit | run_time_limit | sample_profiled | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| open-athena/BFCL-RL-Campaign-Artifacts-2026.10.11 | 1 | deferred | resource_limit | record_size_limit | sample_profiled | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| clementepasti/bfcl-rollouts | 1 | deferred | resource_limit | parquet_row_group_memory_limit | sample_profiled | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| saleh1312/bfcl_func_tool_multi_turn_proc_2 | 1 | deferred | resource_limit | run_time_limit | sample_profiled | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| SoniciumQuantumLab/function-calling-email-drafting | 1 | deferred | resource_limit | run_time_limit | sample_profiled | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| SoniciumQuantumLab/function-calling-loan-application | 1 | deferred | resource_limit | run_time_limit | sample_profiled | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| agent-embassy/kormedmcqa-checked-answers-slice-1 | 1 | deferred | resource_limit | run_time_limit | sample_profiled | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| searchsim/agent-society-completeness | 1 | deferred | resource_limit | dataset_time_limit | sample_profiled | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| agent-embassy/medmcqa-checked-answers-slice-1 | 1 | deferred | resource_limit | dataset_size_limit | sample_profiled | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| agent-embassy/medmcqa-checked-answers-slice-1 | 0 | deferred | resource_limit | dataset_size_limit | sample_profiled | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| agent-distillation-hf/paper-urls-v2-glm-53-opencode-124-traces | 1 | error | scan_failure | UnicodeEncodeError | sample_profiled | Reproduce the failing pinned file in isolation, inspect its format/encoding and repair the adapter or source before retrying. |
| open-athena/BFCL-Protocol-FTPO-Results | 1 | deferred | unsupported_source | No supported non-metadata data files in the complete pinned tree. | sample_profiled | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| agent-distillation-hf/qwen35-27b-hf-hub-qa-mcp-v05-open-ended-grounded-pi-160-traces | 1 | deferred | resource_limit | run_time_limit | sample_profiled | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| CyberMax-tools/smartthings-review-mood-sept-2026 | 1 | deferred | resource_limit | run_time_limit | sample_profiled | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| nyleeaa0503/sft-fixture-v62-094-toolace | 1 | deferred | resource_limit | run_time_limit | sample_profiled | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| dusersad12/toolace-function-calls | 1 | deferred | resource_limit | run_time_limit | sample_profiled | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| jddqd/xlam-toolace-sft | 1 | deferred | resource_limit | run_time_limit | sample_profiled | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| AgentPublic/cnil | 1 | deferred | resource_limit | dataset_size_limit | schema_preview | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| N-SecOps/Bug-Research-AI-Coding-Agents-Frequency-Location-Defect-Prediction-20843658 | 1 | deferred | resource_limit | dataset_time_limit | schema_preview | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| minpeter/toolace-parsed | 1 | deferred | resource_limit | run_time_limit | schema_preview | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| Jackrong/Agent-SWE-Traces-Qwen3.8-Flash | 1 | deferred | resource_limit | record_size_limit | Not measured / not reported | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| CatQualia/agent-orchestration-patterns-v1 | 1 | deferred | access_restriction | Gated source; anonymous full scan unavailable. | Not measured / not reported | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
| AISec-Team/AgentS4D | 1 | deferred | resource_limit | run_time_limit | Not measured / not reported | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| AS-T/AgentS4D | 1 | deferred | unsupported_source | No supported non-metadata data files in the complete pinned tree. | Not measured / not reported | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| alucent/mirror-APIGen-MT-5k | 1 | deferred | access_restriction | Gated source; anonymous full scan unavailable. | Not measured / not reported | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
| tuandunghcmut/apigen-mt-5k | 1 | deferred | access_restriction | Gated source; anonymous full scan unavailable. | Not measured / not reported | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
| dipta007/APIGen-MT-5k-with-cot | 1 | deferred | access_restriction | Gated source; anonymous full scan unavailable. | Not measured / not reported | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
| dipta007/APIGen-MT-5k-with-cot-v1-deepseek_deepseek | 1 | deferred | access_restriction | Gated source; anonymous full scan unavailable. | Not measured / not reported | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
| github:ShishirPatil/gorilla/bfcl-v4 | 0 | deferred | unsupported_source | GitHub source retains reviewed selected-file profiling; repository-wide passive manifest is unavailable. | Not measured / not reported | Use the existing selected-file pipeline; do not replace its measurements with generic manifest coverage. |
| WootzappLab/browser-agent-tasks | 1 | deferred | resource_limit | repository_tree_limit | Not measured / not reported | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| AgentCyberRange/CAGE | 1 | deferred | access_restriction | Gated source; anonymous full scan unavailable. | Not measured / not reported | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
| agents-course/certificates | 0 | deferred | resource_limit | repository_tree_limit | Not measured / not reported | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| agents-course/certificates | 0 | deferred | resource_limit | run_time_limit | Not measured / not reported | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| agents-course/certificates | 1 | deferred | resource_limit | repository_tree_limit | Not measured / not reported | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| agents-course/certificates | 0 | deferred | resource_limit | repository_tree_limit | Not measured / not reported | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| agents-course/certificates | 0 | deferred | resource_limit | repository_tree_limit | Not measured / not reported | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| ming9999/code-agent | 1 | deferred | access_restriction | Gated source; anonymous full scan unavailable. | Not measured / not reported | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
| tervel-ai/exc-01-ai-crypto-trading-terminal-and-autonomous-trading-agent | 1 | deferred | access_restriction | Gated source; anonymous full scan unavailable. | Not measured / not reported | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
| tervel-ai/exc-10-metaverse-city-platform-and-ai-persona-agents | 1 | deferred | access_restriction | Gated source; anonymous full scan unavailable. | Not measured / not reported | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
| agents-course/final-certificates | 0 | deferred | unsupported_source | No supported non-metadata data files in the complete pinned tree. | Not measured / not reported | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| agents-course/final-certificates | 1 | deferred | unsupported_source | No supported non-metadata data files in the complete pinned tree. | Not measured / not reported | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| agents-course/final-certificates | 0 | deferred | unsupported_source | No supported non-metadata data files in the complete pinned tree. | Not measured / not reported | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| clm-project/jev-boost-to-apigenmt-when2call-qwen3.6-35b-a3b-fp8-embeddings | 1 | deferred | unsupported_source | No supported non-metadata data files in the complete pinned tree. | Not measured / not reported | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| clm-project/jev-boost-to-hammer-bfcl-qwen3.6-35b-a3b-fp8-embeddings | 1 | deferred | unsupported_source | No supported non-metadata data files in the complete pinned tree. | Not measured / not reported | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| clm-project/jev-boost-to-hermes-bfcl-qwen3.6-35b-a3b-fp8-embeddings | 1 | deferred | unsupported_source | No supported non-metadata data files in the complete pinned tree. | Not measured / not reported | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| clm-project/jev-boost-to-irrelevance-bfcl-qwen3.6-35b-a3b-fp8-embeddings | 1 | deferred | unsupported_source | No supported non-metadata data files in the complete pinned tree. | Not measured / not reported | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| clm-project/jev-boost-to-toolace-when2call-qwen3.6-35b-a3b-fp8-embeddings | 1 | deferred | unsupported_source | No supported non-metadata data files in the complete pinned tree. | Not measured / not reported | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| clm-project/jev-boost-to-xlam-bfcl-qwen3.6-35b-a3b-fp8-embeddings | 1 | deferred | unsupported_source | No supported non-metadata data files in the complete pinned tree. | Not measured / not reported | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| Sleyn77/mobilerun-mobile-agent-data-sample | 1 | deferred | access_restriction | Gated source; anonymous full scan unavailable. | Not measured / not reported | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
| syvai/multi-bfcl | 1 | deferred | access_restriction | Gated source; anonymous full scan unavailable. | Not measured / not reported | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
| qualgo-technologies/Multilingual-BFCL | 1 | deferred | access_restriction | Gated source; anonymous full scan unavailable. | Not measured / not reported | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
| EdwardSJ151/multistep-tool | 1 | deferred | resource_limit | dataset_size_limit | Not measured / not reported | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| moltherm3/olmo-mirror-dolma-toolkit-suite | 1 | deferred | unsupported_source | No supported non-metadata data files in the complete pinned tree. | Not measured / not reported | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| CyberMax-tools/open-domain-ranks | 1 | deferred | resource_limit | repository_tree_limit | Not measured / not reported | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| tervel-ai/rl-03-outpatient-diagnostics-platform-as-an-agentic-environment | 1 | deferred | access_restriction | Gated source; anonymous full scan unavailable. | Not measured / not reported | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
| themohal/saraiki-tool-use-sft | 1 | deferred | access_restriction | Gated source; anonymous full scan unavailable. | Not measured / not reported | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
| tervel-ai/tec-03-cloud-ci-runners-and-an-llm-build-fixing-agent | 1 | deferred | access_restriction | Gated source; anonymous full scan unavailable. | Not measured / not reported | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
| CatLee123/Tools | 1 | deferred | unsupported_source | No supported non-metadata data files in the complete pinned tree. | Not measured / not reported | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| Salesforce/xlam-function-calling-60k | 1 | deferred | access_restriction | Gated source; anonymous full scan unavailable. | Not measured / not reported | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
| probityai/agent-evidence-vectors | 1 | error | scan_failure | IncompleteJSONError | Not measured / not reported | Reproduce the failing pinned file in isolation, inspect its format/encoding and repair the adapter or source before retrying. |
| ToolathlonBot/Annoy-PyEdu-Rs | 1 | error | source_unavailable | RepositoryNotFoundError | Not measured / not reported | Check the pinned source identity and permitted access; retain the old evidence until verified. |
| toolathlon-eval-10/Annoy-PyEdu-Rs | 1 | error | source_unavailable | RepositoryNotFoundError | Not measured / not reported | Check the pinned source identity and permitted access; retain the old evidence until verified. |
| ToolathlonBot/Annoy-PyEdu-Rs-Raw | 1 | error | source_unavailable | RepositoryNotFoundError | Not measured / not reported | Check the pinned source identity and permitted access; retain the old evidence until verified. |
| toolathlon-eval-06/Annoy-PyEdu-Rs-Raw | 1 | error | source_unavailable | RepositoryNotFoundError | Not measured / not reported | Check the pinned source identity and permitted access; retain the old evidence until verified. |
| toolathlon-eval-10/Annoy-PyEdu-Rs-Raw | 1 | error | source_unavailable | RepositoryNotFoundError | Not measured / not reported | Check the pinned source identity and permitted access; retain the old evidence until verified. |
| nvidia/When2Call | 1 | not_attempted | pending_review | Not measured / not reported | Not measured / not reported | Inspect the recorded file outcomes or schedule the normal profiling pipeline; do not infer a measurement. |

## Dataset purposes and review outcomes

| Purpose | Datasets |
|---|---|
| Outside project scope | 55 |
| Evaluation candidate | 21 |
| Research artifacts | 53 |
| Training | 98 |
| unreviewed | 59 |

| Documentation decision | Datasets |
|---|---|
| Access confirmation needed | 22 |
| Results or research artifacts | 56 |
| Research candidate | 20 |
| Existing scoped review | 3 |
| More documentation needed | 35 |
| Outside project scope | 55 |
| Training reference | 95 |

## Shared capabilities

Counts use the preferred dataset version once per category, not file profiles. Not applicable means the source has no relevant task; pending means evidence is insufficient.

| Category | Datasets |
|---|---|
| Function Calling | 159 |
| Tool-use Decisions | 48 |
| Agent Workflows &amp; Planning | 84 |
| Information Retrieval | 17 |
| Coding | 15 |
| Safety &amp; Security | 13 |
| Structured Output | 2 |

| Disposition | Recorded versions |
|---|---|
| mapped | 217 |
| not_applicable | 84 |
| pending | 11 |

## Distributions of profile measurements

These are descriptive statistics across profile values within each scope and purpose. The p95 of per-profile input-token p95 values is not a pooled token quantile. Small groups and nonrandom samples are reported as recorded, without claims of population representativeness.

### Rows scanned per profile

| Scope | Purpose | Measured profiles | Missing | Min | Median | p95 | Max |
|---|---|---|---|---|---|---|---|
| File metadata only | Outside project scope | 0 | 1 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| File metadata only | Research artifacts | 0 | 1 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| File metadata only | Training | 0 | 1 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| Full supported-file manifest | Outside project scope | 44 | 0 | Not measured / not reported | 19,711.5 | 431,691.85 | 5,940,466 |
| Full supported-file manifest | Evaluation candidate | 18 | 0 | Not measured / not reported | 2,407.5 | 16,060.3 | 23,270 |
| Full supported-file manifest | Research artifacts | 32 | 0 | Not measured / not reported | 2,083.5 | 89,362.4 | 731,884 |
| Full supported-file manifest | Training | 88 | 0 | Not measured / not reported | 11,775.5 | 153,956 | 190,836 |
| Full supported-file manifest | unreviewed | 32 | 0 | Not measured / not reported | 5,000 | 70,039.55 | 143,085 |
| Metadata only · measurements pending | Evaluation candidate | 0 | 1 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| Nonrandom content sample | Outside project scope | 5 | 0 | Not measured / not reported | 200 | 200 | 200 |
| Nonrandom content sample | Evaluation candidate | 1 | 0 | Not measured / not reported | 200 | 200 | 200 |
| Nonrandom content sample | Research artifacts | 10 | 0 | Not measured / not reported | 123 | 200 | 200 |
| Nonrandom content sample | Training | 5 | 0 | Not measured / not reported | 200 | 200 | 200 |
| Nonrandom content sample | unreviewed | 6 | 0 | Not measured / not reported | 200 | 200 | 200 |
| Partial supported-file manifest | Outside project scope | 1 | 4 | Not measured / not reported | 4,996 | 4,996 | 4,996 |
| Partial supported-file manifest | Research artifacts | 0 | 10 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| Partial supported-file manifest | Training | 1 | 1 | Not measured / not reported | 5,000 | 5,000 | 5,000 |
| Partial supported-file manifest | unreviewed | 0 | 21 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| complete selected file | Evaluation candidate | 4 | 0 | Not measured / not reported | 220 | 376 | 400 |
| complete selected file | Training | 2 | 0 | Not measured / not reported | 62,130 | 107,877 | 112,960 |

### Input tokens · per-profile p95

| Scope | Purpose | Measured profiles | Missing | Min | Median | p95 | Max |
|---|---|---|---|---|---|---|---|
| File metadata only | Outside project scope | 0 | 1 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| File metadata only | Research artifacts | 0 | 1 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| File metadata only | Training | 0 | 1 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| Full supported-file manifest | Outside project scope | 5 | 39 | Not measured / not reported | 16 | 41.6 | 46 |
| Full supported-file manifest | Evaluation candidate | 11 | 7 | Not measured / not reported | 185.4 | 637.75 | 707 |
| Full supported-file manifest | Research artifacts | 15 | 17 | Not measured / not reported | 83 | 3,025.32 | 6,454.2 |
| Full supported-file manifest | Training | 51 | 37 | Not measured / not reported | 200.05 | 3,634.17 | 8,850 |
| Full supported-file manifest | unreviewed | 26 | 6 | Not measured / not reported | 2,581.3 | 7,957.9 | 8,648.35 |
| Metadata only · measurements pending | Evaluation candidate | 0 | 1 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| Nonrandom content sample | Outside project scope | 0 | 5 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| Nonrandom content sample | Evaluation candidate | 1 | 0 | Not measured / not reported | 86.2 | 86.2 | 86.2 |
| Nonrandom content sample | Research artifacts | 3 | 7 | Not measured / not reported | 440.45 | 696.86 | 725.35 |
| Nonrandom content sample | Training | 3 | 2 | Not measured / not reported | 912.5 | 2,397.05 | 2,562 |
| Nonrandom content sample | unreviewed | 5 | 1 | Not measured / not reported | 872.9 | 3,196.1 | 3,196.1 |
| Partial supported-file manifest | Outside project scope | 0 | 5 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| Partial supported-file manifest | Research artifacts | 0 | 10 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| Partial supported-file manifest | Training | 1 | 1 | Not measured / not reported | 1,772.05 | 1,772.05 | 1,772.05 |
| Partial supported-file manifest | unreviewed | 0 | 21 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| complete selected file | Evaluation candidate | 4 | 0 | Not measured / not reported | 278.15 | 571.94 | 617.05 |
| complete selected file | Training | 2 | 0 | Not measured / not reported | 627 | 955.5 | 992 |

### Repeated-input rate per profile (%)

| Scope | Purpose | Measured profiles | Missing | Min | Median | p95 | Max |
|---|---|---|---|---|---|---|---|
| File metadata only | Outside project scope | 0 | 1 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| File metadata only | Research artifacts | 0 | 1 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| File metadata only | Training | 0 | 1 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| Full supported-file manifest | Outside project scope | 5 | 39 | Not measured / not reported | 92.41 | 98.24 | 98.52 |
| Full supported-file manifest | Evaluation candidate | 11 | 7 | Not measured / not reported | 7.63 | 99.6 | 99.6 |
| Full supported-file manifest | Research artifacts | 15 | 17 | Not measured / not reported | 0 | 91.57 | 99.74 |
| Full supported-file manifest | Training | 51 | 37 | Not measured / not reported | 0 | 50.38 | 99.76 |
| Full supported-file manifest | unreviewed | 27 | 5 | Not measured / not reported | 1.52 | 57.27 | 89.33 |
| Metadata only · measurements pending | Evaluation candidate | 0 | 1 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| Nonrandom content sample | Outside project scope | 0 | 5 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| Nonrandom content sample | Evaluation candidate | 1 | 0 | Not measured / not reported | 0 | 0 | 0 |
| Nonrandom content sample | Research artifacts | 3 | 7 | Not measured / not reported | 0 | 0 | 0 |
| Nonrandom content sample | Training | 3 | 2 | Not measured / not reported | 0 | 0 | 0 |
| Nonrandom content sample | unreviewed | 5 | 1 | Not measured / not reported | 0 | 6.16 | 7.45 |
| Partial supported-file manifest | Outside project scope | 0 | 5 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| Partial supported-file manifest | Research artifacts | 0 | 10 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| Partial supported-file manifest | Training | 1 | 1 | Not measured / not reported | 0 | 0 | 0 |
| Partial supported-file manifest | unreviewed | 0 | 21 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| complete selected file | Evaluation candidate | 4 | 0 | Not measured / not reported | 0 | 0 | 0 |
| complete selected file | Training | 2 | 0 | Not measured / not reported | 12.41 | 23.26 | 24.47 |

## Quality findings and incomplete evidence

Counts below retain their original meanings. A parse finding is not a failed model prediction, and absence of a recorded issue is not proof of semantic correctness.

| Dataset | Profile | Status | Rows | Invalid rows | Parse errors | Recorded finding / scope note |
|---|---|---|---|---|---|---|
| BFCL | irrelevance | Structure validated | 240 | 0 | Not measured / not reported | See profile provenance |
| BFCL | multiple | Structure validated | 200 | 0 | Not measured / not reported | See profile provenance |
| BFCL | parallel | Structure validated | 200 | 0 | Not measured / not reported | See profile provenance |
| BFCL | simple python | Structure validated | 400 | 0 | Not measured / not reported | See profile provenance |
| Glaive v2 | tool use dialogue | Needs review | 112,960 | 7 | Not measured / not reported | invalid_required_argument_schema: 6; invalid_tool_structure: 7; required_argument_not_in_properties: 4 |
| ToolACE | tool use dialogue | Needs review | 11,300 | 0 | Not measured / not reported | required_argument_not_in_properties: 1 |
| 2026-12-04-am-qwen36-0-da-tools-15-a | Nonrandom content sample | Sample only · unverified | 2 | Not measured / not reported | 0 | Bounded content sample profiled; not a full scan or benchmark approval. |
| apigen-mt-5k | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable. |
| toolace-parsed | File metadata only | File metadata only | Not measured / not reported | Not measured / not reported | Not measured / not reported | Pinned file schema and footer inspected; row sampling deferred by recorded file limits. |
| APIGen-MT-5k-with-cot | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable. |
| APIGen-MT-5k-with-cot-v1-deepseek_deepseek | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable. |
| APIGen_5k_cleaned_tau2tool_nothink_replacedv3 | Nonrandom content sample | Sample only · unverified | 200 | Not measured / not reported | 0 | Bounded content sample profiled; not a full scan or benchmark approval. |
| APIGen_5k_processed_replacedv3 | Nonrandom content sample | Sample only · unverified | 200 | Not measured / not reported | 0 | Bounded content sample profiled; not a full scan or benchmark approval. |
| apigen_zhtw_done | Nonrandom content sample | Sample only · unverified | 200 | Not measured / not reported | 0 | Bounded content sample profiled; not a full scan or benchmark approval. |
| SmartThings App Review Mood Around the Sept 2026 Fridge Firmware Incident \| Gripeline | Nonrandom content sample | Sample only · unverified | 126 | Not measured / not reported | 0 | Bounded content sample profiled; not a full scan or benchmark approval. |
| Open Domain Ranks (10.3M domains) \| Linkheft | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | repository_tree_limit |
| bfcl-activations-think | Nonrandom content sample | Sample only · unverified | 200 | Not measured / not reported | 0 | Bounded content sample profiled; not a full scan or benchmark approval. |
| bfcl-rollouts | Nonrandom content sample | Sample only · unverified | 200 | Not measured / not reported | 0 | Bounded content sample profiled; not a full scan or benchmark approval. |
| bfcl | Nonrandom content sample | Sample only · unverified | 200 | Not measured / not reported | 0 | Bounded content sample profiled; not a full scan or benchmark approval. |
| bfcl_func_tool_multi_turn_proc_2 | Nonrandom content sample | Sample only · unverified | 200 | Not measured / not reported | 0 | Bounded content sample profiled; not a full scan or benchmark approval. |
| Replication Package for &quot;Do Decades of Bug Research Transfer to AI Coding Agents? An Empirical Study of Frequency, Location, and Defect Prediction&quot; | File metadata only | File metadata only | Not measured / not reported | Not measured / not reported | Not measured / not reported | Pinned file schema and footer inspected; row sampling deferred by recorded file limits. |
| certificates | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | repository_tree_limit |
| final-certificates | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | No supported non-metadata data files in the complete pinned tree. |
| CNIL Deliberations Dataset | File metadata only | File metadata only | Not measured / not reported | Not measured / not reported | Not measured / not reported | Pinned file schema and footer inspected; row sampling deferred by recorded file limits. |
| Function-Calling SFT: Email Drafting Tools | Nonrandom content sample | Sample only · unverified | 200 | Not measured / not reported | 0 | Bounded content sample profiled; not a full scan or benchmark approval. |
| Function-Calling SFT: Loan Application Tools | Nonrandom content sample | Sample only · unverified | 200 | Not measured / not reported | 0 | Bounded content sample profiled; not a full scan or benchmark approval. |
| paper-urls-v2-glm-53-opencode-124-traces | Nonrandom content sample | Sample only · unverified | 18 | Not measured / not reported | 0 | Bounded content sample profiled; not a full scan or benchmark approval. |
| qwen35-27b-hf-hub-qa-mcp-v05-open-ended-grounded-pi-160-traces | Nonrandom content sample | Sample only · unverified | 46 | Not measured / not reported | 0 | Bounded content sample profiled; not a full scan or benchmark approval. |
| Space agents.md discovery – agent traces | Full supported-file manifest | Full scan · parse findings | 5,612 | Not measured / not reported | 1 | Every supported file in the automatic manifest was downloaded and scanned to EOF. Generic structure and answer semantics remain unapproved. |
| Protocol FTPO campaign aggregate results | Nonrandom content sample | Sample only · unverified | 19 | Not measured / not reported | 0 | Bounded content sample profiled; not a full scan or benchmark approval. |
| BFCL-RL-Campaign-Artifacts-2026.10.11 | Nonrandom content sample | Sample only · unverified | 200 | Not measured / not reported | 0 | Bounded content sample profiled; not a full scan or benchmark approval. |
| toolace fixture batch 094 | Nonrandom content sample | Sample only · unverified | 200 | Not measured / not reported | 0 | Bounded content sample profiled; not a full scan or benchmark approval. |
| xlam-toolace-sft | Nonrandom content sample | Sample only · unverified | 200 | Not measured / not reported | 0 | Bounded content sample profiled; not a full scan or benchmark approval. |
| agent-memory | Nonrandom content sample | Sample only · unverified | 2 | Not measured / not reported | 0 | Bounded content sample profiled; not a full scan or benchmark approval. |
| APIGen-MT-5k | Nonrandom content sample | Sample only · unverified | 49 | Not measured / not reported | 0 | Bounded content sample profiled; not a full scan or benchmark approval. |
| xLAM / APIGen | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable. |
| Assignment-2 | Nonrandom content sample | Sample only · unverified | 200 | Not measured / not reported | 0 | Bounded content sample profiled; not a full scan or benchmark approval. |
| BFCL / Gorilla function-call records | Nonrandom content sample | Sample only · unverified | 200 | Not measured / not reported | 0 | Bounded content sample profiled; not a full scan or benchmark approval. |
| bfcl-index | Nonrandom content sample | Sample only · unverified | 200 | Not measured / not reported | 0 | Bounded content sample profiled; not a full scan or benchmark approval. |
| bfcl-ms | Nonrandom content sample | Sample only · unverified | 200 | Not measured / not reported | 0 | Bounded content sample profiled; not a full scan or benchmark approval. |
| kormedmcqa-checked-answers-slice-1 | Nonrandom content sample | Sample only · unverified | 200 | Not measured / not reported | 0 | Bounded content sample profiled; not a full scan or benchmark approval. |
| medmcqa-checked-answers-slice-1 | Nonrandom content sample | Sample only · unverified | 200 | Not measured / not reported | 0 | Bounded content sample profiled; not a full scan or benchmark approval. |
| Measuring Completeness in Agent Societies | Nonrandom content sample | Sample only · unverified | 200 | Not measured / not reported | 0 | Bounded content sample profiled; not a full scan or benchmark approval. |
| toolace-function-calls | Nonrandom content sample | Sample only · unverified | 97 | Not measured / not reported | 3 | Bounded content sample profiled; not a full scan or benchmark approval. |
| Agent SWE Traces - Qwen3.8 Flash | Partial supported-file manifest | Profiling deferred | 5,000 | Not measured / not reported | 0 | record_size_limit |
| Agent-Orchestration-Patterns — multi-agent design rules | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable. |
| AgentS4D | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | run_time_limit |
| AgentS4D | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | No supported non-metadata data files in the complete pinned tree. |
| APIGen-MT-5k | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable. |
| browser-agent-tasks | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | repository_tree_limit |
| CAGE | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable. |
| code-agent | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable. |
| exc-01-ai-crypto-trading-terminal-and-autonomous-trading-agent | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable. |
| exc-10-metaverse-city-platform-and-ai-persona-agents | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable. |
| rl-03-outpatient-diagnostics-platform-as-an-agentic-environment | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable. |
| tec-03-cloud-ci-runners-and-an-llm-build-fixing-agent | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable. |
| jev-boost-to-apigenmt-when2call-qwen3.6-35b-a3b-fp8-embeddings | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | No supported non-metadata data files in the complete pinned tree. |
| jev-boost-to-hammer-bfcl-qwen3.6-35b-a3b-fp8-embeddings | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | No supported non-metadata data files in the complete pinned tree. |
| jev-boost-to-hermes-bfcl-qwen3.6-35b-a3b-fp8-embeddings | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | No supported non-metadata data files in the complete pinned tree. |
| jev-boost-to-irrelevance-bfcl-qwen3.6-35b-a3b-fp8-embeddings | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | No supported non-metadata data files in the complete pinned tree. |
| jev-boost-to-toolace-when2call-qwen3.6-35b-a3b-fp8-embeddings | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | No supported non-metadata data files in the complete pinned tree. |
| jev-boost-to-xlam-bfcl-qwen3.6-35b-a3b-fp8-embeddings | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | No supported non-metadata data files in the complete pinned tree. |
| Mobilerun Mobile Agent Data (sample) | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable. |
| MultiBFCL | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable. |
| Multilingual BFCL | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable. |
| multistep-tool | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | dataset_size_limit |
| olmo-mirror-dolma-toolkit-suite | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | No supported non-metadata data files in the complete pinned tree. |
| saraiki-tool-use-sft | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable. |
| Tools | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | No supported non-metadata data files in the complete pinned tree. |
| agent-evidence-vectors | Partial supported-file manifest | Error | 4,996 | Not measured / not reported | 0 | IncompleteJSONError |
| Annoy-PyEdu-Rs | Partial supported-file manifest | Error | Not measured / not reported | Not measured / not reported | Not measured / not reported | RepositoryNotFoundError |
| Annoy-PyEdu-Rs-Raw | Partial supported-file manifest | Error | Not measured / not reported | Not measured / not reported | Not measured / not reported | RepositoryNotFoundError |
| Annoy-PyEdu-Rs | Partial supported-file manifest | Error | Not measured / not reported | Not measured / not reported | Not measured / not reported | RepositoryNotFoundError |
| Annoy-PyEdu-Rs-Raw | Partial supported-file manifest | Error | Not measured / not reported | Not measured / not reported | Not measured / not reported | RepositoryNotFoundError |
| Annoy-PyEdu-Rs-Raw | Partial supported-file manifest | Error | Not measured / not reported | Not measured / not reported | Not measured / not reported | RepositoryNotFoundError |
| When2Call | Metadata only · measurements pending | Metadata only | Not measured / not reported | Not measured / not reported | Not measured / not reported | See profile provenance |

## Recorded exact-input overlap

Only pairs explicitly computed by the schema-specific bundle are included. Missing pairs are not zero. Exact normalized-input equality does not establish training contamination; near-duplicate and semantic overlap remain unmeasured.

| Left profile | Right profile | Shared unique initial inputs |
|---|---|---|
| bfcl_v4_irrelevance | bfcl_v4_multiple | 0 |
| bfcl_v4_irrelevance | bfcl_v4_parallel | 0 |
| bfcl_v4_irrelevance | bfcl_v4_simple_python | 0 |
| bfcl_v4_irrelevance | glaive_train | 0 |
| bfcl_v4_irrelevance | toolace_train | 0 |
| bfcl_v4_multiple | bfcl_v4_parallel | 0 |
| bfcl_v4_multiple | bfcl_v4_simple_python | 0 |
| bfcl_v4_multiple | glaive_train | 0 |
| bfcl_v4_multiple | toolace_train | 0 |
| bfcl_v4_parallel | bfcl_v4_simple_python | 0 |
| bfcl_v4_parallel | glaive_train | 0 |
| bfcl_v4_parallel | toolace_train | 0 |
| bfcl_v4_simple_python | glaive_train | 0 |
| bfcl_v4_simple_python | toolace_train | 0 |
| glaive_train | toolace_train | 0 |

## Measurement definitions and limitations

- The catalog counts repositories and recorded immutable versions separately. Overview statistics select one evidence-preferred version per repository, exactly as Dataset Profiles does; alternate versions remain in the JSON inventory.
- One dataset may have multiple selected-file profiles. Each profile is an observation; selected files, full supported-file manifests, partial manifests and nonrandom samples retain separate scopes and purposes.
- Rows are physical scanned records in that scope, not globally unique questions. Alternate exports and mirrors may overlap. No global unique-example total is inferred.
- Numeric completeness means a recorded value is available. Observed zero is available; null, absent fields and a repetition denominator of zero are unavailable. Availability is not semantic correctness or approval.
- Input-token p95 statistics below summarize per-profile p95 values, not pooled row-level token lengths. Tokenizers and input-recognition methods must be checked before interpreting comparisons.
- Repeated-input rate is repeated initial inputs / eligible inputs within each profile. Schema-specific checks use scanned rows; generic diagnostics use recognized inputs. Rates are not pooled between profiles.
- Reference coverage measures presence under the recorded reference rule. An assistant response in training data is not a verified correct answer. Full generic scanning does not validate task schemas, gold answers or model evaluation eligibility.
- Declared splits, languages, columns and licenses are source declarations; observed columns and computed counts are separate. Missing declarations are not guessed from repository names or mirrors.
- Capability labels are reviewed descriptions, not performance scores. Categories may overlap; their counts should not be summed into a dataset total.
- Failed or deferred latest attempts do not erase older successful exact-version evidence. Their separate provenance is retained. No new API downloads, source execution, model inference, training or scored-result publication occurs during reporting.

### Definitions retained from the selected-file profiler

- Initial input = canonical JSON of messages before the first assistant response plus parsed tool definitions, excluding system prose. Token lengths use the pinned tokenizer without special/chat-template tokens; they do not establish model context fit.
- Conversation characters = system text plus every parsed message's content, including reference responses. Glaive roles are recovered heuristically from transcript markers.
- Input duplicates/overlap hash NFC text with collapsed whitespace, sorted object keys and preserved list order; exact initial-input equality is not proof of training contamination. Record duplicates use the full source row except its id.
- Reference coverage denominator = structurally valid rows. BFCL uses joined gold IDs or the explicit no-call category rule; training datasets use assistant-response presence, not verified gold semantics.
- Schema validation checks container/message/tool structure and required-argument definitions. It does not execute functions, check tool availability or establish official benchmark pass rates.
- Native IDs are retained for BFCL; training files use revision-bound source-row positions. Unknown statistics are null, never inferred zero.

## Source and report provenance

| Publication | Recorded identity / timestamp |
|---|---|
| catalog_observed_at | 2026-12-05T02:38:35.604277+00:00 |
| catalog_run_id | 20261205T023835604277Z |
| discovery_profiles_observed_at | 2026-12-05T04:59:51.600328+00:00 |
| discovery_profiles_run_id | 20261205T023951197346Z |
| latest_discovery_attempt_counts | deferred: 71; error: 7; full_profiled: 232; full_profiled_with_findings: 1 |
| profiles_completed_at | 2026-12-05T02:39:04.729597+00:00 |
| profiles_run_id | 20261205T023837763483Z |

Input SHA-256: `6115f55715c23b238b063b01b18f020810bfae1944077b570625eec298c04d7c`. Taxonomy: `agent-capability-groups-v1`. Artifact hashes are in `manifest.json`; `input.json.gz` supports offline regeneration. Full revisions and source/profile identities are retained in the sheets and machine-readable files.

Regenerate from PostgreSQL with `python -m src.datasets.reporting --target hosted`, or replay the saved input with `python -m src.datasets.reporting --snapshot PATH/input.json.gz`. The weekly Prefect flow uses the same generator after profiling publication.
