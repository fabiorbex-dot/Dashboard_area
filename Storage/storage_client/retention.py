"""Delete aged tenant files under storage root (uploads + reports)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class RetentionResult:
    scanned: int
    deleted: int
    skipped: int


def purge_old_files(
    root: str | Path,
    *,
    retention_days: int,
    dry_run: bool = False,
) -> RetentionResult:
    if retention_days < 1:
        raise ValueError("retention_days must be >= 1")
    root_path = Path(root).resolve()
    if not root_path.is_dir():
        return RetentionResult(scanned=0, deleted=0, skipped=0)

    cutoff = time.time() - (retention_days * 86400)
    scanned = deleted = skipped = 0
    tenants = root_path / "tenants"
    if not tenants.is_dir():
        return RetentionResult(scanned=0, deleted=0, skipped=0)

    for path in tenants.rglob("*"):
        if not path.is_file():
            continue
        scanned += 1
        try:
            mtime = path.stat().st_mtime
        except OSError:
            skipped += 1
            continue
        if mtime >= cutoff:
            skipped += 1
            continue
        # Path must stay under root
        resolved = path.resolve()
        if not str(resolved).startswith(str(root_path)):
            skipped += 1
            continue
        if dry_run:
            deleted += 1
            continue
        try:
            resolved.unlink()
            deleted += 1
        except OSError:
            skipped += 1
    return RetentionResult(scanned=scanned, deleted=deleted, skipped=skipped)
