CREATE TABLE IF NOT EXISTS dataset_profile_migrations (
    version TEXT PRIMARY KEY,
    sha256 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dataset_profile_runs (
    run_id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    report JSON NOT NULL
);
CREATE TABLE IF NOT EXISTS dataset_profile_versions (
    profile_id TEXT PRIMARY KEY,
    canonical_id TEXT NOT NULL,
    unit_key TEXT NOT NULL,
    profile JSON NOT NULL
);
CREATE TABLE IF NOT EXISTS dataset_profile_run_units (
    run_id TEXT REFERENCES dataset_profile_runs(run_id),
    unit_key TEXT NOT NULL,
    profile_id TEXT NOT NULL REFERENCES dataset_profile_versions(profile_id),
    PRIMARY KEY (run_id, unit_key)
);
