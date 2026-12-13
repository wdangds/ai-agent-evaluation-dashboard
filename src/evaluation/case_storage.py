"""Lossless case payloads stored once, with compact collection/model membership.

The codec removes repeated JSON keys, not fields. SHA-256 identities still cover
all original assessment fields. Reports and model summaries remain unchanged.
"""

import json
import zlib

from sqlalchemy import inspect, text

from src.config import PROJECT_ROOT
from src.evaluation.checkpoints import OUTCOMES
from src.evaluation.execution_bundle import digest, sha256

LOCK = 391500724771
PAGE_SIZE = 5000
MIGRATION = PROJECT_ROOT / "migrations/015_compact_evaluation_cases.sql"
LOOKUP_MIGRATION = PROJECT_ROOT / "migrations/016_evaluation_case_lookup_index.sql"
TABLES = ("evaluation_case_observations", "evaluation_case_memberships")
# Frozen dictionary for codec version 1; future fields go in extras.
# Changing this dictionary requires a new codec version. The mask preserves absent vs null.
FIELDS = (
    "model_key",
    "item_id",
    "category",
    "state",
    "attempt_count",
    "error_type",
    "first_generation_in_process",
    "generation_seconds",
    "input_tokens",
    "output_tokens",
    "parseable",
    "passed",
    "peak_cuda_allocated_bytes",
    "peak_cuda_reserved_bytes",
    "output_sha256",
    "record_sha256",
)


def initialize_lookup(engine):
    """Add the bounded equality index without blocking concurrent case writers."""
    if engine.dialect.name != "postgresql":
        return
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        if not active(connection):
            return
        expected = sha256(LOOKUP_MIGRATION)
        previous = connection.scalar(
            text("SELECT sha256 FROM evaluation_result_migrations WHERE version='016'")
        )
        if previous is not None and previous != expected:
            raise ValueError("Applied case lookup migration checksum changed")
        connection.exec_driver_sql("SET statement_timeout=120000")
        try:
            connection.exec_driver_sql(LOOKUP_MIGRATION.read_text())
            valid = connection.scalar(
                text(
                    "SELECT indisvalid FROM pg_index WHERE indexrelid="
                    "to_regclass('evaluation_case_observations_finalized_item_idx')"
                )
            )
            if not valid:
                raise ValueError("Case lookup index creation is incomplete")
            connection.execute(
                text(
                    "INSERT INTO evaluation_result_migrations(version,sha256) VALUES('016',:sha) "
                    "ON CONFLICT(version) DO NOTHING"
                ),
                {"sha": expected},
            )
        finally:
            connection.exec_driver_sql("SET statement_timeout=30000")


def encode(row):
    mask = sum(1 << i for i, key in enumerate(FIELDS) if key in row)
    values = [row[key] for key in FIELDS if key in row]
    extras = {key: value for key, value in row.items() if key not in FIELDS}
    raw = json.dumps([mask, values, extras], sort_keys=True, separators=(",", ":"), allow_nan=False)
    return b"J1" + zlib.compress(raw.encode(), 9)


def decode(payload):
    payload = bytes(payload)
    if payload[:2] != b"J1":
        raise ValueError("Unsupported case payload codec")
    mask, values, extras = json.loads(zlib.decompress(payload[2:]))
    keys = [key for i, key in enumerate(FIELDS) if mask & (1 << i)]
    if mask >> len(FIELDS) or len(keys) != len(values) or set(extras) & set(FIELDS):
        raise ValueError("Invalid case payload")
    return {**dict(zip(keys, values, strict=True)), **extras}


def active(connection):
    return connection.dialect.name == "postgresql" and connection.scalar(
        text("SELECT sha256 FROM evaluation_result_migrations WHERE version='015'")
    ) == sha256(MIGRATION)


def stage(connection):
    for statement in MIGRATION.read_text().split(";"):
        if statement.strip():
            connection.exec_driver_sql(statement)


def finish(connection):
    if connection.scalar(text("SELECT count(*) FROM evaluation_case_results")):
        raise ValueError("Legacy cases remain; compaction is not complete")
    connection.exec_driver_sql("DROP TABLE evaluation_case_results")
    connection.execute(
        text("INSERT INTO evaluation_result_migrations(version,sha256) VALUES ('015',:sha)"),
        {"sha": sha256(MIGRATION)},
    )


def initialize_empty(connection):
    if active(connection):
        return
    if not connection.scalar(text("SELECT count(*) FROM evaluation_case_results")):
        stage(connection)
        finish(connection)


def model_ids(connection, collection_id):
    return dict(
        connection.execute(
            text(
                "SELECT model_key,result_id FROM evaluation_model_results WHERE collection_id=:id"
            ),
            {"id": collection_id},
        ).all()
    )


def page_payload(page, ids):
    packed = []
    for row in page:
        payload = encode(row)
        identity = digest(row)
        if digest(decode(payload)) != identity:
            raise ValueError("Case codec did not preserve the original assessment")
        packed.append(
            {
                "result_id": ids[row["model_key"]],
                "item_id": row["item_id"],
                "finalized": row["state"] in OUTCOMES,
                "sha": identity,
                "payload": payload.hex(),
            }
        )
    return json.dumps(packed, allow_nan=False)


INCOMING = """jsonb_to_recordset(CAST(:page AS jsonb)) AS incoming(
    result_id integer,item_id text,finalized boolean,sha text,payload text)"""


def write_page(connection, payload):
    # Compare small hashes in PostgreSQL, never download historical case JSON.
    conflict = connection.scalar(
        text(f"""
        SELECT 1 FROM {INCOMING}
        JOIN evaluation_model_results present ON present.result_id=incoming.result_id
        JOIN evaluation_model_results prior ON prior.execution_id=present.execution_id
            AND prior.model_key=present.model_key
        JOIN evaluation_case_memberships links ON links.result_id=prior.result_id
        JOIN evaluation_case_observations old ON old.observation_id=links.observation_id
        WHERE old.item_id=incoming.item_id AND old.finalized AND incoming.finalized
            AND old.assessment_sha256<>decode(incoming.sha,'hex') LIMIT 1
    """),
        {"page": payload},
    )
    if conflict:
        raise ValueError("A finalized output changed within the same model execution")
    connection.execute(
        text(f"""
        INSERT INTO evaluation_case_observations(assessment_sha256,item_id,finalized,payload)
        SELECT DISTINCT decode(sha,'hex'),item_id,finalized,decode(payload,'hex') FROM {INCOMING}
        ON CONFLICT (assessment_sha256) DO NOTHING
    """),
        {"page": payload},
    )
    # Different zlib implementations may encode the same assessment differently.
    # Download only exceptional byte mismatches and verify their full decoded hash.
    variants = connection.execute(
        text(f"""
        SELECT observed.assessment_sha256,observed.payload FROM {INCOMING}
        JOIN evaluation_case_observations observed ON observed.assessment_sha256=decode(incoming.sha,'hex')
        WHERE observed.payload<>decode(incoming.payload,'hex')
    """),
        {"page": payload},
    ).all()
    for sha, saved in variants:
        if digest(decode(saved)) != bytes(sha).hex():
            raise ValueError("Stored case payload does not match its assessment identity")
    connection.execute(
        text(f"""
        INSERT INTO evaluation_case_memberships(result_id,observation_id)
        SELECT incoming.result_id,observed.observation_id FROM {INCOMING}
        JOIN evaluation_case_observations observed ON observed.assessment_sha256=decode(incoming.sha,'hex')
        ON CONFLICT DO NOTHING
    """),
        {"page": payload},
    )
    matched = connection.scalar(
        text(f"""
        SELECT count(*) FROM {INCOMING}
        JOIN evaluation_case_observations observed ON observed.assessment_sha256=decode(incoming.sha,'hex')
            AND observed.item_id=incoming.item_id AND observed.finalized=incoming.finalized
        JOIN evaluation_case_memberships links ON links.result_id=incoming.result_id
            AND links.observation_id=observed.observation_id
    """),
        {"page": payload},
    )
    if matched != len(json.loads(payload)):
        raise ValueError("Stored case memberships disagree with the scored collection")


def count_cases(connection, collection_id=None):
    return connection.scalar(
        text(
            "SELECT count(*) FROM evaluation_case_memberships links "
            "JOIN evaluation_model_results m ON m.result_id=links.result_id "
            + ("WHERE m.collection_id=:id" if collection_id else "")
        ),
        {"id": collection_id},
    )


def persist(connection, collection_id, rows):
    ids = model_ids(connection, collection_id)
    for offset in range(0, len(rows), PAGE_SIZE):
        write_page(connection, page_payload(rows[offset : offset + PAGE_SIZE], ids))
    if count_cases(connection, collection_id) != len(rows):
        raise ValueError("Stored cases disagree with the scored collection")


def ensure_ready(connection):
    saved = connection.scalar(
        text("SELECT sha256 FROM evaluation_result_migrations WHERE version='015'")
    )
    if saved is not None and saved != sha256(MIGRATION):
        raise ValueError("Applied compact case migration checksum changed")
    names = set(inspect(connection).get_table_names())
    if saved is None and names.intersection(TABLES):
        raise ValueError("Case storage compaction is in progress; resume it before publishing")
    if saved is not None and not set(TABLES) <= names:
        raise ValueError("Compact evaluation case tables are missing")
