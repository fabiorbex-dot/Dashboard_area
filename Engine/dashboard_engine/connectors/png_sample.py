"""Sample mean luminance from a small PNG (DEM / index previews).

Preview-only: PNG/JPG/WMS must never feed official analytics or statistics.
Use dashboard_engine.provenance.is_analysis_ready for GeoTIFF analytical inputs.
"""

from __future__ import annotations

import struct
import zlib


def mean_luminance_png(data: bytes) -> float | None:
    """Decode a simple 8-bit RGB/RGBA/L PNG and return mean luma 0..1.

    Rejects interlaced / odd formats. Used only for bounded preview rasters.
    """
    try:
        _width, _height, rows, mode = decode_png_rgba_or_l(data)
    except ValueError:
        return None
    if not rows:
        return None

    total = 0.0
    n = 0
    if mode == "L":
        for row in rows:
            for v in row:
                total += v / 255.0
                n += 1
    elif mode == "LA":
        for row in rows:
            for i in range(0, len(row), 2):
                total += row[i] / 255.0
                n += 1
    else:
        step = 4 if mode == "RGBA" else 3
        for row in rows:
            for i in range(0, len(row), step):
                r, g, b = row[i], row[i + 1], row[i + 2]
                # Rec. 601 luma
                total += (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
                n += 1
    return total / n if n else None


def decode_png_rgba_or_l(data: bytes) -> tuple[int, int, list[bytes], str]:
    if len(data) < 8 or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not png")
    pos = 8
    width = height = None
    bit_depth = color_type = None
    idat = bytearray()
    while pos + 8 <= len(data):
        length = struct.unpack(">I", data[pos : pos + 4])[0]
        pos += 4
        ctype = data[pos : pos + 4]
        pos += 4
        chunk = data[pos : pos + length]
        pos += length
        pos += 4  # crc
        if ctype == b"IHDR":
            width, height, bit_depth, color_type, _comp, _filter, interlace = struct.unpack(
                ">IIBBBBB", chunk
            )
            if interlace != 0 or bit_depth != 8:
                raise ValueError("unsupported png")
        elif ctype == b"IDAT":
            idat.extend(chunk)
        elif ctype == b"IEND":
            break
    if width is None or height is None or color_type is None:
        raise ValueError("incomplete png")
    if color_type == 0:
        mode, bpp = "L", 1
    elif color_type == 4:
        # Grayscale + alpha (common for PC DEM crops without colormap)
        mode, bpp = "LA", 2
    elif color_type == 2:
        mode, bpp = "RGB", 3
    elif color_type == 6:
        mode, bpp = "RGBA", 4
    else:
        raise ValueError("unsupported color type")

    raw = zlib.decompress(bytes(idat))
    stride = width * bpp
    rows: list[bytes] = []
    offset = 0
    prev = bytearray(stride)
    for _ in range(height):
        if offset >= len(raw):
            raise ValueError("truncated idat")
        ftype = raw[offset]
        offset += 1
        scan = bytearray(raw[offset : offset + stride])
        offset += stride
        if len(scan) != stride:
            raise ValueError("bad scanline")
        _paeth_unfilter(ftype, scan, prev, bpp)
        rows.append(bytes(scan))
        prev = scan
    return width, height, rows, mode


# Backward-compatible private alias
_decode_png_rgba_or_l = decode_png_rgba_or_l


def _paeth_unfilter(ftype: int, scan: bytearray, prev: bytearray, bpp: int) -> None:
    if ftype == 0:
        return
    if ftype == 1:  # Sub
        for i in range(bpp, len(scan)):
            scan[i] = (scan[i] + scan[i - bpp]) & 255
        return
    if ftype == 2:  # Up
        for i in range(len(scan)):
            scan[i] = (scan[i] + prev[i]) & 255
        return
    if ftype == 3:  # Average
        for i in range(len(scan)):
            left = scan[i - bpp] if i >= bpp else 0
            scan[i] = (scan[i] + ((left + prev[i]) >> 1)) & 255
        return
    if ftype == 4:  # Paeth
        for i in range(len(scan)):
            a = scan[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            scan[i] = (scan[i] + _paeth_predictor(a, b, c)) & 255
        return
    raise ValueError("bad filter")


def _paeth_predictor(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def rescale_luma_to_range(luma: float, lo: float, hi: float) -> float:
    """Map PNG 0..1 preview (already rescaled by API) back using stated lo/hi."""
    return lo + luma * (hi - lo)
