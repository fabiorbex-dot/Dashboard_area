"""Job queue abstraction — memory (tests/dev) or Redis list."""

from __future__ import annotations

import asyncio
import json
from collections import deque
from typing import Protocol

from app.core.config import get_settings
from app.core.logging_utils import get_logger
from app.core.secrets import reveal

log = get_logger("dac.queue")

_QUEUE_KEY = "dac:queue:analysis"
_memory_queue: deque[str] = deque()
_memory_lock = asyncio.Lock()


class JobQueue(Protocol):
    async def enqueue(self, job_id: str) -> None: ...
    async def dequeue(self, *, timeout_seconds: float = 5.0) -> str | None: ...


class MemoryJobQueue:
    async def enqueue(self, job_id: str) -> None:
        _validate_job_id(job_id)
        async with _memory_lock:
            _memory_queue.append(job_id)
        log.info("enqueue_memory", extra={"job_id": job_id})

    async def dequeue(self, *, timeout_seconds: float = 5.0) -> str | None:
        deadline = asyncio.get_event_loop().time() + timeout_seconds
        while True:
            async with _memory_lock:
                if _memory_queue:
                    return _memory_queue.popleft()
            if asyncio.get_event_loop().time() >= deadline:
                return None
            await asyncio.sleep(0.05)


class RedisJobQueue:
    def __init__(self, redis_url: str) -> None:
        self._url = redis_url
        self._redis = None

    async def _client(self):
        if self._redis is None:
            from redis.asyncio import Redis

            self._redis = Redis.from_url(self._url, decode_responses=True)
        return self._redis

    async def enqueue(self, job_id: str) -> None:
        _validate_job_id(job_id)
        client = await self._client()
        await client.rpush(_QUEUE_KEY, json.dumps({"job_id": job_id}))
        log.info("enqueue_redis", extra={"job_id": job_id})

    async def dequeue(self, *, timeout_seconds: float = 5.0) -> str | None:
        client = await self._client()
        # BLPOP timeout is int seconds
        wait = max(1, int(timeout_seconds))
        item = await client.blpop(_QUEUE_KEY, timeout=wait)
        if not item:
            return None
        _key, raw = item
        try:
            payload = json.loads(raw)
            job_id = str(payload["job_id"])
        except (json.JSONDecodeError, KeyError, TypeError):
            log.warning("queue_payload_invalid")
            return None
        _validate_job_id(job_id)
        return job_id


def get_queue() -> JobQueue:
    settings = get_settings()
    if settings.queue_backend == "redis":
        return RedisJobQueue(reveal(settings.redis_url))
    return MemoryJobQueue()


def _validate_job_id(job_id: str) -> None:
    if not job_id or len(job_id) > 64:
        raise ValueError("invalid job_id")
