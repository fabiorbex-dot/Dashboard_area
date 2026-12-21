"""DEM hydrology screening: priority-flood fill + D8 accumulation + pits.

Adapted from the HTML prototype logic (terr / loadContours / drawTerr).
Screening only — not a certified flood model.
"""

from __future__ import annotations

import base64
import math
import struct
import zlib
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class HydroThresholds:
    pit_depth_m: float = 1.0
    accumulation_cells: float = 200.0
    max_pits: int = 60
    contour_step_m: float = 5.0
    contour_major_m: float = 25.0
    max_contour_segments: int = 12000


def analyze_dem_grid(
    elev: list[float | None],
    *,
    width: int,
    height: int,
    bbox: list[float],
    thresholds: HydroThresholds | None = None,
) -> dict[str, Any]:
    """Return dem_pits and flow stats from a row-major elevation grid (WGS84 bbox)."""
    th = thresholds or HydroThresholds()
    n = width * height
    if len(elev) != n or width < 3 or height < 3:
        return {
            "dem_pits": [],
            "flow_cells": 0,
            "flow_lines": [],
            "contours": [],
            "hydro_overlay_png": None,
            "hydro_overlay_bounds": None,
            "note": "grid too small",
        }

    def _cell(v: float | None) -> float:
        if v is None or (isinstance(v, float) and math.isnan(v)):
            return float("nan")
        return float(v)

    z = [_cell(v) for v in elev]
    # HTML loadContours: Zs = sm(sm(Z)) before terr + isoipse.
    z = _smooth_elev(z, width, height)
    z = _smooth_elev(z, width, height)

    filled = list(z)
    closed = [False] * n
    parent = [-1] * n
    order: list[int] = []

    # Min-heap of (elevation, index) via bisect list
    heap: list[tuple[float, int]] = []

    def push(k: float, i: int) -> None:
        # binary insert
        lo, hi = 0, len(heap)
        while lo < hi:
            mid = (lo + hi) // 2
            if heap[mid][0] <= k:
                lo = mid + 1
            else:
                hi = mid
        heap.insert(lo, (k, i))

    def pop() -> tuple[float, int]:
        return heap.pop(0)

    # Seed borders / nodata edges
    for y in range(height):
        for x in range(width):
            i = y * width + x
            if math.isnan(z[i]):
                continue
            edge = x == 0 or y == 0 or x == width - 1 or y == height - 1
            if edge or _has_nan_neighbor(z, width, height, x, y):
                closed[i] = True
                filled[i] = z[i]
                push(filled[i], i)

    while heap:
        _, i = pop()
        order.append(i)
        x, y = i % width, i // width
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                nx, ny = x + dx, y + dy
                if nx < 0 or ny < 0 or nx >= width or ny >= height:
                    continue
                j = ny * width + nx
                if closed[j] or math.isnan(z[j]):
                    continue
                closed[j] = True
                parent[j] = i
                filled[j] = max(z[j], filled[i])
                push(filled[j], j)

    # D8 accumulation upstream
    acc = [1.0] * n
    for i in reversed(order):
        p = parent[i]
        if p >= 0:
            acc[p] += acc[i]

    # Pit cells: filled - original depth
    pit_mask = [False] * n
    for i in range(n):
        if math.isnan(z[i]):
            continue
        depth = filled[i] - z[i]
        if depth >= th.pit_depth_m and filled[i] > 2:
            pit_mask[i] = True

    pits_raw: list[dict[str, Any]] = []
    seen = [False] * n
    for s0 in range(n):
        if seen[s0] or not pit_mask[s0]:
            continue
        stack = [s0]
        seen[s0] = True
        cells: list[int] = []
        max_depth = 0.0
        best = s0
        max_acc = 0.0
        while stack:
            i = stack.pop()
            cells.append(i)
            d = filled[i] - z[i]
            if d > max_depth:
                max_depth = d
                best = i
            if acc[i] > max_acc:
                max_acc = acc[i]
            x, y = i % width, i // width
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if dx == 0 and dy == 0:
                        continue
                    nx, ny = x + dx, y + dy
                    if nx < 0 or ny < 0 or nx >= width or ny >= height:
                        continue
                    j = ny * width + nx
                    if not seen[j] and pit_mask[j]:
                        seen[j] = True
                        stack.append(j)
        if len(cells) < 2:
            continue
        lon, lat = _cell_lonlat(best, width, height, bbox)
        cell_ha = _cell_area_ha(bbox, width, height)
        pits_raw.append(
            {
                "lon": lon,
                "lat": lat,
                "depth": round(max_depth, 2),
                "ha": round(len(cells) * cell_ha, 3),
                "catchHa": round(max_acc * cell_ha, 3),
                "z": round(z[best], 1) if not math.isnan(z[best]) else None,
                "_cells": cells,
            }
        )

    pits_raw.sort(key=lambda p: p["depth"] * max(p["ha"], 0.001), reverse=True)
    pits_raw = pits_raw[: th.max_pits]
    # HTML-like raster overlay: cyan flow + blue pit fill (darker = deeper)
    overlay_png, overlay_bounds = _build_hydro_overlay_png(
        z,
        filled,
        acc,
        pits_raw,
        width=width,
        height=height,
        bbox=bbox,
        acc_threshold=th.accumulation_cells,
    )
    pits = [{k: v for k, v in p.items() if k != "_cells"} for p in pits_raw]
    flow_cells = sum(
        1
        for i in range(n)
        if not math.isnan(z[i]) and acc[i] >= th.accumulation_cells and filled[i] > 2
    )
    flow_lines = _extract_flow_lines(
        parent,
        acc,
        z,
        filled,
        width=width,
        height=height,
        bbox=bbox,
        threshold=th.accumulation_cells,
        max_segments=160,
    )
    contours = extract_contours(
        z,
        width=width,
        height=height,
        bbox=bbox,
        step_m=th.contour_step_m,
        major_m=th.contour_major_m,
        max_segments=th.max_contour_segments,
        smooth_passes=0,  # already double-smoothed above
    )

    dx_m, dy_m = _cell_size_m(bbox, width, height)
    cell_area_m2 = abs(dx_m * dy_m)
    stream_thresh = max(th.accumulation_cells, 2.0)

    # HAND: z - elevation of nearest downstream drainage / outlet along D8
    hand = [float("nan")] * n
    for i in range(n):
        if math.isnan(z[i]):
            continue
        j = i
        guard = 0
        while parent[j] >= 0 and acc[j] < stream_thresh and guard < n:
            j = parent[j]
            guard += 1
        if not math.isnan(z[j]):
            hand[i] = max(0.0, z[i] - z[j])

    # TWI ≈ ln(a / tanβ); a = upslope area / unit contour width
    twi = [float("nan")] * n
    for i in range(n):
        if math.isnan(z[i]):
            continue
        x, y = i % width, i // width
        slope = _steepest_slope(z, width, height, x, y, dx_m, dy_m)
        tan_b = max(math.tan(slope), 1e-6)
        a = (acc[i] * cell_area_m2) / max(dx_m, 1.0)
        twi[i] = math.log(max(a, 1e-6) / tan_b)

    twi_vals = [v for v in twi if not math.isnan(v)]
    hand_vals = [v for v in hand if not math.isnan(v)]
    acc_vals = [acc[i] for i in range(n) if not math.isnan(z[i])]

    twi_hotspots: list[dict[str, Any]] = []
    if twi_vals:
        twi_cut = _percentile(twi_vals, 90.0)
        ranked = sorted(
            (twi[i], i) for i in range(n) if not math.isnan(twi[i]) and twi[i] >= twi_cut
        )
        for score, i in ranked[-8:]:
            lon, lat = _cell_lonlat(i, width, height, bbox)
            twi_hotspots.append(
                {
                    "lon": lon,
                    "lat": lat,
                    "twi": round(score, 2),
                    "hand_m": round(hand[i], 2) if not math.isnan(hand[i]) else None,
                    "flow_acc": round(acc[i], 1),
                    "z": round(z[i], 1) if not math.isnan(z[i]) else None,
                }
            )
        twi_hotspots.reverse()

    return {
        "dem_pits": pits,
        "flow_cells": flow_cells,
        "flow_lines": flow_lines,
        "contours": contours,
        "hydro_overlay_png": overlay_png,
        "hydro_overlay_bounds": overlay_bounds,
        "pit_count": len(pits),
        "flow_accumulation": {
            "max_cells": round(max(acc_vals), 1) if acc_vals else None,
            "p90_cells": round(_percentile(acc_vals, 90.0), 1) if acc_vals else None,
            "stream_cells": flow_cells,
            "threshold_cells": th.accumulation_cells,
        },
        "twi": {
            "max": round(max(twi_vals), 2) if twi_vals else None,
            "p90": round(_percentile(twi_vals, 90.0), 2) if twi_vals else None,
            "mean": round(sum(twi_vals) / len(twi_vals), 2) if twi_vals else None,
        },
        "hand": {
            "min_m": round(min(hand_vals), 2) if hand_vals else None,
            "p10_m": round(_percentile(hand_vals, 10.0), 2) if hand_vals else None,
            "mean_m": round(sum(hand_vals) / len(hand_vals), 2) if hand_vals else None,
        },
        "hotspots": twi_hotspots,
        "note": (
            "priority-flood + D8 flow + TWI/HAND + isoipse screening on DEM grid "
            "(preview COP30 unless Tinitaly analysis-ready)"
        ),
    }


def _extract_flow_lines(
    parent: list[int],
    acc: list[float],
    z: list[float],
    filled: list[float],
    *,
    width: int,
    height: int,
    bbox: list[float],
    threshold: float,
    max_segments: int = 120,
) -> list[list[list[float]]]:
    """Polylines [ [[lon,lat], [lon,lat]], ... ] for concentrated D8 flow paths."""
    n = width * height
    segs: list[tuple[float, list[list[float]]]] = []
    for i in range(n):
        if math.isnan(z[i]) or acc[i] < threshold or filled[i] <= 2:
            continue
        p = parent[i]
        if p < 0 or math.isnan(z[p]):
            continue
        a = _cell_lonlat(i, width, height, bbox)
        b = _cell_lonlat(p, width, height, bbox)
        segs.append((acc[i], [[a[0], a[1]], [b[0], b[1]]]))
    segs.sort(key=lambda t: t[0], reverse=True)
    return [line for _, line in segs[:max_segments]]


def extract_contours(
    elev: list[float],
    *,
    width: int,
    height: int,
    bbox: list[float],
    step_m: float = 5.0,
    major_m: float = 25.0,
    max_segments: int = 2500,
    smooth_passes: int = 2,
) -> list[dict[str, Any]]:
    """Marching-squares isoipse every ``step_m`` (HTML loadContours).

    Each item: ``{elev, major, segments: [[[lon,lat],[lon,lat]], ...]}``.
    """
    if width < 2 or height < 2 or step_m <= 0:
        return []

    def _ll(px: float, py: float) -> list[float]:
        lon = bbox[0] + (px + 0.5) / width * (bbox[2] - bbox[0])
        lat = bbox[3] - (py + 0.5) / height * (bbox[3] - bbox[1])
        return [round(lon, 6), round(lat, 6)]

    # HTML: sm(sm(Z)); callers that already smoothed pass smooth_passes=0.
    z = list(elev)
    for _ in range(max(0, int(smooth_passes))):
        z = _smooth_elev(z, width, height)

    by_level: dict[int, list[list[list[float]]]] = {}
    mn, mx = 1e9, -1e9
    for y in range(height - 1):
        for x in range(width - 1):
            i = y * width + x
            a, b = z[i], z[i + 1]
            c, d = z[i + width + 1], z[i + width]
            if any(math.isnan(v) for v in (a, b, c, d)):
                continue
            lo = min(a, b, c, d)
            hi = max(a, b, c, d)
            mn = min(mn, lo)
            mx = max(mx, hi)
            start = max(step_m, math.ceil((lo + 1e-4) / step_m) * step_m)
            level = start
            while level <= hi:
                elev_i = int(round(level))
                segs = _marching_square_segments(a, b, c, d, level, x, y, _ll)
                if segs:
                    by_level.setdefault(elev_i, []).extend(segs)
                level += step_m

    # Keep all levels; if over budget, keep every major + subsample minors
    levels = sorted(by_level.keys())
    total = sum(len(by_level[lv]) for lv in levels)
    if total > max_segments:
        kept: dict[int, list[list[list[float]]]] = {}
        budget = max_segments
        # Pass 1: all major contours
        for lv in levels:
            if lv % int(major_m) != 0:
                continue
            segs = by_level[lv]
            take = min(len(segs), max(0, budget))
            if take:
                kept[lv] = segs[:take]
                budget -= take
        # Pass 2: minor levels with remaining budget (round-robin thin)
        minors = [lv for lv in levels if lv % int(major_m) != 0]
        if minors and budget > 0:
            per = max(8, budget // max(len(minors), 1))
            for lv in minors:
                segs = by_level[lv]
                take = min(len(segs), per, budget)
                if take:
                    kept[lv] = segs[:take]
                    budget -= take
                if budget <= 0:
                    break
        by_level = kept
        levels = sorted(by_level.keys())

    out: list[dict[str, Any]] = []
    for lv in levels:
        segs = by_level[lv]
        if not segs:
            continue
        out.append(
            {
                "elev": lv,
                "major": lv % int(major_m) == 0,
                "segments": segs,
            }
        )
    return out


def _smooth_elev(elev: list[float], width: int, height: int) -> list[float]:
    out = list(elev)
    for y in range(1, height - 1):
        for x in range(1, width - 1):
            i = y * width + x
            if math.isnan(elev[i]):
                continue
            s = 0.0
            c = 0
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    v = elev[(y + dy) * width + (x + dx)]
                    if not math.isnan(v):
                        s += v
                        c += 1
            if c:
                out[i] = s / c
    return out


def _marching_square_segments(
    a: float,
    b: float,
    c: float,
    d: float,
    level: float,
    x: int,
    y: int,
    ll,
) -> list[list[list[float]]]:
    """One cell marching-squares edges (HTML loadContours table)."""

    def T() -> list[float]:
        return ll(x + (level - a) / (b - a) if b != a else x, y)

    def R() -> list[float]:
        return ll(x + 1, y + (level - b) / (c - b) if c != b else y)

    def B() -> list[float]:
        return ll(x + (level - d) / (c - d) if c != d else x, y + 1)

    def Lf() -> list[float]:
        return ll(x, y + (level - a) / (d - a) if d != a else y)

    k = (8 if a >= level else 0) | (4 if b >= level else 0) | (2 if c >= level else 0) | (
        1 if d >= level else 0
    )
    table: dict[int, list[tuple]] = {
        1: [(Lf, B)],
        2: [(B, R)],
        3: [(Lf, R)],
        4: [(T, R)],
        5: [(T, R), (Lf, B)],
        6: [(T, B)],
        7: [(T, Lf)],
        8: [(T, Lf)],
        9: [(T, B)],
        10: [(T, Lf), (B, R)],
        11: [(T, R)],
        12: [(Lf, R)],
        13: [(B, R)],
        14: [(Lf, B)],
    }
    pairs = table.get(k)
    if not pairs:
        return []
    return [[u(), v()] for u, v in pairs]


def _build_hydro_overlay_png(
    z: list[float],
    filled: list[float],
    acc: list[float],
    pits: list[dict[str, Any]],
    *,
    width: int,
    height: int,
    bbox: list[float],
    acc_threshold: float,
) -> tuple[str | None, list[list[float]] | None]:
    """RGBA PNG data-URL like HTML ``pitUrl`` (cyan flow + blue depressions)."""
    n = width * height
    rgba = bytearray(n * 4)
    for i in range(n):
        if math.isnan(z[i]) or filled[i] <= 2:
            continue
        if acc[i] >= acc_threshold:
            o = i * 4
            rgba[o] = 6
            rgba[o + 1] = 182
            rgba[o + 2] = 212
            rgba[o + 3] = 210
    for pit in pits:
        cells = pit.get("_cells") or []
        for i in cells:
            if i < 0 or i >= n or math.isnan(z[i]):
                continue
            t = min(1.0, (filled[i] - z[i]) / 6.0)
            o = i * 4
            rgba[o] = int(round(96 - 70 * t))
            rgba[o + 1] = int(round(165 - 100 * t))
            rgba[o + 2] = 250
            rgba[o + 3] = 230
    if not any(rgba[i + 3] for i in range(0, len(rgba), 4)):
        return None, None
    png = _encode_rgba_png(width, height, bytes(rgba))
    b64 = base64.b64encode(png).decode("ascii")
    # Leaflet imageOverlay bounds: [[south, west], [north, east]]
    bounds = [[float(bbox[1]), float(bbox[0])], [float(bbox[3]), float(bbox[2])]]
    return f"data:image/png;base64,{b64}", bounds


def _encode_rgba_png(width: int, height: int, rgba: bytes) -> bytes:
    """Minimal non-interlaced 8-bit RGBA PNG encoder."""
    if len(rgba) != width * height * 4:
        raise ValueError("rgba size mismatch")

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    raw = bytearray()
    stride = width * 4
    for y in range(height):
        raw.append(0)  # filter None
        raw.extend(rgba[y * stride : (y + 1) * stride])
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
        + chunk(b"IEND", b"")
    )


def elevation_grid_from_luma(
    luma_rows: list[bytes],
    *,
    mode: str,
    lo: float,
    hi: float,
) -> tuple[list[float | None], int, int]:
    """Build elevation grid from decoded PNG scanlines (L/RGB/RGBA)."""
    height = len(luma_rows)
    if height == 0:
        return [], 0, 0
    if mode == "L":
        width = len(luma_rows[0])
        bpp = 1
    elif mode == "LA":
        width = len(luma_rows[0]) // 2
        bpp = 2
    elif mode == "RGB":
        width = len(luma_rows[0]) // 3
        bpp = 3
    else:
        width = len(luma_rows[0]) // 4
        bpp = 4
    out: list[float | None] = []
    for row in luma_rows:
        for i in range(0, len(row), bpp):
            if bpp == 1:
                v = row[i] / 255.0
            elif bpp == 2:
                # Luminance channel; treat fully transparent as nodata
                if row[i + 1] < 8:
                    out.append(None)
                    continue
                v = row[i] / 255.0
            else:
                r, g, b = row[i], row[i + 1], row[i + 2]
                v = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
            out.append(lo + v * (hi - lo))
    return out, width, height


def _has_nan_neighbor(z: list[float], w: int, h: int, x: int, y: int) -> bool:
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dx == 0 and dy == 0:
                continue
            nx, ny = x + dx, y + dy
            if nx < 0 or ny < 0 or nx >= w or ny >= h:
                continue
            if math.isnan(z[ny * w + nx]):
                return True
    return False


def _cell_lonlat(i: int, w: int, h: int, bbox: list[float]) -> tuple[float, float]:
    x = i % w
    y = i // w
    lon = bbox[0] + (x + 0.5) / w * (bbox[2] - bbox[0])
    lat = bbox[3] - (y + 0.5) / h * (bbox[3] - bbox[1])
    return round(lon, 5), round(lat, 5)


def _cell_area_ha(bbox: list[float], w: int, h: int) -> float:
    dx, dy = _cell_size_m(bbox, w, h)
    return abs(dx * dy) / 10_000.0


def _cell_size_m(bbox: list[float], w: int, h: int) -> tuple[float, float]:
    cl0 = math.cos(math.radians((bbox[1] + bbox[3]) / 2))
    dx = abs((bbox[2] - bbox[0]) * 111_320 * cl0 / max(w, 1))
    dy = abs((bbox[3] - bbox[1]) * 110_540 / max(h, 1))
    return dx, dy


def _steepest_slope(
    z: list[float],
    w: int,
    h: int,
    x: int,
    y: int,
    dx_m: float,
    dy_m: float,
) -> float:
    """Return steepest downhill slope angle (radians) vs 8-neighbors."""
    i = y * w + x
    z0 = z[i]
    if math.isnan(z0):
        return 1e-4
    best = 0.0
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dx == 0 and dy == 0:
                continue
            nx, ny = x + dx, y + dy
            if nx < 0 or ny < 0 or nx >= w or ny >= h:
                continue
            zj = z[ny * w + nx]
            if math.isnan(zj):
                continue
            drop = z0 - zj
            if drop <= 0:
                continue
            dist = math.hypot(dx * dx_m, dy * dy_m)
            if dist <= 0:
                continue
            best = max(best, drop / dist)
    return math.atan(best) if best > 0 else 1e-4


def _percentile(vals: list[float], pct: float) -> float:
    if not vals:
        return float("nan")
    xs = sorted(vals)
    if len(xs) == 1:
        return xs[0]
    k = (len(xs) - 1) * (pct / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return xs[int(k)]
    return xs[f] * (c - k) + xs[c] * (k - f)
