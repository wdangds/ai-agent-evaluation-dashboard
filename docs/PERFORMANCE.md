# Capability comparison and aggregation

`src/dashboard/capabilities.py` is the central registry; mappings require a known scorer and exact task identifier. Similar dataset names or Hub tags do not create equivalent measurements.

| Original task | Standardized capability | What correctness includes |
|---|---|---|
| BFCL `simple_python` | Single Function Calling | Correct function and arguments for one available tool |
| BFCL `multiple` | Tool Selection & Calling | Correct choice among tools **and** correct arguments |
| BFCL `parallel` | Parallel Function Calling | Correct independent calls in one response |
| BFCL `irrelevance` | Tool Abstention | Valid empty calls list when no tool applies |
| Reference-call `simple_python` / `multiple` / `parallel` | Same descriptive capabilities, diagnostic evidence only | Exact reference-call multiset rather than the BFCL checker |
| When2Call `decision_*` | Response Selection, displayed after import | Generated option correctness across disjoint response labels |

Four capabilities currently have published benchmark measurements. Response Selection has a prepared adapter and registry mapping, with no invented score before import. There is no separately observed argument-only accuracy, sequential execution score or multi-turn success rate.

## Analytical hierarchy

Validated per-case outcomes → stored benchmark task counts → reviewed capability group → model coverage summary. The website consumes stored counts, never recomputes ground-truth assessments or reads raw journals.

For capability c in a single frozen sample:

`accuracy(c) = 100 × sum(passed task cases mapped to c) / sum(expected task cases mapped to c)`

Only complete captured task denominators qualify. This is example-weighted within disjoint task groups, not an average of percentages with unequal denominators. Current BFCL capabilities each map to one category. When2Call response classes can combine within their one MCQ sample.

1. Validate completeness, explicit counts, score/count agreement and registered metric semantics.
2. Deduplicate identical results by exact model revision and dataset revision / frozen sample / protocol. Conflicting repeats are withheld instead of selecting the best score.
3. Select one common comparison panel per source/metric: most complete model checkpoints, then largest sample, then deterministic immutable identity. Expected task counts must agree across all models in that panel. Selection never uses model scores.
4. Fix those panels before user filters. Alternative revisions, overlapping samples and repeated runs are never summed. A larger full-coverage panel replaces a smaller one only when it has at least the same model coverage under this rule.
5. Do not average across incompatible metrics or independent-population assumptions that have not been reviewed. Multiple competing source measurements for one capability produce an unavailable aggregate, not an invented score. Training-reference diagnostics remain in Dataset Profiles and do not become held-out benchmark evidence.

The leaderboard deliberately omits an overall column. Model Profiles can show the accuracy of **one common source-specific sample** while that uniquely defines its Evaluation Score; this is not a cross-benchmark rating. If no single basis exists, it is N/A. Under the current 200-item BFCL sample, these values exactly match the previously imported model scores.

## Coverage and comparability

`coverage = available capability scores / capabilities currently measured by the platform`.

Missing/incomplete results are unavailable, not zero. An observed zero is retained. Unknown protocols, invalid counts and conflicting repeats are withheld. Model revisions remain separate with readable labels. Catalog discoveries and infrastructure smoke checks are not evaluated models. Completed record totals refer to selected comparison panels, not all repeated historical imports or globally unique questions.

Only models evaluated within the same source panel share that sample/difficulty. A model missing another panel is marked partial; no imputed or rescaled overall score rewards narrower coverage. No new significance or family-wide superiority claim is made. Training exposure, related families and shared dataset ancestry remain limitations.

## Serving

Two figures show model-by-capability accuracy and capability comparison. Both use 0–100 scores; missing cells remain empty and tooltips report numerator, denominator, source and metric. Up to 30 filtered model rows are plotted to keep charts readable; the searchable/sortable table retains all rows. Metadata and charts use the same pure aggregation function. Interactions do not query PostgreSQL, launch evaluation or update stored evidence.
