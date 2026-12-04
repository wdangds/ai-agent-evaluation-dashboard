"""Host/container URL routing and saved-bundle verification."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

from src.datasets.profile_database import load_and_verify, local_compose_url


def test_local_routing_preserves_credentials_database_and_ssl_options():
    original = URL.create(
        "postgresql+psycopg",
        username="example",
        password="literal:$()@/",
        host="db",
        port=5432,
        database="project",
        query={"sslmode": "prefer"},
    )
    result = local_compose_url(original, "0.0.0.0:5433\n[::]:5433\n")
    assert result.host == "127.0.0.1" and result.port == 5433
    assert result.password == original.password
    assert result.username == original.username and result.database == original.database
    assert result.query == original.query


def test_local_flag_cannot_reroute_a_hosted_configuration():
    url = URL.create("postgresql+psycopg", host="example.invalid")
    with pytest.raises(ValueError, match="local/Docker"):
        local_compose_url(url, "0.0.0.0:5433")


def test_saved_bundle_load_is_verified_and_repeatable():
    engine = create_engine("sqlite://")
    report = {
        "run_id": "saved-bundle",
        "status": "completed_with_findings",
        "units": [
            {
                "profile_id": "content-bound-profile",
                "canonical_id": "synthetic",
                "unit_key": "synthetic",
                "spec": {},
                "metrics": {"valid_rows": 1},
                "input_sha256": "example",
                "gold_sha256": None,
            }
        ],
    }
    first = load_and_verify(engine, report, init_db=True)
    second = load_and_verify(engine, report)
    assert first == second
    assert first["verified_bundle_profiles"] == 1
    assert set(first["stored_totals"].values()) == {1}
