"""Regression: secrets masking and log redaction."""

from __future__ import annotations

import logging
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-32-characters-min!")

from app.core.config import Settings
from app.core.logging_utils import RedactingFilter
from app.core.secrets import mask_url_credentials, redact_mapping, redact_text


def test_mask_database_url_password() -> None:
    url = "postgresql+asyncpg://dac_api:SuperSecret@127.0.0.1:5432/dac"
    masked = mask_url_credentials(url)
    assert "SuperSecret" not in masked
    assert "dac_api" in masked
    assert "[REDACTED]" in masked


def test_redact_bearer_and_password_assignment() -> None:
    raw = "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.aa.bb password=hunter2"
    out = redact_text(raw)
    assert "hunter2" not in out
    assert "eyJhbGciOiJIUzI1NiJ9" not in out
    assert "[REDACTED]" in out


def test_redact_mapping_nested() -> None:
    data = {
        "user": "a",
        "password": "x",
        "nested": {"access_token": "tok", "ok": 1},
        "database_url": "redis://:secret@localhost:6379/0",
    }
    out = redact_mapping(data)
    assert out["password"] == "[REDACTED]"
    assert out["nested"]["access_token"] == "[REDACTED]"
    assert "secret" not in out["database_url"]


def test_settings_safe_public_dict_hides_secrets() -> None:
    s = Settings(
        secret_key="unit-test-secret-key-32-characters!",
        database_url="postgresql+asyncpg://u:p@localhost/db",
        redis_url="redis://:rpass@127.0.0.1:6379/0",
    )
    pub = s.safe_public_dict()
    blob = str(pub)
    assert "unit-test-secret" not in blob
    assert ":p@" not in blob
    assert "rpass" not in blob
    assert pub["secret_key"] == "[REDACTED]"


def test_redacting_filter_on_log_record() -> None:
    record = logging.LogRecord(
        name="t",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="token=abc123secret Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.x.y",
        args=(),
        exc_info=None,
    )
    assert RedactingFilter().filter(record) is True
    assert "abc123secret" not in record.msg
    assert "Bearer eyJ" not in record.msg
