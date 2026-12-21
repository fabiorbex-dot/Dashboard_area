"""Durable local JSON under Storage/reference (not subject to tenant retention)."""

from __future__ import annotations

import json
import re
from typing import Any

from app.core.config import get_settings
from app.core.logging_utils import get_logger
from storage_client.safe_fs import safe_resolve

log = get_logger("dac.reference_store")

_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,64}$")


def safe_cache_key(raw: str | None) -> str | None:
    key = (raw or "").strip()
    if not _KEY.fullmatch(key):
        return None
    return key


def load_json(kind: str, key: str) -> dict[str, Any] | None:
    path_key = _object_key(kind, key)
    if path_key is None:
        return None
    try:
        path = safe_resolve(get_settings().storage_root, path_key)
    except ValueError:
        return None
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        log.warning("reference_corrupt", extra={"kind": kind, "key": key})
        return None
    return data if isinstance(data, dict) else None


def save_json(kind: str, key: str, doc: dict[str, Any]) -> bool:
    path_key = _object_key(kind, key)
    if path_key is None:
        return False
    try:
        path = safe_resolve(get_settings().storage_root, path_key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    except (OSError, ValueError, TypeError):
        log.warning("reference_write_failed", extra={"kind": kind, "key": key})
        return False
    return True


def _object_key(kind: str, key: str) -> str | None:
    if kind not in {"scenes", "hydro"}:
        return None
    safe = safe_cache_key(key)
    if safe is None:
        return None
    return f"reference/{kind}/{safe}.json"
