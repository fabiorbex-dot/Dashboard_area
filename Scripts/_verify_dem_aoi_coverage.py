"""E2E: DEM hydro layers cover full AOI for all Puglia catalog areas via API jobs."""

from __future__ import annotations

import asyncio
import json
import os

import httpx

os.environ.setdefault("SECRET_KEY", "local-dev-secret-key-32-characters!!")

BASE = "http://127.0.0.1:8000/api/v1"
CODES = [
    ("272", "Bari"),
    ("110", "BAT"),
    ("74", "Brindisi"),
    ("71", "Foggia"),
    ("75", "Lecce"),
    ("73", "Taranto"),
    ("075031", "Gallipoli"),
    ("075035", "Lecce comune"),
    ("075052", "Nardò"),
]


def covers(aoi_bb: list[float], hydro_bb: list[float] | None, tol: float = 0.03) -> bool:
    if not hydro_bb or len(hydro_bb) < 4:
        return False
    return (
        hydro_bb[0] <= aoi_bb[0] + tol
        and hydro_bb[1] <= aoi_bb[1] + tol
        and hydro_bb[2] >= aoi_bb[2] - tol
        and hydro_bb[3] >= aoi_bb[3] - tol
    )


async def run_job(client: httpx.AsyncClient, headers: dict, code: str) -> dict:
    created = await client.post(
        f"{BASE}/analysis/jobs",
        headers=headers,
        json={"kind": "istat", "istat_code": code},
    )
    created.raise_for_status()
    job_id = created.json()["job_id"]
    body = None
    # Provinces @ 1100 px DEM mosaic can take several minutes.
    for _ in range(240):
        r = await client.get(f"{BASE}/analysis/jobs/{job_id}", headers=headers)
        if r.status_code == 401:
            headers.clear()
            headers.update(await _login(client))
            continue
        r.raise_for_status()
        body = r.json()
        if body.get("status") in ("completed", "failed"):
            break
        await asyncio.sleep(3)
    assert body is not None
    if body.get("status") != "completed":
        return {"code": code, "status": body.get("status"), "error": body.get("error")}
    ctx = (body.get("result") or {}).get("context_summary") or {}
    aoi_bb = ctx.get("bbox") or []
    hydro_bb = ctx.get("hydro_bbox")
    if not hydro_bb and ctx.get("hydro_overlay_bounds"):
        b = ctx["hydro_overlay_bounds"]
        # [[south,west],[north,east]] -> [w,s,e,n]
        hydro_bb = [b[0][1], b[0][0], b[1][1], b[1][0]]
    hg = ctx.get("hydro_grid") or {}
    return {
        "code": code,
        "name": (ctx.get("istat") or {}).get("name"),
        "status": "completed",
        "covers_aoi": covers(aoi_bb, hydro_bb),
        "hydro_grid": hg,
        "contours": len(ctx.get("contours") or []),
        "flow_lines": len(ctx.get("flow_lines") or []),
        "dem_pits": len(ctx.get("dem_pits") or []),
        "png": bool(ctx.get("hydro_overlay_png")),
        "twi_max": ctx.get("twi_max"),
        "partial": ctx.get("partial_errors") or [],
    }


async def _login(client: httpx.AsyncClient) -> dict[str, str]:
    login = await client.post(
        f"{BASE}/auth/login",
        json={
            "email": "admin@example.local",
            "password": "local-dev-admin-password-32chars!",
        },
    )
    login.raise_for_status()
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


async def main() -> None:
    codes = CODES
    only = os.environ.get("AOI_CODES", "").strip()
    if only:
        wanted = {c.strip() for c in only.split(",") if c.strip()}
        codes = [(c, n) for c, n in CODES if c in wanted]

    async with httpx.AsyncClient(timeout=600) as client:
        results = []
        for code, name in codes:
            try:
                # Fresh token per AOI (province jobs can outlive JWT TTL).
                headers = await _login(client)
                row = await run_job(client, headers, code)
                row.setdefault("label", name)
                results.append(row)
                print(json.dumps(row, ensure_ascii=False), flush=True)
            except Exception as exc:
                row = {
                    "code": code,
                    "label": name,
                    "status": "error",
                    "error": type(exc).__name__,
                    "detail": str(exc)[:160],
                }
                results.append(row)
                print(json.dumps(row, ensure_ascii=False), flush=True)
        bad = [
            r
            for r in results
            if r.get("status") != "completed"
            or not r.get("covers_aoi")
            or not r.get("png")
            or (r.get("contours", 0) < 1 and r.get("flow_lines", 0) < 1)
        ]
        print(
            json.dumps(
                {"ok": len(results) - len(bad), "fail": len(bad), "total": len(results)},
                ensure_ascii=False,
            ),
            flush=True,
        )
        if bad:
            raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
