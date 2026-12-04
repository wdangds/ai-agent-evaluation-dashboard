"""Hosted URL routing and failure messages must not leak credentials."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

from src.datasets import hosted_database as hosted


def uri(host="aws-0-us-east-1.pooler.supabase.com", port=5432, **query):
    return URL.create(
        "postgresql",
        username="postgres.example",
        password="literal:$()@/secret",
        host=host,
        port=port,
        database="postgres",
        query=query,
    ).render_as_string(hide_password=False)


def test_hosted_url_preserves_credentials_and_ssl_and_requires_session_mode():
    url = hosted.validate_hosted_url(uri(sslmode="verify-full"))
    assert url.password == "literal:$()@/secret"
    assert url.query["sslmode"] == "verify-full"
    assert hosted.provider_for(url) == "supabase"
    assert hosted.validate_hosted_url(uri()).query["sslmode"] == "require"
    with pytest.raises(ValueError, match="Session pooler"):
        hosted.validate_hosted_url(uri(port=6543))
    with pytest.raises(ValueError, match="sslmode"):
        hosted.validate_hosted_url(uri(sslmode="disable"))
    assert (
        hosted.provider_for(
            hosted.validate_hosted_url(uri(host="ep-example.us-east-2.aws.neon.tech"))
        )
        == "neon"
    )


@pytest.mark.parametrize(
    "value",
    [
        uri(host="localhost"),
        "sb_secret_this-is-not-a-db-uri",
        "https://example.supabase.co",
        uri(host="example.supabase.co.attacker.invalid"),
    ],
)
def test_api_keys_and_other_destinations_are_rejected_without_echoing_input(value):
    with pytest.raises(ValueError) as error:
        hosted.validate_hosted_url(value)
    assert "literal:" not in str(error.value)
    assert "sb_secret_" not in str(error.value)


def test_explicit_private_file_and_environment_precedence(monkeypatch, tmp_path):
    path = tmp_path / ".env.hosted"
    path.write_text(f"DATASET_DATABASE_URL='{uri()}'\nDATABASE_URL=must-not-be-used\n")
    monkeypatch.delenv("DATASET_DATABASE_URL", raising=False)
    assert hosted.configured_url(path).password == "literal:$()@/secret"
    monkeypatch.setenv("DATASET_DATABASE_URL", uri(host="ep-env.aws.neon.tech"))
    assert hosted.provider_for(hosted.configured_url(path)) == "neon"


def test_hosted_dashboard_enforces_readonly_per_transaction(monkeypatch):
    # Session startup options alone were ignored by the live Supabase pooler.
    # Keep the driver-level transaction option even if startup options exist.
    monkeypatch.setattr(hosted, "configured_url", lambda path: hosted.validate_hosted_url(uri()))
    engine = create_engine("sqlite://")
    monkeypatch.setattr(hosted, "create_engine", lambda *args, **kwargs: engine)
    readonly = hosted.hosted_engine(read_only=True)
    assert readonly.get_execution_options()["postgresql_readonly"] is True
    assert "postgresql_readonly" not in hosted.hosted_engine().get_execution_options()
    engine.dispose()
