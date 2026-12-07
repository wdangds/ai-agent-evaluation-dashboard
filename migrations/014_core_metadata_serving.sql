-- Metadata needed by the serving projection; 013 remains immutable.
ALTER TABLE core.versions ADD COLUMN IF NOT EXISTS source_modified_at text;
ALTER TABLE core.model_versions ADD COLUMN IF NOT EXISTS review_sha256 text;
ALTER TABLE core.dataset_reviews ADD COLUMN IF NOT EXISTS purpose text;
ALTER TABLE core.dataset_reviews ADD COLUMN IF NOT EXISTS use_case text;
ALTER TABLE core.dataset_reviews ADD COLUMN IF NOT EXISTS reference_notes text;

CREATE TABLE IF NOT EXISTS core.dataset_sizes (
    version_id text NOT NULL REFERENCES core.versions,
    size_category text NOT NULL,
    PRIMARY KEY (version_id, size_category)
);
CREATE TABLE IF NOT EXISTS core.model_parents (
    version_id text NOT NULL REFERENCES core.versions,
    parent_repository text NOT NULL,
    PRIMARY KEY (version_id, parent_repository)
);
CREATE TABLE IF NOT EXISTS core.catalog_state (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    revision text NOT NULL,
    published_at timestamptz NOT NULL DEFAULT now()
);

CREATE OR REPLACE FUNCTION core.sync_metadata_details(identifier text, payload jsonb)
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    UPDATE core.versions SET source_modified_at = payload->>'source_modified_at'
        WHERE version_id = identifier;
    DELETE FROM core.dataset_sizes WHERE version_id = identifier;
    INSERT INTO core.dataset_sizes
        SELECT identifier, core.text_values(payload->'size_categories_reported') ON CONFLICT DO NOTHING;
    DELETE FROM core.model_parents WHERE version_id = identifier;
    INSERT INTO core.model_parents
        SELECT identifier, core.text_values(payload->'declared_parents') ON CONFLICT DO NOTHING;
END $$;

CREATE OR REPLACE FUNCTION core.metadata_details_insert() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF (SELECT metadata_run_id FROM core.versions WHERE version_id = NEW.entry_id) = NEW.run_id THEN
        PERFORM core.sync_metadata_details(NEW.entry_id, NEW.record::jsonb);
    END IF;
    RETURN NEW;
END $$;
-- PostgreSQL invokes same-event triggers alphabetically, after the base upsert.
DROP TRIGGER IF EXISTS normalize_catalog_metadata_details ON public.discovery_catalog_entries;
CREATE TRIGGER normalize_catalog_metadata_details AFTER INSERT ON public.discovery_catalog_entries
    FOR EACH ROW EXECUTE FUNCTION core.metadata_details_insert();

ALTER TABLE core.dataset_sizes ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.model_parents ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.catalog_state ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON SCHEMA core FROM PUBLIC;
