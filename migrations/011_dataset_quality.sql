CREATE TABLE IF NOT EXISTS dataset_quality_runs (
    run_id TEXT PRIMARY KEY,
    observed_at TEXT NOT NULL,
    report_sha256 TEXT NOT NULL,
    display JSON NOT NULL
);
