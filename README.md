# AI Agent Evaluation Dashboard

We study two things: **how small language models perform on agent/tool tasks**, and **how useful and well documented the datasets are**.

The [live dashboard](https://ai-agent-evaluation-dashboard-dio8.onrender.com/) shows model performance, model profiles, dataset profiles, and the project's methods. A dataset can have several capability tags. An unevaluated model or dataset stays visible with an empty performance chart.

The separate [study-data release](publishable-data/README.md) documents sources,
measurements, annotations, evaluation evidence, reuse terms and downloadable archives.
It does not add download buttons to the dashboard.

## How it works

1. Get model/dataset information and pinned source files from Hugging Face and GitHub.
2. Profile datasets and store metadata, measurements and evaluation summaries in PostgreSQL: Docker locally, Supabase online.
3. Refresh the CPU pipeline weekly using GitHub Actions and Prefect.
4. Manually submit GPU evaluations to UVA, download the results, verify and score them, then publish the summaries.
5. Serve the cached results using Dash and Gunicorn on Render. The website offers no downloads.

Profiling describes data; evaluation scores a model. A successful GPU job does not mean the model answered correctly. We do not train models in this pipeline.

## Where to start

| You want to… | Read |
| --- | --- |
| Run discovery, dataset profiling or the weekly refresh | [Pipeline](docs/PIPELINE.md) |
| Submit UVA jobs and collect scores | [Evaluation](docs/SCORED_EVALUATION.md) |
| Understand the tables and relationships | [Database](docs/DATABASE.md) |
| Run the app, customize it or deploy changes | [Development](docs/DEVELOPMENT.md) |
| Learn from previous failures and known gaps | [Problems and lessons](PROBLEM.md) |

Start locally with Python 3.12:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-pipeline.txt
cp .env.example .env
# Fill in local settings privately.
docker compose up -d db
python -m src.app --local-compose
```

Open [localhost:8050](http://localhost:8050). Keep `.env` files, raw datasets, model weights, answer keys and UVA returns out of Git. Never edit a frozen experiment to tidy its filenames.

The profiling entry point is `python -m src.datasets.pipeline --scope catalog --target hosted`. Use `--scope reviewed --offline` only for cached reviewed-file checks. Dataset membership comes from the retained discovery catalog; `config/dataset_bundle.json` holds the selection policy and optional reviewed source overrides.

Configuration lives in `config/`, implementation in `src/`, UVA scripts in `scripts/hpc/`, and checks in `tests/`. Generated reports and private experiment artifacts live in ignored `data/processed/` and `data/raw/`.

Codex assisted with development and documentation. No project code license has been selected. The original measurements and annotations in the study-data release use CC BY 4.0; upstream model, dataset and checker licenses still apply separately.
