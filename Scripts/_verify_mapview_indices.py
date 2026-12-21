"""Verify MapView index → PC tile imagery is distinct per layer."""

from __future__ import annotations

import asyncio
import hashlib
import math
import os
from urllib.parse import quote

import httpx

os.environ.setdefault("SECRET_KEY", "local-dev-secret-key-32-characters!!")

BASE = "http://127.0.0.1:8000/api/v1"
NAV = {
    "ndvi": "ndvi",
    "cdi": "ndvi",
    "panoramica": "ndvi",
    "chl": "ndvi",
    "runoff": "ndwi",
    "nbr": "nbr",
    "fire": "nbr",
    "coast": "mndwi",
    "egms": None,
}


def pc_url(spec: dict) -> str:
    expr = quote(spec.get("expression") or "", safe="")
    rescale = spec.get("rescale") or "0,1"
    cmap = quote(spec.get("colormap_name") or "viridis", safe="")
    render = (
        f"assets=B02&asset_as_band=true&expression={expr}"
        f"&rescale={rescale}&colormap_name={cmap}&format=png"
    )
    sid = spec.get("mosaic_search_id")
    if sid:
        return (
            "https://planetarycomputer.microsoft.com/api/data/v1/mosaic/"
            f"{quote(str(sid), safe='')}/tiles/WebMercatorQuad/{{z}}/{{x}}/{{y}}@1x?{render}"
        )
    item = quote(str(spec.get("item_id") or ""), safe="")
    coll = quote(str(spec.get("collection") or "sentinel-2-l2a"), safe="")
    return (
        "https://planetarycomputer.microsoft.com/api/data/v1/item/tiles/"
        f"WebMercatorQuad/{{z}}/{{x}}/{{y}}@1x?collection={coll}&item={item}&{render}"
    )


async def main() -> None:
    async with httpx.AsyncClient(timeout=120) as c:
        login = await c.post(
            f"{BASE}/auth/login",
            json={
                "email": "admin@example.local",
                "password": "local-dev-admin-password-32chars!",
            },
        )
        login.raise_for_status()
        token = login.json()["access_token"]
        h = {"Authorization": f"Bearer {token}"}
        created = await c.post(
            f"{BASE}/analysis/jobs",
            headers=h,
            json={"kind": "istat", "istat_code": "075052"},
        )
        created.raise_for_status()
        job_id = created.json()["job_id"]
        print("job", job_id)
        body = None
        for _ in range(120):
            r = await c.get(f"{BASE}/analysis/jobs/{job_id}", headers=h)
            body = r.json()
            if body["status"] in ("completed", "failed"):
                break
            await asyncio.sleep(2)
        assert body is not None
        print("status", body["status"])
        if body["status"] != "completed":
            raise SystemExit(body.get("error") or "job failed")
        ctx = (body.get("result") or {}).get("context_summary") or {}
        layers = ctx.get("map_layers") or {}
        for k in ("ndvi", "ndwi", "nbr", "mndwi"):
            spec = layers.get(k) or {}
            print(
                k,
                "label=",
                spec.get("label"),
                "mosaic=",
                bool(spec.get("mosaic_search_id")),
                "expr=",
                spec.get("expression"),
                "cmap=",
                spec.get("colormap_name"),
            )
        for nav, key in NAV.items():
            if key is None:
                print(f"nav {nav} -> no overlay OK")
                continue
            assert key in layers, f"missing layer {key} for nav {nav}"
            print(f"nav {nav} -> {key} ({(layers[key] or {}).get('label')})")

        bb = layers["ndvi"]["bbox"]
        clon = (bb[0] + bb[2]) / 2
        clat = (bb[1] + bb[3]) / 2
        z = 11
        n = 2**z
        x = int((clon + 180) / 360 * n)
        lat_rad = math.radians(clat)
        y = int(
            (1 - math.log(math.tan(lat_rad) + 1 / math.cos(lat_rad)) / math.pi) / 2 * n
        )
        hashes: dict[str, str] = {}
        for key in ("ndvi", "ndwi", "nbr", "mndwi"):
            tmpl = pc_url(layers[key])
            url = tmpl.replace("{z}", str(z)).replace("{x}", str(x)).replace("{y}", str(y))
            assert quote(layers[key]["expression"], safe="") in url
            r = await c.get(url, timeout=90)
            print(key, "HTTP", r.status_code, "len", len(r.content))
            r.raise_for_status()
            hashes[key] = hashlib.sha256(r.content).hexdigest()[:16]
        print("hashes", hashes)
        assert len(set(hashes.values())) == 4, "tiles must differ by index"
        print("PASS mapview index→distinct imagery")


if __name__ == "__main__":
    asyncio.run(main())
