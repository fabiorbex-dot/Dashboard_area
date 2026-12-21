"""Probe PC mosaic register for Puglia province coverage."""
from __future__ import annotations

import asyncio
import json
import os

os.environ.setdefault("SECRET_KEY", "local-dev-secret-key-32-characters!!")
os.environ["USE_LIVE_CONNECTORS"] = "true"

from app.core.config import get_settings
from app.core.http_client import safe_get_bytes, safe_post_json
from dashboard_engine.aoi_geom import approx_area_km2, bbox
from dashboard_engine.connectors.istat import resolve_istat_aoi
from dashboard_engine.connectors.stac import recent_datetime_range, stac_search

get_settings.cache_clear()


async def probe(code: str) -> dict:
    a = await resolve_istat_aoi(code)
    ring = a["ring"]
    rings = a.get("rings") or [ring]
    bb = bbox(ring, pad_deg=0.0)
    feats = await stac_search(
        collections=["sentinel-2-l2a"],
        bbox=bb,
        limit=24,
        datetime_range=recent_datetime_range(days=30),
        query={"eo:cloud_cover": {"lt": 60}},
    )
    mgrs = set()
    for f in feats:
        fid = str(f.get("id") or "")
        for p in fid.split("_"):
            if p.startswith("T") and len(p) == 6:
                mgrs.add(p)
    settings = get_settings()
    payload = {
        "collections": ["sentinel-2-l2a"],
        "bbox": bb,
        "datetime": recent_datetime_range(days=45),
        "query": {"eo:cloud_cover": {"lt": 40}},
    }
    reg = await safe_post_json(
        "https://planetarycomputer.microsoft.com/api/data/v1/mosaic/register",
        payload,
        timeout=settings.connector_timeout_seconds,
    )
    searchid = (reg or {}).get("searchid") if isinstance(reg, dict) else None
    # sample one mosaic tile near center
    ok_tile = False
    if searchid:
        clon = (bb[0] + bb[2]) / 2
        clat = (bb[1] + bb[3]) / 2
        # rough z=10 tile
        import math

        z = 10
        n = 2**z
        x = int((clon + 180) / 360 * n)
        lat_rad = math.radians(clat)
        y = int((1 - math.log(math.tan(lat_rad) + 1 / math.cos(lat_rad)) / math.pi) / 2 * n)
        # Path is /mosaic/{searchid}/tiles/... (not /mosaic/tiles/{searchid}/...).
        url = (
            f"https://planetarycomputer.microsoft.com/api/data/v1/mosaic/{searchid}/"
            f"tiles/WebMercatorQuad/{z}/{x}/{y}@1x"
            f"?assets=B02&asset_as_band=true"
            f"&expression=%28B08-B04%29/%28B08%2BB04-2000%29"
            f"&rescale=0%2C0.9&colormap_name=rdylgn"
        )
        try:
            blob = await safe_get_bytes(url, timeout=60, max_bytes=2_000_000)
            # PC mosaic may return PNG or JPEG depending on render params.
            ok_tile = blob[:8] == b"\x89PNG\r\n\x1a\n" or blob[:3] == b"\xff\xd8\xff"
        except Exception as exc:
            ok_tile = f"err:{type(exc).__name__}"
    return {
        "code": code,
        "name": a["name"],
        "area_km2": round(sum(approx_area_km2(r) for r in rings), 0),
        "span_deg": round(max(bb[2] - bb[0], bb[3] - bb[1]), 2),
        "stac_n": len(feats),
        "mgrs_tiles": sorted(mgrs),
        "searchid": searchid,
        "mosaic_tile_ok": ok_tile,
    }


async def main() -> None:
    for c in ["075052", "75", "272", "71"]:
        try:
            print(json.dumps(await probe(c), ensure_ascii=False))
        except Exception as e:
            print(json.dumps({"code": c, "error": type(e).__name__, "detail": str(e)}))


if __name__ == "__main__":
    asyncio.run(main())
