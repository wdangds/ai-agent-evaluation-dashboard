# Full eligible coverage report — 2026-12-05

All five pinned sources were examined with the existing single-action adapters and ten model tokenizers. The submitted pilot remains unchanged. Source terms and task limitations are documented in [the run guide](FULL_DATASET_EVALUATION.md).

| Dataset | Source records | Eligible in extension comparison | Submitted pilot | Remaining per model | New array tasks |
|---|---:|---:|---:|---:|---:|
| BFCL (four Python categories) | 1,040 | 840 | 500 | 340 | 40 |
| Glaive | 112,960 | 21,631 | 500 | 21,131 | 2,120 |
| ToolACE | 11,300 | 8,969 | 500 | 8,469 | 850 |
| APIGen | 5,000 | 3,983 | 500 | 3,483 | 350 |
| When2Call | 3,652 | 3,652 | 500 | 3,152 | 320 |

The new requests cover **36,575 remaining inputs × 10 checkpoints = 365,750 generations**, partitioned into 368 chunks of at most 100 examples and 3,680 model/chunk tasks. The pilot supplies another 25,000 generations when it finishes. Submission wrappers release bounded waves rather than enqueueing every task at once.

BFCL additionally has the separately completed 200-example, ten-model comparison. Those inputs are preserved and excluded from both this extension and its submitted 500-example pilot. Across that existing comparison and this new scope, all 1,040 records in the four declared BFCL categories are accounted for. The new aggregate alone has an 840-example denominator; it is not labeled as a 1,040-example score.

## Why source and eligible counts differ

- Glaive: 39,213 records have no supported reference tool call; 34,598 lack usable tool definitions; 11,544 repeat a normalized input; 5,974 fail other reference/schema checks.
- ToolACE: 1,355 have unsupported reference syntax, 748 lack tools, 194 fail other reference/schema checks, and 34 duplicate an input.
- APIGen: 993 reference tools outside the usable declared tool set; 24 have an unsupported first tool action.
- When2Call: all 3,652 test/MCQ records qualify. Correct categories are tool call, request for information, and cannot answer; direct response remains a distractor option.
- BFCL: 200 records belong to the existing completed comparison. They are not data-quality failures.

No additional candidate was excluded by the common context limit. Every accepted unique input fits all ten tokenizers without input truncation. A final short chunk retains all remaining examples.

Glaive, ToolACE, and APIGen remain training-reference diagnostics. When2Call uses generated JSON option selection. These scopes do not establish full multi-turn agent success or five statistically independent populations.

## Verification

Twelve focused tests passed. The transfer runner/planner imported from an isolated copy of the packaged files. A temporary synthetic chunk verified safe extraction, scoring, missing-model handling, and full-denominator aggregation; no synthetic scores were saved or published. The final file inventory, source accounting, original pilot membership, and scoring code bindings verified.

No UVA jobs were submitted by local preparation. No model weights were downloaded, and no hosted database writes were made.
