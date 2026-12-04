CREATE TABLE IF NOT EXISTS discovery_catalog_migrations (
    version TEXT PRIMARY KEY,
    sha256 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS discovery_catalog_runs (
    run_id TEXT PRIMARY KEY,
    observed_at TEXT NOT NULL,
    status TEXT NOT NULL,
    report JSON NOT NULL
);
CREATE TABLE IF NOT EXISTS discovery_catalog_entries (
    run_id TEXT NOT NULL REFERENCES discovery_catalog_runs(run_id),
    entry_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    repository TEXT NOT NULL,
    revision TEXT NOT NULL,
    record JSON NOT NULL,
    PRIMARY KEY (run_id, entry_id)
);
CREATE INDEX IF NOT EXISTS discovery_catalog_version_idx
    ON discovery_catalog_entries (kind, repository, revision);
