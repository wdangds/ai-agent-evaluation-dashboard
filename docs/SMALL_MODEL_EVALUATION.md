# Original small-model extension (compatibility note)

The maintained instructions are in [Evaluation](SCORED_EVALUATION.md). For the existing seven-model extension, use its generated private `NEXT_STEPS.md` and `score_returned_bundle.sh` under `data/processed/evaluation/small-model-extension/`.

This filename stays because the original transfer builder copies it. The original three models' 600 outcomes are reused, giving ten models on 200 BFCL cases after the seven-model extension. SmolLM3's clock is frozen, Qwen3's tied-parameter accounting is recorded, and Nanbeige remains deferred; see [lessons](../PROBLEM.md). Preserve each experiment's original files and do not infer eligibility from smoke answer quality.
