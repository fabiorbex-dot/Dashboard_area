from pathlib import Path

import pytest

from storage_client.safe_fs import store_report_pdf


def test_store_report_pdf_rejects_non_pdf(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="PDF"):
        store_report_pdf(
            data=b"not-pdf",
            tenant_id="tenant-a",
            job_id="11111111-1111-4111-8111-111111111111",
            root=tmp_path,
        )


def test_store_report_pdf_ok(tmp_path: Path) -> None:
    obj = store_report_pdf(
        data=b"%PDF-1.4 fake",
        tenant_id="tenant-a",
        job_id="11111111-1111-4111-8111-111111111111",
        root=tmp_path,
    )
    assert obj.absolute_path.exists()
    assert obj.key.startswith("tenants/tenant-a/reports/")
