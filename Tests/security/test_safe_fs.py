"""Path traversal / magic-byte upload tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from storage_client.safe_fs import safe_resolve, store_upload


def test_rejects_traversal_key(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        safe_resolve(tmp_path, "../etc/passwd")


def test_stores_utf8_csv(tmp_path: Path) -> None:
    obj = store_upload(
        data=b"latitude,longitude,mean_velocity\n40.1,18.0,-1.2\n",
        original_name="egms.csv",
        tenant_id="tenant-a",
        allowed_suffixes={".csv"},
        root=tmp_path,
    )
    assert obj.absolute_path.exists()
    assert obj.key.startswith("tenants/tenant-a/uploads/")


def test_rejects_bad_tiff_magic(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="magic"):
        store_upload(
            data=b"not-a-tiff",
            original_name="x.tif",
            tenant_id="tenant-a",
            allowed_suffixes={".tif"},
            root=tmp_path,
        )


def test_rejects_tenant_traversal(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        store_upload(
            data=b"a,b\n1,2\n",
            original_name="a.csv",
            tenant_id="../evil",
            allowed_suffixes={".csv"},
            root=tmp_path,
        )
