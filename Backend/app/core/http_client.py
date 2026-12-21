"""Outbound HTTP client with SSRF guards."""

from __future__ import annotations

import httpx

from app.core.ssrf import assert_safe_outbound_url


async def safe_get_json(url: str, *, timeout: float = 30.0) -> dict | list:
    safe = assert_safe_outbound_url(url)
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        response = await client.get(safe)
        response.raise_for_status()
        return response.json()


async def safe_post_json(url: str, payload: dict, *, timeout: float = 60.0) -> dict | list:
    safe = assert_safe_outbound_url(url)
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        response = await client.post(safe, json=payload)
        response.raise_for_status()
        return response.json()


async def safe_get_bytes(
    url: str,
    *,
    timeout: float = 60.0,
    max_bytes: int = 2_000_000,
) -> bytes:
    """Download bounded binary payload (e.g. small DEM/NDVI preview PNG)."""
    safe = assert_safe_outbound_url(url)
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        async with client.stream("GET", safe) as response:
            response.raise_for_status()
            chunks: list[bytes] = []
            total = 0
            async for chunk in response.aiter_bytes():
                total += len(chunk)
                if total > max_bytes:
                    raise ValueError("response exceeds max_bytes")
                chunks.append(chunk)
            return b"".join(chunks)
