# Original model exploration (compatibility note)

See [Evaluation](SCORED_EVALUATION.md) for the maintained workflow and [lessons](../PROBLEM.md) for interface restrictions. The existing transferred exploration bundle uses `setup_exploration.sh`, `submit_exploration.sh` and `export_exploration.sh` from its own directory.

This filename stays because the original transfer builder copies it. Exploration captures synthetic loading/template/runtime evidence, not benchmark accuracy. Preserve the original reports; a successful smoke run alone does not approve a checkpoint for scoring.
