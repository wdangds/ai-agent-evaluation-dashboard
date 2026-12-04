CREATE TABLE IF NOT EXISTS model_pilot_migrations (
    version TEXT PRIMARY KEY,
    sha256 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS model_pilot_bundles (
    bundle_id TEXT PRIMARY KEY,
    imported_at TEXT NOT NULL,
    report JSON NOT NULL
);
CREATE TABLE IF NOT EXISTS model_pilot_versions (
    version_id TEXT PRIMARY KEY,
    model_id TEXT NOT NULL,
    revision TEXT NOT NULL,
    model JSON NOT NULL
);
CREATE TABLE IF NOT EXISTS model_pilot_bundle_models (
    bundle_id TEXT REFERENCES model_pilot_bundles(bundle_id),
    model_key TEXT NOT NULL,
    version_id TEXT NOT NULL REFERENCES model_pilot_versions(version_id),
    evidence JSON NOT NULL,
    PRIMARY KEY (bundle_id, model_key)
);
