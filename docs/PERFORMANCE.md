# Analytical performance views

The dashboard's **Performance** tab is wired to the existing Supabase scored
result store through the catalog snapshot. Before results arrive, the three
charts display labeled empty states, with no example scores, fabricated points
or rankings. New imports populate these views on the normal 60-second refresh.
No new evaluation, model download, database table or scheduler is introduced.

## Three questions

1. **One model, across datasets:** choose an exact model revision. A scatter plot
   displays task accuracy for each evaluated dataset version and frozen sample.
   Click a point to inspect dataset purpose/review, source link, profiling status,
   model version, scorer, frozen sample, protocol and imported collection.
2. **One dataset, across models:** choose an exact dataset revision. A scatter plot
   displays completed model measurements, preserving distinct samples/protocols.
   Each point has the same drill-down panel. Error bars are 95% Wilson intervals.
3. **Model × dataset for a task:** a categorical heatmap displays model versions as
   rows and dataset/sample/protocol combinations as columns. Up to twelve models
   and eight datasets can be selected. Real zero accuracy has a color; unmeasured
   pairs remain blank. A table ranks selected models **within each column**,
   retaining ties. One-model columns have no comparative evidence.

A heatmap fits these categorical axes. Contour interpolation would imply values
between model/dataset categories or across unmeasured pairs, which this view does
not estimate. No global ranking or average across datasets is calculated: their
questions, reference quality, difficulty and sample designs differ.

## Tasks and metric definitions

The initial filters reflect the currently supported BFCL categories:

- All scored tasks: pooled passed cases / expected cases across the run's categories.
- Function calling: pooled `simple_python`, `multiple`, `parallel` cases.
- Single function call: `simple_python`.
- Tool selection: `multiple`.
- Parallel calls: `parallel`.
- Abstention / no applicable tool: `irrelevance`.

Pooling uses case counts, not an unweighted average of percentages. The
function-calling aggregate requires all three mapped categories. General agent,
web navigation and multi-turn tasks need supported datasets/scorers and explicit
category mappings; discovered task labels alone do not produce scores.

Only complete imported model runs with complete explicit task denominators are
plotted. Partial runs and unknown/missing protocol evidence remain visible in
Discovery & coverage but are withheld from these analytical charts. Metadata-only
and training dataset candidates can be selected; selection does not approve them
for evaluation. Profiled evaluation sources are preferred as default selections.

A protocol fingerprint binds scorer ID/code, generation settings, scorer bindings
and common runtime. Heatmap columns additionally bind dataset revision, frozen
sample and task. Separate frozen samples/protocols are never averaged or ranked
together. Scores and case counts come from validated imports; upstream card
scores and development smoke outputs are not used.

Wilson intervals summarize binomial sampling uncertainty. Correlated examples
can make these intervals too narrow; related checkpoints are not independent
replications. Ranking is descriptive,
not a significance test or a claim of family-wide superiority. Frozen subsets do
not establish whole-dataset performance or absence of training contamination.

## Implementation and validation

- `src/catalog/coverage.py` exposes category aggregates and protocol fingerprints
  from imported collections; no raw prompts, gold answers or private paths enter
  the browser snapshot.
- `src/dashboard/performance.py` builds charts, selectors, count-weighted task
  metrics, tied ranks and point details. A click must identify a measurement
  visible in the current figure; stale clicks and missing cells have no score.
- `tests/test_performance.py` uses synthetic local fixtures to exercise both
  populated and empty views, zero accuracy, weighted task totals, uncertainty,
  protocol/sample separation, ties, blank cells and real Dash click callbacks.
  These fixtures never enter the hosted database.

References: [Dash graph clickData](https://dash.plotly.com/interactive-graphing),
[Plotly categorical heatmaps](https://plotly.com/python/heatmaps/).
