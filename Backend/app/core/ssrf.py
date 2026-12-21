"""SSRF protection: only allowlisted https hosts may be contacted outbound."""

from __future__ import annotations

from urllib.parse import urlparse

from app.core.config import get_settings


class SSRFError(ValueError):
    """Raised when a URL violates the outbound allowlist policy."""


# Prefixes/hosts rejected for outbound calls (private / metadata ranges).
_BLOCKED_HOST_FRAGMENTS = (
    "localhost",
    "127.",
    "0.0.0.",  # includes unspecified IPv4 address
    "10.",
    "169.254.",
    "metadata.google",
    "metadata.azure",
)


def assert_safe_outbound_url(url: str) -> str:
    """Validate absolute https URL against allowlist and private-network blocks.

    Returns the normalized URL if safe; raises SSRFError otherwise.
    """
    if not url or not isinstance(url, str):
        raise SSRFError("empty URL")

    parsed = urlparse(url.strip())
    if parsed.scheme != "https":
        raise SSRFError("only https is allowed")
    if not parsed.hostname:
        raise SSRFError("missing hostname")
    if parsed.username or parsed.password:
        raise SSRFError("userinfo not allowed in URL")
    if parsed.port not in (None, 443):
        raise SSRFError("non-standard port rejected")

    host = parsed.hostname.lower().rstrip(".")
    if any(host == frag or host.startswith(frag) for frag in _BLOCKED_HOST_FRAGMENTS):
        raise SSRFError("blocked host")
    # Literal IPv4 private ranges / loopback already partly covered; reject raw IPs entirely.
    if _looks_like_ip(host):
        raise SSRFError("raw IP addresses are not allowed")

    allowed = get_settings().outbound_hosts
    if host not in allowed and not _host_under_allowlist(host, allowed):
        raise SSRFError(f"host not allowlisted: {host}")

    return url


def _host_under_allowlist(host: str, allowed: frozenset[str]) -> bool:
    """Permit subdomains of allowlisted registrable hosts (e.g. tiles.pc...)."""
    return any(host.endswith("." + entry) for entry in allowed)


def _looks_like_ip(host: str) -> bool:
    parts = host.split(".")
    if len(parts) == 4 and all(p.isdigit() for p in parts):
        return True
    return ":" in host  # IPv6
