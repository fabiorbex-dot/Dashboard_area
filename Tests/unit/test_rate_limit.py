"""Sliding-window rate limiter unit tests."""

from __future__ import annotations

from app.core.rate_limit import SlidingWindowRateLimiter


def test_allows_under_limit() -> None:
    lim = SlidingWindowRateLimiter()
    assert lim.allow("a", limit=3, window_seconds=60.0)
    assert lim.allow("a", limit=3, window_seconds=60.0)
    assert lim.allow("a", limit=3, window_seconds=60.0)
    assert not lim.allow("a", limit=3, window_seconds=60.0)


def test_keys_are_independent() -> None:
    lim = SlidingWindowRateLimiter()
    assert lim.allow("x", limit=1, window_seconds=60.0)
    assert lim.allow("y", limit=1, window_seconds=60.0)
    assert not lim.allow("x", limit=1, window_seconds=60.0)
