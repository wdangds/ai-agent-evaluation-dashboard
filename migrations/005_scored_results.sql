CREATE TABLE IF NOT EXISTS evaluation_result_migrations (
    version TEXT PRIMARY KEY,
    sha256 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS evaluation_samples (
    freeze_id TEXT PRIMARY KEY,
    definition JSON NOT NULL
);
CREATE TABLE IF NOT EXISTS evaluation_collections (
    collection_id TEXT PRIMARY KEY,
    freeze_id TEXT NOT NULL REFERENCES evaluation_samples(freeze_id),
    cohort_id TEXT NOT NULL,
    imported_at TEXT NOT NULL,
    complete BOOLEAN NOT NULL,
    captured_cases INTEGER NOT NULL,
    report JSON NOT NULL
);
CREATE TABLE IF NOT EXISTS evaluation_model_results (
    collection_id TEXT NOT NULL REFERENCES evaluation_collections(collection_id),
    model_key TEXT NOT NULL,
    model_id TEXT NOT NULL,
    revision TEXT NOT NULL,
    execution_id TEXT NOT NULL,
    summary JSON NOT NULL,
    PRIMARY KEY (collection_id, model_key)
);
CREATE TABLE IF NOT EXISTS evaluation_case_results (
    collection_id TEXT NOT NULL,
    model_key TEXT NOT NULL,
    item_id TEXT NOT NULL,
    category TEXT NOT NULL,
    state TEXT NOT NULL,
    assessment JSON NOT NULL,
    PRIMARY KEY (collection_id, model_key, item_id),
    FOREIGN KEY (collection_id, model_key) REFERENCES evaluation_model_results(collection_id, model_key)
);
