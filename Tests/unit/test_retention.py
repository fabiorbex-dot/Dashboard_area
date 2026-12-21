"""Storage retention purge."""

from __future__ import annotations

import time
from pathlib import Path

from storage_client.retention import purge_old_files


def test_purge_deletes_old_only(tmp_path: Path) -> None:
    tenants = tmp_path / "tenants" / "t1" / "reports"
    tenants.mkdir(parents=True)
    old = tenants / "old.pdf"
    new = tenants / "new.pdf"
    old.write_bytes(b"%PDF-old")
    new.write_bytes(b"%PDF-new")
    old_age = time.time() - (10 * 86400)
    time.sleep(0.01)
    import os

    os.utime(old, (old_age, old_age))

    result = purge_old_files(tmp_path, retention_days=7, dry_run=False)
    assert result.deleted == 1
    assert not old.exists()
    assert new.exists()
