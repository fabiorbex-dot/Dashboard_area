"""Filesystem storage with path-traversal and magic-byte checks."""

from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

_SAFE_NAME = re.compile(r"^[A-Za-z0-9._-]{1,120}$")

# Magic signatures (prefix) for allowed geospatial / tabular uploads
_MAGIC: dict[bytes, str] = {
    b"II*\x00": "tif",
    b"MM\x00*": "tif",
}


@dataclass(frozen=True, slots=True)
class StoredObject:
    key: str
    sha256: str
    absolute_path: Path


def store_upload(
    *,
    data: bytes,
    original_name: str,
    tenant_id: str,
    allowed_suffixes: set[str],
    root: str | Path,
) -> StoredObject:
    if not tenant_id or ".." in tenant_id or "/" in tenant_id or "\\" in tenant_id:
        raise ValueError("invalid tenant_id")

    suffix = Path(original_name).suffix.lower()
    if suffix not in allowed_suffixes:
        raise ValueError("extension not allowed")

    _assert_content_matches(data, suffix)

    root_path = Path(root).resolve()
    tenant_dir = (root_path / "tenants" / tenant_id / "uploads").resolve()
    if not str(tenant_dir).startswith(str(root_path)):
        raise ValueError("path escape detected")
    tenant_dir.mkdir(parents=True, exist_ok=True)

    object_id = uuid.uuid4().hex
    filename = f"{object_id}{suffix}"
    if not _SAFE_NAME.match(filename):
        raise ValueError("unsafe filename")

    dest = (tenant_dir / filename).resolve()
    if not str(dest).startswith(str(tenant_dir)):
        raise ValueError("path escape detected")

    digest = hashlib.sha256(data).hexdigest()
    dest.write_bytes(data)
    key = f"tenants/{tenant_id}/uploads/{filename}"
    return StoredObject(key=key, sha256=digest, absolute_path=dest)


def safe_resolve(root: str | Path, key: str) -> Path:
    """Resolve an object key under root; reject traversal."""
    if not key or key.startswith("/") or "\\" in key or ".." in key.split("/"):
        raise ValueError("invalid object key")
    root_path = Path(root).resolve()
    target = (root_path / key).resolve()
    if not str(target).startswith(str(root_path)):
        raise ValueError("path escape detected")
    return target


def store_report_pdf(
    *,
    data: bytes,
    tenant_id: str,
    job_id: str,
    root: str | Path,
) -> StoredObject:
    """Persist a generated PDF under tenant/reports with traversal checks."""
    if not tenant_id or ".." in tenant_id or "/" in tenant_id or "\\" in tenant_id:
        raise ValueError("invalid tenant_id")
    if not job_id or ".." in job_id or "/" in job_id or "\\" in job_id:
        raise ValueError("invalid job_id")
    if not data.startswith(b"%PDF"):
        raise ValueError("not a PDF payload")
    if len(data) > 25 * 1024 * 1024:
        raise ValueError("PDF too large")

    root_path = Path(root).resolve()
    reports_dir = (root_path / "tenants" / tenant_id / "reports").resolve()
    if not str(reports_dir).startswith(str(root_path)):
        raise ValueError("path escape detected")
    reports_dir.mkdir(parents=True, exist_ok=True)

    filename = f"{job_id}-{uuid.uuid4().hex[:8]}.pdf"
    if not _SAFE_NAME.match(filename):
        raise ValueError("unsafe filename")
    dest = (reports_dir / filename).resolve()
    if not str(dest).startswith(str(reports_dir)):
        raise ValueError("path escape detected")

    digest = hashlib.sha256(data).hexdigest()
    dest.write_bytes(data)
    key = f"tenants/{tenant_id}/reports/{filename}"
    return StoredObject(key=key, sha256=digest, absolute_path=dest)


def _assert_content_matches(data: bytes, suffix: str) -> None:
    if suffix in {".tif", ".tiff"}:
        if not any(data.startswith(magic) for magic in _MAGIC):
            raise ValueError("TIFF magic bytes mismatch")
        return
    if suffix in {".csv", ".txt"}:
        # Reject embedded NUL / obvious binary
        sample = data[:4096]
        if b"\x00" in sample:
            raise ValueError("binary content not allowed for CSV")
        try:
            sample.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("CSV must be UTF-8") from exc
        return
    raise ValueError("unsupported suffix")
