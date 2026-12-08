# Hermes extension (compatibility note)

See [Evaluation](SCORED_EVALUATION.md) for the maintained workflow. The original Hermes upload uses `setup_evaluation.sh`, `submit_evaluation.sh hermes2` and `export_evaluation.sh` from its own transferred directory. Its frozen 200 BFCL cases and previous execution bindings stay unchanged.

This filename stays because the original transfer builder copies it. Keep returned archives/checksums and the private preparation directory; publish only the validated collection, not smoke results.
