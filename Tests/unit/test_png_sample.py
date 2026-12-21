"""Minimal PNG encode/decode luminance check."""

from __future__ import annotations

import struct
import zlib

from dashboard_engine.connectors.png_sample import mean_luminance_png, rescale_luma_to_range


def _gray_png(width: int, height: int, value: int) -> bytes:
    raw = bytearray()
    for _ in range(height):
        raw.append(0)  # filter None
        raw.extend([value] * width)
    compressed = zlib.compress(bytes(raw), 9)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", compressed)
        + chunk(b"IEND", b"")
    )


def test_mean_luminance_mid_gray() -> None:
    png = _gray_png(2, 2, 128)
    luma = mean_luminance_png(png)
    assert luma is not None
    assert 0.45 < luma < 0.55


def test_rescale() -> None:
    assert abs(rescale_luma_to_range(0.5, 0.0, 0.9) - 0.45) < 1e-9
