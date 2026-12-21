"""AOI validation schemas — fail closed on oversized / invalid geometries."""

from __future__ import annotations

import math
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.config import get_settings
from dashboard_engine.modules import ALL_MODULES

LngLat = Annotated[list[float], Field(min_length=2, max_length=2)]


class PolygonRing(BaseModel):
    coordinates: list[LngLat] = Field(min_length=4)

    @field_validator("coordinates")
    @classmethod
    def closed_ring(cls, coords: list[list[float]]) -> list[list[float]]:
        if coords[0] != coords[-1]:
            raise ValueError("polygon ring must be closed (first == last)")
        for lon, lat in coords:
            if not (-180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0):
                raise ValueError("coordinates out of WGS84 bounds")
        return coords


class AOIRequest(BaseModel):
    """Area of interest: ISTAT code or explicit polygon."""

    kind: Literal["istat", "polygon"]
    istat_code: str | None = Field(default=None, pattern=r"^\d{2,8}$")
    polygon: PolygonRing | None = None
    label: str | None = Field(default=None, max_length=200)
    # Optional stored objects (tenant uploads / reference) — path-constrained
    egms_object_key: str | None = Field(
        default=None,
        max_length=512,
        pattern=r"^tenants/[A-Za-z0-9._-]+/uploads/[A-Za-z0-9._-]+\.(csv|txt)$",
    )
    tinitaly_object_key: str | None = Field(
        default=None,
        max_length=512,
        pattern=r"^tenants/[A-Za-z0-9._-]+/uploads/[A-Za-z0-9._-]+\.(tif|tiff|asc|txt)$",
    )
    modules: list[str] | None = Field(default=None, max_length=32)

    @field_validator("modules")
    @classmethod
    def modules_known(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        allowed = set(ALL_MODULES)
        cleaned = []
        for m in value:
            key = str(m).strip().lower()
            if key in allowed and key not in cleaned:
                cleaned.append(key)
        return cleaned or None

    @model_validator(mode="after")
    def shape_consistent(self) -> AOIRequest:
        settings = get_settings()
        if self.kind == "istat":
            if not self.istat_code:
                raise ValueError("istat_code required")
            if self.polygon is not None:
                raise ValueError("polygon not allowed for istat AOI")
        else:
            if self.polygon is None:
                raise ValueError("polygon required")
            n = len(self.polygon.coordinates)
            if n > settings.max_aoi_vertices:
                raise ValueError("too many vertices")
            area = _approx_area_km2(self.polygon.coordinates)
            if area <= 0:
                raise ValueError("degenerate polygon")
            if area > settings.max_aoi_area_km2:
                raise ValueError("AOI area exceeds limit")
        return self


def _approx_area_km2(ring: list[list[float]]) -> float:
    """Shoelace on equirectangular projection — validation only, not cadastral."""
    if len(ring) < 4:
        return 0.0
    lat0 = sum(p[1] for p in ring[:-1]) / (len(ring) - 1)
    k = 111.32
    ky = 110.54
    cl0 = math.cos(math.radians(lat0))
    area = 0.0
    for i in range(len(ring) - 1):
        x0, y0 = ring[i][0] * k * cl0, ring[i][1] * ky
        x1, y1 = ring[i + 1][0] * k * cl0, ring[i + 1][1] * ky
        area += x0 * y1 - x1 * y0
    return abs(area) / 2.0
