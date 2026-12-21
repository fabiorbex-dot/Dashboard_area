"""Mandatory provenance schema for every data layer."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

LayerTipo = Literal["proxy", "ufficiale", "preview"]

# Never label these as FWI unless fonte is EFFIS/CEMS official product
_FORBIDDEN_FWI_STEMS = frozenset({"fwi", "fwi.tif", "fwi.tiff", "fwi.png"})


class LayerMeta(BaseModel):
    """Sidecar / embedded provenance — required next to every layer artifact."""

    layer: str = Field(min_length=3, max_length=120)
    tipo: LayerTipo
    fonte: str = Field(min_length=2, max_length=240)
    data_riferimento: date
    crs: str = Field(min_length=3, max_length=64)
    unita: str = Field(min_length=1, max_length=64)
    note: str | None = Field(default=None, max_length=500)

    @field_validator("layer")
    @classmethod
    def layer_id_rules(cls, value: str) -> str:
        stem = value.strip().lower().replace(" ", "_")
        if not stem:
            raise ValueError("layer id empty")
        if stem in _FORBIDDEN_FWI_STEMS or stem.startswith("fwi.") or stem == "fwi":
            raise ValueError(
                "non chiamare un layer solo 'fwi': usa fwi_ufficiale_effis_* "
                "o un nome indice_proxy_* / fire_hotspot_proxy_*"
            )
        if "fwi" in stem and "ufficiale" not in stem and "proxy" not in stem:
            raise ValueError("nome con 'fwi' deve contenere 'ufficiale' o 'proxy'")
        return stem

    @field_validator("crs")
    @classmethod
    def crs_looks_ok(cls, value: str) -> str:
        v = value.strip()
        if not v.upper().startswith("EPSG:") and v.upper() != "N/A":
            # Allow N/A only for non-spatial previews explicitly marked preview
            raise ValueError("crs deve essere EPSG:… oppure N/A per preview non georiferite")
        return v

def meta_to_dict(meta: LayerMeta) -> dict[str, Any]:
    data = meta.model_dump(mode="json")
    return data


def maturity_badge(tipo: LayerTipo | str) -> str:
    """UI/PDF label — screening proxy/preview vs official."""
    t = str(tipo).lower()
    if t == "ufficiale":
        return "Dato ufficiale"
    if t == "preview":
        return "Screening (preview)"
    return "Screening (proxy)"


def catalog_context_layers(*, ref_date: date, live: bool) -> list[LayerMeta]:
    """Declare provenance for connector-derived screening context (no GeoTIFF yet)."""
    fonte_eo = "Planetary Computer Sentinel-2 L2A preview PNG"
    comune = {
        "data_riferimento": ref_date,
        "crs": "EPSG:4326",
    }
    layers = [
        LayerMeta(
            layer="ndvi_proxy_s2_preview",
            tipo="preview",
            fonte=fonte_eo,
            unita="adimensionale",
            note=(
                "Monitoraggio NDVI/dNDVI/z-score/VCI da preview ≤256px; "
                "non CLMS NDVI ufficiale (serve CDSE auth)"
            ),
            **comune,
        ),
        LayerMeta(
            layer="ndwi_proxy_s2_preview",
            tipo="preview",
            fonte=fonte_eo,
            unita="adimensionale",
            **comune,
        ),
        LayerMeta(
            layer="nbr_proxy_s2_preview",
            tipo="preview",
            fonte=fonte_eo,
            unita="adimensionale",
            **comune,
        ),
        LayerMeta(
            layer="dem_proxy_cop30_preview",
            tipo="preview",
            fonte="Planetary Computer COP DEM GLO-30 preview PNG",
            unita="m",
            note="Idrologia screening su griglia preview; non Tinitaly ufficiale",
            **comune,
        ),
        LayerMeta(
            layer="meteo_open_meteo",
            tipo="proxy",
            fonte="Open-Meteo forecast/archive/marine",
            unita="misto",
            crs="EPSG:4326",
            data_riferimento=ref_date,
            note="Serie puntuale lon/lat AOI",
        ),
    ]
    if not live:
        for layer in layers:
            layer.note = ((layer.note or "") + " | offline fallback").strip(" |")
    return layers
