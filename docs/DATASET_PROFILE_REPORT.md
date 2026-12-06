# Database-wide dataset report

Generated: 2026-12-06T18:19:04.154051+00:00. This report describes published dataset metadata and profiling evidence; it contains no new model evaluation results.

**286 datasets · 312 recorded versions · 289 preferred-version profiles.**

All datasets, including the original reviewed sources, use the same reporting path. Full per-dataset sheets are in [DATASET_PROFILES.md](DATASET_PROFILES.md). JSON and CSV exports accompany each generated report bundle.

## Completeness

A missing measurement can mean unavailable access, an incomplete scan, an unsupported input shape, no eligible inputs, or a check that was not run. Metadata-only and outside-scope sources are retained rather than assigned invented measurements.

| Population | Field | Available | Missing | Total | Available (%) |
|---|---|---|---|---|---|
| Preferred datasets | Description | 286 | 0 | 286 | 100 |
| Preferred datasets | Purpose | 249 | 37 | 286 | 87.06 |
| Preferred datasets | License declaration | 190 | 96 | 286 | 66.43 |
| Preferred datasets | Languages declared | 154 | 132 | 286 | 53.85 |
| Preferred datasets | Split declarations | 39 | 247 | 286 | 13.64 |
| Preferred datasets | Declared columns | 36 | 250 | 286 | 12.59 |
| Preferred datasets | Observed columns | 246 | 40 | 286 | 86.01 |
| Preferred datasets | Source modification date | 252 | 34 | 286 | 88.11 |
| Preferred datasets | Documentation decision recorded | 286 | 0 | 286 | 100 |
| Preferred datasets | Capability classification | 276 | 10 | 286 | 96.5 |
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
| tervel-ai/exc-01-ai-crypto-trading-terminal-and-autonomous-trading-agent | 1 | deferred | access_restriction | Gated source; anonymous full scan unavailable. | Not measured / not reported | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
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
| tervel-ai/tec-03-cloud-ci-runners-and-an-llm-build-fixing-agent | 1 | deferred | access_restriction | Gated source; anonymous full scan unavailable. | Not measured / not reported | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
| ming9999/code-agent | 1 | deferred | access_restriction | Gated source; anonymous full scan unavailable. | Not measured / not reported | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
| agents-course/final-certificates | 0 | deferred | unsupported_source | No supported non-metadata data files in the complete pinned tree. | Not measured / not reported | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| agents-course/final-certificates | 1 | deferred | unsupported_source | No supported non-metadata data files in the complete pinned tree. | Not measured / not reported | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| agents-course/final-certificates | 0 | deferred | unsupported_source | No supported non-metadata data files in the complete pinned tree. | Not measured / not reported | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| clm-project/jev-boost-to-apigenmt-when2call-qwen3.6-35b-a3b-fp8-embeddings | 1 | deferred | unsupported_source | No supported non-metadata data files in the complete pinned tree. | Not measured / not reported | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| clm-project/jev-boost-to-hammer-bfcl-qwen3.6-35b-a3b-fp8-embeddings | 1 | deferred | unsupported_source | No supported non-metadata data files in the complete pinned tree. | Not measured / not reported | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| clm-project/jev-boost-to-hermes-bfcl-qwen3.6-35b-a3b-fp8-embeddings | 1 | deferred | unsupported_source | No supported non-metadata data files in the complete pinned tree. | Not measured / not reported | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| clm-project/jev-boost-to-irrelevance-bfcl-qwen3.6-35b-a3b-fp8-embeddings | 1 | deferred | unsupported_source | No supported non-metadata data files in the complete pinned tree. | Not measured / not reported | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| clm-project/jev-boost-to-toolace-when2call-qwen3.6-35b-a3b-fp8-embeddings | 1 | deferred | unsupported_source | No supported non-metadata data files in the complete pinned tree. | Not measured / not reported | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| clm-project/jev-boost-to-xlam-bfcl-qwen3.6-35b-a3b-fp8-embeddings | 1 | deferred | unsupported_source | No supported non-metadata data files in the complete pinned tree. | Not measured / not reported | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| tervel-ai/exc-10-metaverse-city-platform-and-ai-persona-agents | 1 | deferred | access_restriction | Gated source; anonymous full scan unavailable. | Not measured / not reported | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
| Sleyn77/mobilerun-mobile-agent-data-sample | 1 | deferred | access_restriction | Gated source; anonymous full scan unavailable. | Not measured / not reported | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
| syvai/multi-bfcl | 1 | deferred | access_restriction | Gated source; anonymous full scan unavailable. | Not measured / not reported | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
| qualgo-technologies/Multilingual-BFCL | 1 | deferred | access_restriction | Gated source; anonymous full scan unavailable. | Not measured / not reported | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
| EdwardSJ151/multistep-tool | 1 | deferred | resource_limit | dataset_size_limit | Not measured / not reported | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| moltherm3/olmo-mirror-dolma-toolkit-suite | 1 | deferred | unsupported_source | No supported non-metadata data files in the complete pinned tree. | Not measured / not reported | Review the manifest and a passive format adapter; a data-free repository may legitimately remain unmeasured. |
| CyberMax-tools/open-domain-ranks | 1 | deferred | resource_limit | repository_tree_limit | Not measured / not reported | Resume time-limited work in the weekly pipeline. Review persistent size/inventory bounds before allocating a larger worker. |
| tervel-ai/rl-03-outpatient-diagnostics-platform-as-an-agentic-environment | 1 | deferred | access_restriction | Gated source; anonymous full scan unavailable. | Not measured / not reported | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
| themohal/saraiki-tool-use-sft | 1 | deferred | access_restriction | Gated source; anonymous full scan unavailable. | Not measured / not reported | Obtain source approval and authorized access before rescanning; do not bypass the gate. |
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
| Research artifacts | 55 |
| Training | 118 |
| unreviewed | 37 |

| Documentation decision | Datasets |
|---|---|
| Access confirmation needed | 22 |
| Results or research artifacts | 58 |
| Research candidate | 20 |
| Existing scoped review | 3 |
| More documentation needed | 13 |
| Outside project scope | 55 |
| Training reference | 115 |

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
| not_applicable | 85 |
| pending | 10 |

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
| Full supported-file manifest | Research artifacts | 33 | 0 | Not measured / not reported | 1,167 | 81,490.8 | 731,884 |
| Full supported-file manifest | Training | 105 | 0 | Not measured / not reported | 7,211 | 153,955.6 | 190,836 |
| Full supported-file manifest | unreviewed | 14 | 0 | Not measured / not reported | 3,501.5 | 56,904.75 | 143,085 |
| Metadata only · measurements pending | Evaluation candidate | 0 | 1 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| Nonrandom content sample | Outside project scope | 5 | 0 | Not measured / not reported | 200 | 200 | 200 |
| Nonrandom content sample | Evaluation candidate | 1 | 0 | Not measured / not reported | 200 | 200 | 200 |
| Nonrandom content sample | Research artifacts | 10 | 0 | Not measured / not reported | 123 | 200 | 200 |
| Nonrandom content sample | Training | 8 | 0 | Not measured / not reported | 200 | 200 | 200 |
| Nonrandom content sample | unreviewed | 3 | 0 | Not measured / not reported | 200 | 200 | 200 |
| Partial supported-file manifest | Outside project scope | 1 | 4 | Not measured / not reported | 4,996 | 4,996 | 4,996 |
| Partial supported-file manifest | Research artifacts | 0 | 11 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| Partial supported-file manifest | Training | 1 | 1 | Not measured / not reported | 5,000 | 5,000 | 5,000 |
| Partial supported-file manifest | unreviewed | 0 | 20 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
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
| Full supported-file manifest | Research artifacts | 16 | 17 | Not measured / not reported | 92.22 | 2,780.4 | 6,454.2 |
| Full supported-file manifest | Training | 66 | 39 | Not measured / not reported | 213.1 | 6,169.79 | 8,850 |
| Full supported-file manifest | unreviewed | 10 | 4 | Not measured / not reported | 791.45 | 2,621.67 | 2,976 |
| Metadata only · measurements pending | Evaluation candidate | 0 | 1 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| Nonrandom content sample | Outside project scope | 0 | 5 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| Nonrandom content sample | Evaluation candidate | 1 | 0 | Not measured / not reported | 86.2 | 86.2 | 86.2 |
| Nonrandom content sample | Research artifacts | 3 | 7 | Not measured / not reported | 440.45 | 696.86 | 725.35 |
| Nonrandom content sample | Training | 5 | 3 | Not measured / not reported | 2,562 | 3,196.1 | 3,196.1 |
| Nonrandom content sample | unreviewed | 3 | 0 | Not measured / not reported | 467.05 | 832.31 | 872.9 |
| Partial supported-file manifest | Outside project scope | 0 | 5 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| Partial supported-file manifest | Research artifacts | 0 | 11 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| Partial supported-file manifest | Training | 1 | 1 | Not measured / not reported | 1,772.05 | 1,772.05 | 1,772.05 |
| Partial supported-file manifest | unreviewed | 0 | 20 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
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
| Full supported-file manifest | Research artifacts | 16 | 17 | Not measured / not reported | 0 | 90.98 | 99.74 |
| Full supported-file manifest | Training | 66 | 39 | Not measured / not reported | 0.03 | 50.57 | 99.76 |
| Full supported-file manifest | unreviewed | 11 | 3 | Not measured / not reported | 1.52 | 56.25 | 58.8 |
| Metadata only · measurements pending | Evaluation candidate | 0 | 1 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| Nonrandom content sample | Outside project scope | 0 | 5 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| Nonrandom content sample | Evaluation candidate | 1 | 0 | Not measured / not reported | 0 | 0 | 0 |
| Nonrandom content sample | Research artifacts | 3 | 7 | Not measured / not reported | 0 | 0 | 0 |
| Nonrandom content sample | Training | 5 | 3 | Not measured / not reported | 0 | 0 | 0 |
| Nonrandom content sample | unreviewed | 3 | 0 | Not measured / not reported | 1 | 6.8 | 7.45 |
| Partial supported-file manifest | Outside project scope | 0 | 5 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| Partial supported-file manifest | Research artifacts | 0 | 11 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
| Partial supported-file manifest | Training | 1 | 1 | Not measured / not reported | 0 | 0 | 0 |
| Partial supported-file manifest | unreviewed | 0 | 20 | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not measured / not reported |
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
| AI crypto-trading terminal and autonomous trading agent | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable. |
| Metaverse city platform and AI persona agents | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable. |
| Outpatient diagnostics platform as an agentic environment | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable. |
| Cloud CI runners and an LLM build-fixing agent | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable. |
| APIGen-MT-5k | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable. |
| browser-agent-tasks | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | repository_tree_limit |
| CAGE | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable. |
| code-agent | Partial supported-file manifest | Profiling deferred | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable. |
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

The original schema-specific pairs below retain their original definitions and scope. Missing pairs are not zero. Exact normalized-input equality does not establish training contamination. A separate CPU quality audit, when present below, extends coverage using explicitly different request-only and request/tool-context definitions.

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


Broader CPU audit: 2026-12-06T18:15:12.002732+00:00. 312 recorded versions; 618 / 40,877 files audited; 12 byte-identical file groups across repositories; 337 cross-repository version pairs with exact request matches; 4 split pairs with exact request matches; 147 version pairs with verified lexical-near matches.

| Dataset version | Files audited / inventory | Status | Recognized requests | Tool-schema rows inspected | Call-reference rows inspected | Outstanding scope |
|---|---|---|---|---|---|---|
| agentic-robotics-group-31 · snapshot 2 | 0 / 28 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 28 |
| 2026-12-04-hospital-self-sacrificial-qwen36-0-da-tools-15-a | 0 / 334 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 334 |
| apigen-inferred | 1 / 1 | complete | 36,857 | 36,857 | 36,855 | Not reported |
| swellmeter-google-trending-searches · snapshot 1 | 0 / 43 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 43 |
| bfcl · annon124816/bfcl | 0 / 6508 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 6,508 |
| jev-boost-to-toolace-when2call-qwen3.6-35b-a3b-fp8-embeddings | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | No supported non-metadata data files in the complete pinned tree.: 1 |
| bfcl-v3-multilingual | 50 / 50 | complete | 22,270 | 11,110 | Not measured / not reported | Not reported |
| dataset-creator-reddit-bestofredditorupdates | 0 / 1 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1 |
| ru_bfcl | 39 / 39 | complete | 4,440 | 3,641 | Not measured / not reported | Not reported |
| rl-03-outpatient-diagnostics-platform-as-an-agentic-environment | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable.: 1 |
| apigen-mt-5k-hermes-tr | 1 / 1 | complete | 5,000 | 5,000 | 2 | Not reported |
| arc-agent-commerce · snapshot 2 | 0 / 194 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 194 |
| mcp_tool_schema_token_bloat_minimizer_teaser | 3 / 3 | complete | 50 | Not measured / not reported | Not measured / not reported | Not reported |
| course-certificates-of-excellence · snapshot 2 | 0 / 1 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1 |
| apigen-function-calling | 1 / 1 | complete | 103,402 | Not measured / not reported | Not measured / not reported | Not reported |
| function-calling-smarthome | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| 2026-12-04-am-qwen36-0-da-tools-15-a | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | No supported non-metadata data files in the complete pinned tree.: 1 |
| swellmeter-google-trending-searches · snapshot 2 | 0 / 44 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 44 |
| repro-2605.05497-olcp-agent-trace | 0 / 1 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1 |
| APIGen_5k_hermes | 1 / 1 | complete | 5,000 | 5,000 | 3 | Not reported |
| function-calling-task-management | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| ToolACE-fc-window-03 | 1 / 1 | complete | 500 | 500 | Not measured / not reported | Not reported |
| qwen35-27b-hf-hub-qa-mcp-v05-open-ended-pi-160-traces | 0 / 306 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 306 |
| function-calling-food-delivery | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| sft-fixture-v62-079-toolace | 1 / 1 | complete | 500 | Not measured / not reported | Not measured / not reported | Not reported |
| distill-coding-agent-mix | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| awardtide-federal-contracts-ending | 0 / 6 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 6 |
| unit4-students-scores · snapshot 1 | 0 / 1 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1 |
| agentic-incident-response-20261204-dataset | 4 / 4 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| APIGen-MT-5k-tool-format | 1 / 1 | complete | 5,000 | 5,000 | 4,977 | Not reported |
| function-calling-parking-reservation | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| function-calling-tutoring-session | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| saas-email-security-snapshot | 0 / 3 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 3 |
| BFCL V4 · snapshot 2 | 4 / 4 | complete | 1,040 | 1,040 | Not measured / not reported | Not reported |
| BFCL-V4-Parallel-Native | 2 / 2 | complete | Not measured / not reported | 440 | Not measured / not reported | Not reported |
| curvewire-us-macro-panel | 0 / 8 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 8 |
| APIGen_5k_arguments_fixed_hermes_corrected | 1 / 1 | complete | 5,000 | 5,000 | 3 | Not reported |
| financial-algorithmic-trading-function-calling | 2 / 2 | complete | 200 | Not measured / not reported | Not measured / not reported | Not reported |
| m12nut-tool-unfastenplus19_20261204_121149 | 0 / 4 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 4 |
| contemplative-agent-data | 0 / 2 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 2 |
| kevscope-cve-kev-epss-daily | 0 / 7 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 7 |
| agentdatahub-series-catalogue | 0 / 1 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1 |
| function-calling-salon-appointment | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| sft-fixture-v62-086-toolace | 1 / 1 | complete | 500 | Not measured / not reported | Not measured / not reported | Not reported |
| qwen35-4b-hf-hub-qa-mcp-v05-glm-53-pi-160-traces | 0 / 567 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 567 |
| Tools | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | No supported non-metadata data files in the complete pinned tree.: 1 |
| qwen35-27b-hf-hub-qa-judged-repeated-pi-160-eval | 0 / 438 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 438 |
| Automationbench-tools | 0 / 4 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 4 |
| azooKey-agentic-corpus · snapshot 2 | 0 / 2 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 2 |
| APIGen-50k | 1 / 1 | complete | 50,000 | Not measured / not reported | Not measured / not reported | Not reported |
| agentordeal | 4 / 4 | complete | 1,324 | Not measured / not reported | Not measured / not reported | Not reported |
| multistep-tool | 0 / 8057 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 8,057 |
| Salesforce__APIGen-MT-5k | 1 / 1 | complete | 5,000 | 5,000 | 4,977 | Not reported |
| bfcl-v1-jev-routing | 7 / 7 | complete | 250 | Not measured / not reported | Not measured / not reported | Not reported |
| 2605.08647-agentcollab-trace | 0 / 1 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1 |
| fipsbook-us-census-geographies | 0 / 13 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 13 |
| Structure-Closure-BFCL-v6 | 5 / 5 | complete | 14,784 | Not measured / not reported | Not measured / not reported | Not reported |
| UN-Transcript-Agent-Public | 0 / 127 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 127 |
| APIGen-MT-5k | 1 / 1 | complete | 5,000 | 5,000 | 4,977 | Not reported |
| API-gen-MT-Ungated | 1 / 1 | complete | 5,000 | 5,000 | 4,977 | Not reported |
| ai-tool-graveyard · snapshot 2 | 0 / 2 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 2 |
| certificates · snapshot 5 | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | repository_tree_limit: 1 |
| apigen-converted-dataset | 2 / 2 | complete | 740 | Not measured / not reported | Not measured / not reported | Not reported |
| jev-boost-to-hammer-bfcl-qwen3.6-35b-a3b-fp8-embeddings | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | No supported non-metadata data files in the complete pinned tree.: 1 |
| agent-society-completeness | 0 / 28 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 28 |
| function-calling-train-booking | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| BFCL-Protocol-FTPO-Results | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | No supported non-metadata data files in the complete pinned tree.: 1 |
| CAGE | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable.: 1 |
| DCAgent2_bfcl-parity_laion_rl_tp4s64_8x_flat25_baseline_20260227_210219 | 0 / 1 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1 |
| multi-bfcl | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable.: 1 |
| figurewell-sec-xbrl-financials | 0 / 6 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 6 |
| APIGent-grpo | 1 / 1 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| function-calling-translation-service | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| sft-fixture-v62-090-toolace | 1 / 1 | complete | 500 | Not measured / not reported | Not measured / not reported | Not reported |
| debug_apigen | 1 / 1 | complete | Not measured / not reported | 269 | Not measured / not reported | Not reported |
| CloudSurf-4B-FC-bfcl-results | 0 / 1 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1 |
| course-certificates-of-excellence · snapshot 3 | 0 / 1 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1 |
| mirror-APIGen-MT-5k | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable.: 1 |
| certificates · snapshot 1 | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | repository_tree_limit: 1 |
| sft-fixture-v62-078-toolace | 1 / 1 | complete | 500 | Not measured / not reported | Not measured / not reported | Not reported |
| apigen-with-thinking-1.5k | 1 / 1 | complete | 1,500 | 1,500 | 1,500 | Not reported |
| sft-fixture-v62-083-toolace | 1 / 1 | complete | 500 | Not measured / not reported | Not measured / not reported | Not reported |
| fastvar-multiturn-toolace-carrier-20261031 | 24 / 24 | complete | 12,000 | 12,000 | Not measured / not reported | Not reported |
| ToolACE-fc-window-07 | 1 / 1 | complete | 500 | 500 | Not measured / not reported | Not reported |
| recallroll-vehicle-recalls | 0 / 6 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 6 |
| APIGen-MT-5k-train-val | 2 / 2 | complete | 4,801 | 4,801 | 4,778 | Not reported |
| coffermap-federal-spending-by-county | 0 / 12 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 12 |
| function-calling-subscription-service | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| ToolACE-fc-window-05 | 1 / 1 | complete | 500 | 500 | Not measured / not reported | Not reported |
| psd-bfcl | 19 / 19 | complete | Not measured / not reported | 753 | Not measured / not reported | Not reported |
| function-calling-ride-hailing | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| superintelligence-search-questions | 0 / 3 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 3 |
| function-calling-carpool | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| eventwren-sec-8k-events | 0 / 6 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 6 |
| agentic-ai-options-results · snapshot 2 | 0 / 1 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1 |
| hireheat-career-site-jobs-weekly | 0 / 3 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 3 |
| apigen_zhtw | 1 / 1 | complete | 10,500 | 10,500 | 10,500 | Not reported |
| toolace-sft | 4 / 4 | complete | 10,666 | 10,666 | 9,128 | Not reported |
| jev-boost-to-irrelevance-bfcl-qwen3.6-35b-a3b-fp8-embeddings | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | No supported non-metadata data files in the complete pinned tree.: 1 |
| course-certificates-of-excellence · snapshot 1 | 0 / 1 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1 |
| ai-tool-graveyard · snapshot 1 | 0 / 2 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 2 |
| superintelligence-ban-bill-coverage | 0 / 4 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 4 |
| function-calling-currency-exchange | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| sft-fixture-v62-087-toolace | 1 / 1 | complete | 500 | Not measured / not reported | Not measured / not reported | Not reported |
| agent-orchestration-patterns-v1 | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable.: 1 |
| 2026-12-04-dh-qwen36-0-da-tools-15-a | 0 / 108 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 108 |
| function-calling-note-taking | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| function-calling-real-estate | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| pingroll-mcp-server-uptime | 0 / 5 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 5 |
| function-calling-insurance-claim | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| function-calling-laundry-service | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| repro-2501.09345-llm-cascades-agent-trace | 0 / 1 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1 |
| ToolACE-fc-window-02 | 1 / 1 | complete | 500 | 500 | Not measured / not reported | Not reported |
| tech-hiring-snapshot | 0 / 3 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 3 |
| unit4-students-scores · snapshot 5 | 0 / 1 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1 |
| function-calling-video-queue | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| agent-evidence-vectors | 0 / 13334 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 13,334 |
| qwen35-4b-think-opd-skill-27b-hf-hub-qa-judged-repeated-pi-160-eval | 0 / 413 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 413 |
| treegraft-agent-trace | 0 / 1 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1 |
| agent-safety-benchmark · snapshot 3 | 6 / 6 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| tec-03-cloud-ci-runners-and-an-llm-build-fixing-agent | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable.: 1 |
| solver-market-agentic-database · snapshot 2 | 0 / 9 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 9 |
| APIGent-grpo-smallest | 1 / 1 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| function-calling-news-subscription | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| ai_recruiting_agent_usage · snapshot 2 | 0 / 1411 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1,411 |
| agent-directory | 0 / 3 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 3 |
| Annoy-PyEdu-Rs-Raw · toolathlon-eval-06/Annoy-PyEdu-Rs-Raw | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | RepositoryNotFoundError: 1 |
| qwen36-27b-gguf-bfcl-v4-quantization-pilot-corrected-v3 | 0 / 37 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 37 |
| aprm-amityco_apigen_tau_bench_split_turn | 8 / 8 | complete | Not measured / not reported | 99,266 | Not measured / not reported | Not reported |
| exc-01-ai-crypto-trading-terminal-and-autonomous-trading-agent | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable.: 1 |
| xlam-function-calling-60k | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable.: 1 |
| sft-fixture-v62-081-toolace | 1 / 1 | complete | 500 | Not measured / not reported | Not measured / not reported | Not reported |
| agentic-robotics-group-31 · snapshot 1 | 0 / 23 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 23 |
| BFCL_V4-trajectories | 0 / 30 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 30 |
| bfcl-v4-jev-routing | 35 / 35 | complete | 250 | Not measured / not reported | Not measured / not reported | Not reported |
| BFCL V4 · snapshot 1 | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | GitHub source retains reviewed selected-file profiling; repository-wide passive manifest is unavailable.: 1 |
| unit4-students-scores · snapshot 4 | 0 / 1 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1 |
| tw-bfcl-v4 | 27 / 27 | complete | 4,291 | 3,491 | Not measured / not reported | Not reported |
| function-calling-vpn-service | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| ai-agent-security-tools | 0 / 1 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1 |
| ai_recruiting_agent_usage · snapshot 1 | 0 / 1410 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1,410 |
| function-calling-fitness-tracker | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| unit4-students-scores · snapshot 3 | 0 / 1 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1 |
| unit4-students-scores · snapshot 2 | 0 / 1 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1 |
| Team-ACE__ToolACE | 1 / 1 | complete | 11,300 | 10,552 | Not measured / not reported | Not reported |
| ToolACE · brabra6767/ToolACE | 1 / 1 | complete | 11,300 | 10,552 | Not measured / not reported | Not reported |
| function-calling-event-ticketing | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| agenttune-apigen-SFT-qwen3-0.6b-traces | 0 / 2 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 2 |
| certificates · snapshot 4 | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | repository_tree_limit: 1 |
| Annoy-PyEdu-Rs-Raw · ToolathlonBot/Annoy-PyEdu-Rs-Raw | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | RepositoryNotFoundError: 1 |
| qwen35-4b-think-opd-skill-27b-hf-hub-qa-pi-160-opd-rollouts | 0 / 520 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 520 |
| repro-2602.18958-kernel-cate-agent-trace | 0 / 1 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1 |
| qwen35-4b-think-base-hf-hub-qa-judged-repeated-pi-160-eval | 0 / 413 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 413 |
| arc-agent-commerce · snapshot 1 | 0 / 194 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 194 |
| jev-boost-to-apigenmt-when2call-qwen3.6-35b-a3b-fp8-embeddings | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | No supported non-metadata data files in the complete pinned tree.: 1 |
| function-calling-job-application | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| BFCL-Arabic-Parallel | 11 / 11 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| APIGen-MT-300-Next-Action | 2 / 2 | complete | 400 | 400 | 400 | Not reported |
| app-complaint-stats | 0 / 3 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 3 |
| BFCL-RL-Campaign-Artifacts-2026.10.11 | 0 / 15 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 15 |
| APIGen-MT-5k-sharegpt | 1 / 1 | complete | 5,000 | 5,000 | 4,977 | Not reported |
| jev-boost-to-hermes-bfcl-qwen3.6-35b-a3b-fp8-embeddings | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | No supported non-metadata data files in the complete pinned tree.: 1 |
| AgentS4D · AS-T/AgentS4D | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | No supported non-metadata data files in the complete pinned tree.: 1 |
| function-calling-library-book | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| sft-fixture-v62-089-toolace | 1 / 1 | complete | 500 | Not measured / not reported | Not measured / not reported | Not reported |
| function-calling-messaging | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| Bug-Research-AI-Coding-Agents-Frequency-Location-Defect-Prediction-20843658 | 0 / 11 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 11 |
| bfcl-live | 7 / 7 | complete | 4,502 | 4,502 | Not measured / not reported | Not reported |
| azooKey-agentic-corpus · snapshot 1 | 0 / 2 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 2 |
| sft-fixture-v62-093-toolace | 1 / 1 | complete | 500 | Not measured / not reported | Not measured / not reported | Not reported |
| negative_FC_from_apigen | 1 / 1 | complete | 3,863 | 3,863 | Not measured / not reported | Not reported |
| bfcl_v3 | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| APIGen_ZHtw | 1 / 1 | complete | 10,500 | 10,500 | Not measured / not reported | Not reported |
| sft-fixture-v62-088-toolace | 1 / 1 | complete | 500 | Not measured / not reported | Not measured / not reported | Not reported |
| 2605.08647-agentcollab-results | 0 / 1 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1 |
| medmcqa-checked-answers-slice-1 · snapshot 2 | 0 / 408 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 408 |
| function-calling-crypto-wallet | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| agent-memory | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | No supported non-metadata data files in the complete pinned tree.: 1 |
| final-certificates · snapshot 2 | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | No supported non-metadata data files in the complete pinned tree.: 1 |
| function-calling-meal-planning | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| When2Call | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | profile_manifest_unavailable: 1 |
| mcp-tool-poisoning-eval-50 | 1 / 1 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| orbitwren-orbital-compute-tracker · snapshot 2 | 0 / 6 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 6 |
| colmad-table12-agent-trace | 0 / 1 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1 |
| ToolACE-fc-window-11 | 1 / 1 | complete | 500 | 500 | Not measured / not reported | Not reported |
| 2026-12-04-mask-qwen36-0-da-tools-15-a | 0 / 18 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 18 |
| jev-boost-to-xlam-bfcl-qwen3.6-35b-a3b-fp8-embeddings | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | No supported non-metadata data files in the complete pinned tree.: 1 |
| ToolACE-fc-window-12 | 1 / 1 | complete | 500 | 500 | Not measured / not reported | Not reported |
| riskroll-sec-10k-10q-sections | 0 / 8 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 8 |
| exc-10-metaverse-city-platform-and-ai-persona-agents | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable.: 1 |
| state-administrations-directory | 0 / 56 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 56 |
| apigen-mt-5k-hermes | 1 / 1 | complete | 5,000 | 5,000 | 3 | Not reported |
| toumaii-toolace | 24 / 24 | complete | 100,846 | Not measured / not reported | Not measured / not reported | Not reported |
| Annoy-PyEdu-Rs · toolathlon-eval-10/Annoy-PyEdu-Rs | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | RepositoryNotFoundError: 1 |
| 2026-12-05-odcv-qwen36-0-da-tools-15-a | 0 / 240 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 240 |
| Berkeley-Function-Calling-Leaderboard | 49 / 49 | complete | 5,251 | 4,051 | Not measured / not reported | Not reported |
| apigen-tau-bench-split-turn | 6 / 6 | complete | 46,127 | 46,127 | 40,934 | Not reported |
| karthur-agent-traces | 0 / 6 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 6 |
| fitkoc-tool-calling-tr | 3 / 3 | complete | 307 | 307 | 182 | Not reported |
| Glaive Function Calling v2 | 1 / 1 | complete | 112,953 | 112,960 | 2,361 | Not reported |
| bfcl_main | 1 / 1 | complete | 19,297 | 19,297 | Not measured / not reported | Not reported |
| bfcl-tr | 1 / 1 | complete | Not measured / not reported | 250 | Not measured / not reported | Not reported |
| neurips2026-repro-agent-traces | 0 / 16 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 16 |
| function-calling-music-playlist | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| ai-tool-prices | 0 / 23 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 23 |
| dole | 0 / 60 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 60 |
| policywren-us-ai-policy-tracker | 0 / 7 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 7 |
| function-calling-grocery-delivery | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| sft-fixture-v62-085-toolace | 1 / 1 | complete | 500 | Not measured / not reported | Not measured / not reported | Not reported |
| ToolACE · Team-ACE/ToolACE | 1 / 1 | complete | 11,300 | 10,552 | Not measured / not reported | Not reported |
| us-zip-codes-demographics | 0 / 3 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 3 |
| bfcl-rollouts | 0 / 5 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 5 |
| function-calling-gym-membership | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| apigen-mt-5k | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable.: 1 |
| homeassistant-tool-calling | 1 / 2 | partial | 1,800 | Not measured / not reported | Not measured / not reported | file_size_limit: 1 |
| dataset-exercise2 | 0 / 22 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 22 |
| function-calling-utility-bill | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| bfcl-liquid-test | 1 / 1 | complete | 143,085 | 84,292 | Not measured / not reported | Not reported |
| final-certificates · snapshot 1 | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | No supported non-metadata data files in the complete pinned tree.: 1 |
| hermes_salesforce_apigen_tool_use | 1 / 1 | complete | 2,899 | 2,899 | Not measured / not reported | Not reported |
| function-calling-support-ticket | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| nvidia__BFCL-Hi | 10 / 10 | complete | 2,251 | 2,251 | Not measured / not reported | Not reported |
| haulroll-new-motor-carriers | 0 / 5 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 5 |
| coding-agent-security-benchmark | 1 / 1 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| bfcl-activations-fulloutput | 0 / 7 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 7 |
| apigen-mt-5k-parsed | 2 / 2 | complete | 10,000 | 10,000 | 9,954 | Not reported |
| sec-form4-insider-transactions | 0 / 5 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 5 |
| open-domain-ranks | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | repository_tree_limit: 1 |
| qwen35-4b-think-base-hf-hub-qa-mcp-v05-judged-repeated-pi-160-eval | 0 / 413 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 413 |
| ToolACE-fc-window-10 | 1 / 1 | complete | 500 | 500 | Not measured / not reported | Not reported |
| Annoy-PyEdu-Rs-Raw · toolathlon-eval-10/Annoy-PyEdu-Rs-Raw | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | RepositoryNotFoundError: 1 |
| sft-fixture-v62-084-toolace | 1 / 1 | complete | 500 | Not measured / not reported | Not measured / not reported | Not reported |
| bfcl_func_tool_multi_turn_proc | 1 / 1 | complete | Not measured / not reported | 6,770 | Not measured / not reported | Not reported |
| fastvar-toolace-source-ledgers-20261031 | 24 / 24 | complete | 12,000 | 12,000 | Not measured / not reported | Not reported |
| saraiki-tool-use-sft | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable.: 1 |
| paper-urls-v2-glm-53-opencode-124-traces | 0 / 2935 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 2,935 |
| bfcl-index | 0 / 1 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1 |
| olmo-mirror-dolma-toolkit-suite | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | No supported non-metadata data files in the complete pinned tree.: 1 |
| sft-fixture-v62-082-toolace | 1 / 1 | complete | 500 | Not measured / not reported | Not measured / not reported | Not reported |
| orbitwren-orbital-compute-tracker · snapshot 1 | 0 / 6 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 6 |
| ToolACE-fc-window-09 | 1 / 1 | complete | 500 | 500 | Not measured / not reported | Not reported |
| bs-agent-function-calling-v01 | 10 / 10 | complete | 11,550 | Not measured / not reported | Not measured / not reported | Not reported |
| bfcl-nonlive | 8 / 8 | complete | 2,780 | 2,780 | Not measured / not reported | Not reported |
| function-calling-social-media-post | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| Multilingual-BFCL | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable.: 1 |
| function-calling-house-cleaning | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| API_gen_mt5k_fit | 3 / 3 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| fastvar-toolace-original-carriers-20261028 | 32 / 32 | complete | 16,000 | 16,000 | Not measured / not reported | Not reported |
| online-tool-benchmarks | 0 / 2 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 2 |
| Annoy-PyEdu-Rs · ToolathlonBot/Annoy-PyEdu-Rs | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | RepositoryNotFoundError: 1 |
| APIGen_5k_arguments_fixed_hermes | 1 / 1 | complete | 5,000 | 5,000 | 3 | Not reported |
| qwen4-pi-agent-sft-v2 | 0 / 2 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | access_restriction: 2 |
| bfcl-pt-pt | 19 / 19 | complete | 3,397 | 3,397 | Not measured / not reported | Not reported |
| solver-market-agentic-database · snapshot 1 | 0 / 9 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 9 |
| repro-2606.13221-softelo-agent-trace | 0 / 1 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1 |
| Agent-SWE-Traces-Qwen3.8-Flash | 8 / 8 | complete | 17,145 | 17,145 | 17,145 | Not reported |
| qwen35-4b-think-opd-skill-27b-hf-hub-qa-pi-160-eval | 0 / 379 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 379 |
| function-calling-movie-tickets | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| toolroll-mcp-registry-snapshot | 0 / 4 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 4 |
| agent-safety-benchmark · snapshot 1 | 6 / 6 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| code-agent | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable.: 1 |
| APIGen-MT-5k-with-cot | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable.: 1 |
| agentic-ai-options-results · snapshot 1 | 0 / 1 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1 |
| certificates · snapshot 3 | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | repository_tree_limit: 1 |
| fire-2604.13491-agent-trace | 0 / 103 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 103 |
| browser-agent-tasks | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | repository_tree_limit: 1 |
| sft-fixture-v62-092-toolace | 1 / 1 | complete | 500 | Not measured / not reported | Not measured / not reported | Not reported |
| agent-security-exam-bank | 1 / 1 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| instructkr-apigen | 1 / 1 | complete | 5,000 | 5,000 | 4,977 | Not reported |
| sft-fixture-v62-080-toolace | 1 / 1 | complete | 500 | Not measured / not reported | Not measured / not reported | Not reported |
| ratchet-toolcall-exam-bfcl | 3 / 3 | complete | 299 | 300 | Not measured / not reported | Not reported |
| sft-fixture-v62-091-toolace | 1 / 1 | complete | 500 | Not measured / not reported | Not measured / not reported | Not reported |
| agent-safety-benchmark · snapshot 2 | 6 / 6 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| thefomite-agent-census | 0 / 109 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 109 |
| ToolACE-fc-window-06 | 1 / 1 | complete | 500 | 500 | Not measured / not reported | Not reported |
| repro-2605.08083-autotts-agent-trace | 0 / 1 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1 |
| ToolACE-fc-window-08 | 1 / 1 | complete | 500 | 500 | Not measured / not reported | Not reported |
| hawkes-2604.01342-agent-trace | 0 / 1 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 1 |
| APIGen-MT-5k-with-cot-v1-deepseek_deepseek | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable.: 1 |
| bfcl-activations-think | 0 / 23 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 23 |
| APIGen_5k_arguments_fixed | 1 / 1 | complete | 5,000 | 5,000 | 4,977 | Not reported |
| ToolWeave_BFCL_Rollout_Case_Study | 0 / 10 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 10 |
| function-calling-stock-trading | 2 / 2 | complete | Not measured / not reported | Not measured / not reported | Not measured / not reported | Not reported |
| medmcqa-checked-answers-slice-1 · snapshot 1 | 0 / 414 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 414 |
| openai-function-calling-5k | 1 / 1 | complete | 5,000 | 5,000 | 5,000 | Not reported |
| ToolACE-fc-window-04 | 1 / 1 | complete | 500 | 500 | Not measured / not reported | Not reported |
| cnil | 0 / 114 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 114 |
| final-certificates · snapshot 3 | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | No supported non-metadata data files in the complete pinned tree.: 1 |
| agentic-robotics-group-17-ex2 | 0 / 63 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 63 |
| space-agents-md-traces | 0 / 36 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 36 |
| ToolACE-fc-window-01 | 1 / 1 | complete | 500 | 500 | Not measured / not reported | Not reported |
| azooKey-agentic-corpus · snapshot 3 | 0 / 2 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | task_checks_not_applicable: 2 |
| apigen_zhtw_done | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | run_time_limit: 1 |
| certificates · snapshot 2 | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | run_time_limit: 1 |
| qwen35-27b-hf-hub-qa-mcp-v05-open-ended-grounded-pi-160-traces | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | run_time_limit: 1 |
| sft-fixture-v62-094-toolace | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | run_time_limit: 1 |
| toolace-function-calls | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | run_time_limit: 1 |
| bfcl-ms | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | run_time_limit: 1 |
| smartthings-review-mood-sept-2026 | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | run_time_limit: 1 |
| AgentS4D · AISec-Team/AgentS4D | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | run_time_limit: 1 |
| mobilerun-mobile-agent-data-sample | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | Gated source; anonymous full scan unavailable.: 1 |
| toolace-parsed | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | run_time_limit: 1 |
| kormedmcqa-checked-answers-slice-1 | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | run_time_limit: 1 |
| APIGen_5k_cleaned_tau2tool_nothink_replacedv3 | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | run_time_limit: 1 |
| bfcl_func_tool_multi_turn_proc_2 | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | run_time_limit: 1 |
| APIGen-MT 5K | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | run_time_limit: 1 |
| APIGen_5k_processed_replacedv3 | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | run_time_limit: 1 |
| bfcl · ezosa/bfcl | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | run_time_limit: 1 |
| Assignment-2 | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | run_time_limit: 1 |
| function-calling-email-drafting | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | run_time_limit: 1 |
| function-calling-loan-application | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | run_time_limit: 1 |
| xlam-toolace-sft | 0 / 0 | not_measured | Not measured / not reported | Not measured / not reported | Not measured / not reported | run_time_limit: 1 |


- Whole supported files at catalog revisions, with explicit resource/access/format deferrals. All retained profile hashes participate in byte-mirror checks. Request equality excludes system/tool context; context equality additionally requires the normalized request and recorded tool representation to match. Near matches are lexical candidates, not semantic equivalence or contamination proof.
- Schema/reference checks validate supported representations and argument structure, never factual answer correctness or tool execution.
- Missing overlap pairs are unmeasured or have no observed matches in the audited scope, never proof of independence. Full dataset coverage requires all manifest files and recognized request shapes.
- Split labels retain their evidence: embedded JSON/row labels are observed; filenames are inferred; a lone publisher split is a declaration. Configuration mixtures are not independently validated.
- Near candidates use bottom-k hashed word shingles and exact Jaccard verification. Candidate retrieval is approximate; short/oversized inputs and capped candidates remain explicit. Paraphrases, translations and semantic duplication are not measured.
- Mirror groups prove identical recorded file bytes, not common authorship, equivalent licenses, or identical complete repositories. Same-repository version history is separate from cross-repository overlap.
- Only full-file transactions enter overlap sets. Interrupted files roll back; completed immutable contents are reused. No raw prompts, references or tool arguments are published.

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
| quality_run_id | 20261206T181512002399Z |

Input SHA-256: `92039e96e7f05de967d85f08dc83d90ff7661a37e7b3d98a47c24b3b74181041`. Taxonomy: `agent-capability-groups-v1`. Artifact hashes are in `manifest.json`; `input.json.gz` supports offline regeneration. Full revisions and source/profile identities are retained in the sheets and machine-readable files.

Regenerate from PostgreSQL with `python -m src.datasets.reporting --target hosted`, or replay the saved input with `python -m src.datasets.reporting --snapshot PATH/input.json.gz`. The weekly Prefect flow uses the same generator after profiling publication.
