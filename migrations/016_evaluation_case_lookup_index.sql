-- Run outside a transaction so ongoing imports can continue during index creation.
-- Equality lookups retain PostgreSQL's collision recheck; no integrity rule changes.
CREATE INDEX CONCURRENTLY IF NOT EXISTS evaluation_case_observations_finalized_item_idx
    ON evaluation_case_observations USING hash (item_id) WHERE finalized;
