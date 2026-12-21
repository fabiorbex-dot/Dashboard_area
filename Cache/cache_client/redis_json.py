"""Namespaced Redis cache using JSON serialization only."""

from __future__ import annotations

import json
from typing import Any

from redis.asyncio import Redis


class RedisJsonCache:
    def __init__(self, redis: Redis, *, namespace: str = "dac") -> None:
        if not namespace or any(c in namespace for c in ":/\0"):
            raise ValueError("invalid namespace")
        self._redis = redis
        self._ns = namespace

    def _key(self, key: str) -> str:
        if not key or ".." in key or key.startswith(":"):
            raise ValueError("invalid cache key")
        return f"{self._ns}:{key}"

    async def get_json(self, key: str) -> Any | None:
        raw = await self._redis.get(self._key(key))
        if raw is None:
            return None
        return json.loads(raw)

    async def set_json(self, key: str, value: Any, *, ttl_seconds: int) -> None:
        if ttl_seconds <= 0 or ttl_seconds > 60 * 60 * 24 * 30:
            raise ValueError("ttl out of range")
        payload = json.dumps(value, separators=(",", ":"), ensure_ascii=False)
        await self._redis.set(self._key(key), payload, ex=ttl_seconds)

    async def delete(self, key: str) -> None:
        await self._redis.delete(self._key(key))
