-- The core schema contains relational business data. Public pipeline tables
-- retain immutable source documents, run history and scored evidence.
CREATE SCHEMA IF NOT EXISTS core;

CREATE TABLE IF NOT EXISTS core.schema_migrations (
    version text PRIMARY KEY,
    sha256 text NOT NULL,
    applied_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS core.repositories (
    repository_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind text NOT NULL CHECK (kind IN ('dataset', 'model')),
    repository text NOT NULL,
    UNIQUE (kind, repository)
);
CREATE TABLE IF NOT EXISTS core.versions (
    version_id text PRIMARY KEY,
    repository_id bigint NOT NULL REFERENCES core.repositories,
    revision text NOT NULL CHECK (revision ~ '^[0-9a-f]{40}$'),
    title text,
    description text,
    source_url text,
    access text,
    metadata_run_id text REFERENCES public.discovery_catalog_runs(run_id),
    UNIQUE (repository_id, revision)
);
CREATE TABLE IF NOT EXISTS core.capability_categories (
    category_id text PRIMARY KEY,
    label text NOT NULL,
    description text NOT NULL
);
CREATE TABLE IF NOT EXISTS core.capabilities (
    capability_id text PRIMARY KEY,
    category_id text NOT NULL REFERENCES core.capability_categories,
    label text NOT NULL,
    description text NOT NULL
);
CREATE TABLE IF NOT EXISTS core.dataset_reviews (
    version_id text PRIMARY KEY REFERENCES core.versions,
    decision text NOT NULL,
    mapping_status text NOT NULL CHECK (mapping_status IN ('mapped', 'pending', 'not_applicable')),
    mapping_scope text NOT NULL,
    rationale text NOT NULL,
    summary text,
    limitations text,
    next_step text,
    reviewed_on date NOT NULL,
    review_sha256 text NOT NULL
);
CREATE TABLE IF NOT EXISTS core.dataset_capabilities (
    version_id text NOT NULL REFERENCES core.dataset_reviews,
    capability_id text NOT NULL REFERENCES core.capabilities,
    PRIMARY KEY (version_id, capability_id)
);
CREATE INDEX IF NOT EXISTS dataset_capability_reverse_idx
    ON core.dataset_capabilities (capability_id, version_id);
CREATE TABLE IF NOT EXISTS core.review_sources (
    version_id text NOT NULL REFERENCES core.dataset_reviews,
    source_url text NOT NULL,
    source_sha256 text,
    PRIMARY KEY (version_id, source_url)
);
CREATE TABLE IF NOT EXISTS core.model_families (
    family_id text PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS core.model_versions (
    version_id text PRIMARY KEY REFERENCES core.versions,
    family_id text REFERENCES core.model_families,
    family_mapping_status text,
    parameter_count bigint CHECK (parameter_count > 0),
    parameter_count_source text
);
CREATE TABLE IF NOT EXISTS core.licenses (
    license_id text PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS core.version_licenses (
    version_id text NOT NULL REFERENCES core.versions,
    license_id text NOT NULL REFERENCES core.licenses,
    PRIMARY KEY (version_id, license_id)
);
CREATE TABLE IF NOT EXISTS core.dataset_languages (
    version_id text NOT NULL REFERENCES core.versions,
    language_code text NOT NULL,
    PRIMARY KEY (version_id, language_code)
);
CREATE TABLE IF NOT EXISTS core.dataset_tasks (
    version_id text NOT NULL REFERENCES core.versions,
    task_id text NOT NULL,
    PRIMARY KEY (version_id, task_id)
);
CREATE TABLE IF NOT EXISTS core.dataset_fields (
    version_id text NOT NULL REFERENCES core.versions,
    field_name text NOT NULL,
    PRIMARY KEY (version_id, field_name)
);
CREATE TABLE IF NOT EXISTS core.dataset_splits (
    version_id text NOT NULL REFERENCES core.versions,
    configuration text NOT NULL,
    split text NOT NULL,
    reported_rows bigint CHECK (reported_rows >= 0),
    PRIMARY KEY (version_id, configuration, split)
);
CREATE TABLE IF NOT EXISTS core.profile_sources (
    source_key text PRIMARY KEY,
    repository_id bigint NOT NULL REFERENCES core.repositories
);
CREATE TABLE IF NOT EXISTS core.dataset_profiles (
    observation_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    version_id text NOT NULL REFERENCES core.versions,
    bundle_profile_id text UNIQUE REFERENCES public.dataset_profile_versions(profile_id),
    preview_run_id text,
    unit_key text,
    status text NOT NULL,
    coverage text NOT NULL,
    complete_scan boolean,
    reason text,
    rows_scanned bigint CHECK (rows_scanned >= 0),
    input_tokens_p95 double precision CHECK (input_tokens_p95 >= 0),
    repeated_input_rows bigint CHECK (repeated_input_rows >= 0),
    repetition_denominator bigint CHECK (repetition_denominator >= 0),
    CHECK (repeated_input_rows <= repetition_denominator),
    CHECK ((bundle_profile_id IS NOT NULL AND preview_run_id IS NULL)
        OR (bundle_profile_id IS NULL AND preview_run_id IS NOT NULL)),
    UNIQUE (preview_run_id, version_id),
    FOREIGN KEY (preview_run_id, version_id)
        REFERENCES public.dataset_preview_entries(run_id, entry_id)
);
CREATE INDEX IF NOT EXISTS dataset_profile_version_idx ON core.dataset_profiles (version_id);

-- Scalar values and JSON lists are decoded without splitting names on commas.
CREATE OR REPLACE FUNCTION core.text_values(value jsonb) RETURNS SETOF text
LANGUAGE sql IMMUTABLE AS $$
    SELECT item #>> '{}' FROM jsonb_array_elements(
        CASE jsonb_typeof(value) WHEN 'array' THEN value
        WHEN 'string' THEN jsonb_build_array(value) ELSE '[]'::jsonb END
    ) item WHERE jsonb_typeof(item) = 'string' AND btrim(item #>> '{}') <> ''
$$;

CREATE OR REPLACE FUNCTION core.version_key(entity_kind text, repo text, sha text) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
    SELECT encode(sha256(convert_to(format('{"kind": %s, "repository": %s, "revision": %s}',
        to_json(entity_kind), to_json(repo), to_json(sha)), 'UTF8')), 'hex')
$$;

CREATE OR REPLACE FUNCTION core.upsert_version(
    identifier text, entity_kind text, repo text, sha text, payload jsonb, run text
) RETURNS void LANGUAGE plpgsql AS $$
DECLARE rid bigint; family text; value text;
BEGIN
    INSERT INTO core.repositories(kind, repository) VALUES (entity_kind, repo)
        ON CONFLICT (kind, repository) DO NOTHING;
    SELECT repository_id INTO rid FROM core.repositories
        WHERE kind = entity_kind AND repository = repo;
    INSERT INTO core.versions(version_id, repository_id, revision, title, description,
        source_url, access, metadata_run_id)
    VALUES (identifier, rid, sha, payload->>'title_reported', payload->>'description_reported',
        payload->>'source_url', payload->>'access', run)
    ON CONFLICT (version_id) DO UPDATE SET
        title = EXCLUDED.title, description = EXCLUDED.description,
        source_url = EXCLUDED.source_url, access = EXCLUDED.access,
        metadata_run_id = EXCLUDED.metadata_run_id
    WHERE EXCLUDED.metadata_run_id IS NOT NULL AND
        (versions.metadata_run_id IS NULL OR EXCLUDED.metadata_run_id >= versions.metadata_run_id);
    IF run IS NULL OR (SELECT metadata_run_id FROM core.versions WHERE version_id = identifier)
        IS DISTINCT FROM run THEN RETURN; END IF;
    IF entity_kind = 'model' THEN
        family := nullif(nullif(payload->>'family_group', 'Unreviewed'), '');
        IF family IS NOT NULL THEN
            INSERT INTO core.model_families VALUES (family) ON CONFLICT DO NOTHING;
        END IF;
        INSERT INTO core.model_versions(version_id, family_id, family_mapping_status,
            parameter_count, parameter_count_source)
        VALUES (identifier, family, payload->>'family_mapping_status',
            (payload->>'parameter_count_reported')::bigint, payload->>'parameter_count_source')
        ON CONFLICT (version_id) DO UPDATE SET family_id = EXCLUDED.family_id,
            family_mapping_status = EXCLUDED.family_mapping_status,
            parameter_count = EXCLUDED.parameter_count,
            parameter_count_source = EXCLUDED.parameter_count_source;
    END IF;
    DELETE FROM core.version_licenses WHERE version_id = identifier;
    FOR value IN SELECT DISTINCT core.text_values(coalesce(
        nullif(payload->'license_reported', 'null'::jsonb), payload->'license_evidence'->'license')) LOOP
        INSERT INTO core.licenses VALUES (value) ON CONFLICT DO NOTHING;
        INSERT INTO core.version_licenses VALUES (identifier, value);
    END LOOP;
    IF entity_kind = 'dataset' THEN
        DELETE FROM core.dataset_languages WHERE version_id = identifier;
        INSERT INTO core.dataset_languages SELECT identifier, core.text_values(payload->'languages_reported')
            ON CONFLICT DO NOTHING;
        DELETE FROM core.dataset_tasks WHERE version_id = identifier;
        INSERT INTO core.dataset_tasks SELECT identifier, core.text_values(payload->'tasks_reported')
            ON CONFLICT DO NOTHING;
        DELETE FROM core.dataset_fields WHERE version_id = identifier;
        INSERT INTO core.dataset_fields SELECT identifier, core.text_values(payload->'fields_reported')
            ON CONFLICT DO NOTHING;
        DELETE FROM core.dataset_splits WHERE version_id = identifier;
        INSERT INTO core.dataset_splits SELECT identifier,
            coalesce(item->>'configuration', 'default'), item->>'split', (item->>'rows')::bigint
            FROM jsonb_array_elements(coalesce(nullif(payload->'splits_reported', 'null'::jsonb), '[]'::jsonb)) item
            WHERE item->>'split' IS NOT NULL ON CONFLICT DO NOTHING;
    END IF;
END $$;

CREATE OR REPLACE FUNCTION core.catalog_entry_insert() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF (SELECT status FROM public.discovery_catalog_runs WHERE run_id = NEW.run_id) = 'complete' THEN
        PERFORM core.upsert_version(NEW.entry_id, NEW.kind, NEW.repository, NEW.revision,
            NEW.record::jsonb, NEW.run_id);
    END IF;
    RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS normalize_catalog_entry ON public.discovery_catalog_entries;
CREATE TRIGGER normalize_catalog_entry AFTER INSERT ON public.discovery_catalog_entries
    FOR EACH ROW EXECUTE FUNCTION core.catalog_entry_insert();

CREATE OR REPLACE FUNCTION core.sync_preview(run text, identifier text, repo text, sha text, p jsonb)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE m jsonb := p->'metrics'; full_scope boolean;
BEGIN
    PERFORM core.upsert_version(identifier, 'dataset', repo, sha, p, NULL);
    full_scope := p->>'coverage' IN ('full_manifest_attempt', 'all_rows_all_supported_manifest_files');
    INSERT INTO core.dataset_profiles(version_id, preview_run_id, status,
        coverage, complete_scan, reason, rows_scanned, input_tokens_p95,
        repeated_input_rows, repetition_denominator)
    VALUES (identifier, run, p->>'status', coalesce(p->>'coverage', 'unknown'),
        (p->>'complete_scan')::boolean, p->>'reason',
        (CASE WHEN full_scope THEN m->>'rows_scanned' ELSE m->>'sample_rows' END)::bigint,
        (m->'initial_input_tokens'->>'p95')::double precision,
        (m->>'duplicate_initial_input_rows')::bigint, (m->>'recognized_input_rows')::bigint)
    ON CONFLICT (preview_run_id, version_id) DO NOTHING;
END $$;
CREATE OR REPLACE FUNCTION core.preview_entry_insert() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM core.sync_preview(NEW.run_id, NEW.entry_id, NEW.repository, NEW.revision, NEW.record::jsonb);
    RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS normalize_preview_entry ON public.dataset_preview_entries;
CREATE TRIGGER normalize_preview_entry AFTER INSERT ON public.dataset_preview_entries
    FOR EACH ROW EXECUTE FUNCTION core.preview_entry_insert();

CREATE OR REPLACE FUNCTION core.sync_bundle(profile_key text, unit text, p jsonb)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE m jsonb := p->'metrics'; repo text; identifier text;
BEGIN
    SELECT r.repository INTO repo FROM core.profile_sources s
        JOIN core.repositories r USING (repository_id) WHERE s.source_key = p->'spec'->>'source_key';
    IF repo IS NULL THEN
        RAISE EXCEPTION 'Register the profile source in core.profile_sources before publishing';
    END IF;
    identifier := core.version_key('dataset', repo, p->'spec'->>'revision');
    PERFORM core.upsert_version(identifier, 'dataset', repo, p->'spec'->>'revision', '{}'::jsonb, NULL);
    INSERT INTO core.dataset_profiles(version_id, bundle_profile_id, unit_key, status, coverage,
        complete_scan, rows_scanned, input_tokens_p95, repeated_input_rows, repetition_denominator)
    VALUES (identifier, profile_key, unit, 'profiled', 'selected_whole_file', true,
        (m->>'rows_seen')::bigint, (m->'distributions'->'initial_input_tokens'->>'p95')::double precision,
        (m->>'duplicate_initial_input_rows')::bigint, (m->>'rows_seen')::bigint)
    ON CONFLICT (bundle_profile_id) DO NOTHING;
END $$;
CREATE OR REPLACE FUNCTION core.bundle_profile_insert() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM core.sync_bundle(NEW.profile_id, NEW.unit_key, NEW.profile::jsonb);
    RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS normalize_bundle_profile ON public.dataset_profile_versions;
CREATE TRIGGER normalize_bundle_profile AFTER INSERT ON public.dataset_profile_versions
    FOR EACH ROW EXECUTE FUNCTION core.bundle_profile_insert();

-- A category list is a read view, never a second stored multi-valued column.
CREATE OR REPLACE VIEW core.dataset_categories AS
    SELECT DISTINCT dc.version_id, c.category_id
    FROM core.dataset_capabilities dc JOIN core.capabilities c USING (capability_id);
CREATE OR REPLACE VIEW core.profile_measurements AS
    SELECT observation_id, version_id, status, coverage, complete_scan, reason,
        rows_scanned, input_tokens_p95, repeated_input_rows, repetition_denominator,
        100.0 * repeated_input_rows / nullif(repetition_denominator, 0) AS repeated_input_percent
    FROM core.dataset_profiles;

-- Server-side access only. No grants or browser policies are introduced.
REVOKE ALL ON SCHEMA core FROM PUBLIC;
DO $$ DECLARE t record; BEGIN
    FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'core' LOOP
        EXECUTE format('ALTER TABLE core.%I ENABLE ROW LEVEL SECURITY', t.tablename);
    END LOOP;
END $$;
