"""SSRF allowlist regression tests."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("SECRET_KEY", "test-secret-key-32-characters-min!")

from app.core.ssrf import SSRFError, assert_safe_outbound_url


def test_allows_planetary_computer() -> None:
    url = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
    assert assert_safe_outbound_url(url) == url


def test_allows_open_meteo_archive_and_marine() -> None:
    assert assert_safe_outbound_url(
        "https://archive-api.open-meteo.com/v1/archive?latitude=40"
    ).startswith("https://archive-api.open-meteo.com")
    assert assert_safe_outbound_url(
        "https://marine-api.open-meteo.com/v1/marine?latitude=40"
    ).startswith("https://marine-api.open-meteo.com")


def test_blocks_http() -> None:
    with pytest.raises(SSRFError):
        assert_safe_outbound_url("http://planetarycomputer.microsoft.com/x")


def test_blocks_localhost() -> None:
    with pytest.raises(SSRFError):
        assert_safe_outbound_url("https://localhost/admin")


def test_blocks_raw_ip() -> None:
    with pytest.raises(SSRFError):
        assert_safe_outbound_url("https://169.254.169.254/latest/meta-data")


def test_blocks_unknown_host() -> None:
    with pytest.raises(SSRFError):
        assert_safe_outbound_url("https://evil.example/steal")
