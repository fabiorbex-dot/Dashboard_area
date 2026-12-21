"""File naming that encodes data maturity (proxy / ufficiale / preview)."""

from __future__ import annotations

import re
from datetime import date

from dashboard_engine.provenance.meta import LayerTipo

_SAFE = re.compile(r"^[a-z0-9_]+$")

# Product tokens that must never appear alone without maturity qualifier
_NEED_QUALIFIER = frozenset({"fwi", "ndvi", "ndwi", "nbr", "ndci", "dem", "sar"})


def suggest_layer_id(
    product: str,
    *,
    tipo: LayerTipo,
    place: str | None = None,
    official_source: str | None = None,
) -> str:
    """Build a layer id, e.g. fwi_ufficiale_effis, fire_hotspot_proxy_modis."""
    prod = product.strip().lower().replace("-", "_").replace(" ", "_")
    if prod == "fwi" and tipo != "ufficiale":
        # Never emit bare/proxy "fwi" — use hotspot proxy naming
        prod = "fire_hotspot"
    parts = [prod, tipo]
    if tipo == "ufficiale" and official_source:
        parts.append(official_source.strip().lower().replace(" ", "_"))
    if place:
        parts.append(place.strip().lower().replace(" ", "_"))
    stem = "_".join(p for p in parts if p)
    assert_qualified_layer_stem(stem)
    return stem


def build_layer_filename(
    layer_id: str,
    *,
    ref: date,
    ext: str,
    tipo: LayerTipo | None = None,
) -> str:
    """e.g. fire_hotspot_proxy_modis_20261204.tif or preview_ndvi_….png"""
    stem = layer_id.strip().lower()
    assert_qualified_layer_stem(stem)
    if tipo == "preview" and not stem.startswith("preview_"):
        stem = f"preview_{stem}"
    suffix = ext if ext.startswith(".") else f".{ext}"
    if suffix.lower() in {".png", ".jpg", ".jpeg"} and "preview" not in stem:
        stem = f"preview_{stem}"
    return f"{stem}_{ref.strftime('%Y%m%d')}{suffix.lower()}"


def assert_qualified_layer_stem(stem: str) -> None:
    s = stem.strip().lower()
    if not _SAFE.match(s):
        raise ValueError(f"layer stem non valido: {stem}")
    if s == "fwi" or s.startswith("fwi.") or s in {"fwi_tif", "fwi_tiff"}:
        raise ValueError("vietato nome file/layer 'fwi' senza qualificatore")
    parts = set(s.split("_"))
    # bare product as whole stem
    if s in _NEED_QUALIFIER:
        raise ValueError(f"'{s}' richiede qualificatore proxy|ufficiale|preview nel nome")
    for prod in _NEED_QUALIFIER:
        if prod in parts and not parts.intersection({"proxy", "ufficiale", "preview"}):
            raise ValueError(
                f"'{prod}' richiede qualificatore proxy|ufficiale|preview nel nome"
            )
    if "fwi" in parts and not parts.intersection({"proxy", "ufficiale"}):
        raise ValueError("nome con fwi deve includere ufficiale o proxy")
