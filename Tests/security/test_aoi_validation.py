"""AOI validation fail-closed tests."""

from __future__ import annotations

import os

import pytest
from pydantic import ValidationError

os.environ.setdefault("SECRET_KEY", "test-secret-key-32-characters-min!")

from app.schemas.aoi import AOIRequest


def test_istat_ok() -> None:
    aoi = AOIRequest(kind="istat", istat_code="075052")
    assert aoi.istat_code == "075052"


def test_istat_province_code_ok() -> None:
    aoi = AOIRequest(kind="istat", istat_code="75")
    assert aoi.istat_code == "75"


def test_open_ring_rejected() -> None:
    with pytest.raises(ValidationError):
        AOIRequest(
            kind="polygon",
            polygon={"coordinates": [[18.0, 40.0], [18.1, 40.0], [18.1, 40.1], [18.0, 40.1]]},
        )


def test_closed_small_polygon_ok() -> None:
    ring = [[18.0, 40.0], [18.1, 40.0], [18.1, 40.1], [18.0, 40.1], [18.0, 40.0]]
    aoi = AOIRequest(kind="polygon", polygon={"coordinates": ring})
    assert aoi.kind == "polygon"
