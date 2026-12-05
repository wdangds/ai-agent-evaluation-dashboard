CREATE TABLE IF NOT EXISTS dataset_preview_migrations (
    version TEXT PRIMARY KEY,
    sha256 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dataset_preview_runs (
    run_id TEXT PRIMARY KEY,
    observed_at TEXT NOT NULL,
    status TEXT NOT NULL,
    report JSON NOT NULL
);
CREATE TABLE IF NOT EXISTS dataset_preview_entries (
    run_id TEXT NOT NULL REFERENCES dataset_preview_runs(run_id),
    entry_id TEXT NOT NULL,
    repository TEXT NOT NULL,
    revision TEXT NOT NULL,
    record JSON NOT NULL,
    PRIMARY KEY (run_id, entry_id)
);
CREATE INDEX IF NOT EXISTS dataset_preview_version_idx ON dataset_preview_entries (repository, revision);
