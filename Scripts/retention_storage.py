"""CLI: purge storage older than STORAGE_RETENTION_DAYS (default from settings)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (
    ROOT / "Backend",
    ROOT / "Storage",
    ROOT / "Database",
):
    sys.path.insert(0, str(p))


def main() -> int:
    parser = argparse.ArgumentParser(description="Purge aged storage objects")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--days", type=int, default=None)
    args = parser.parse_args()

    from app.core.config import get_settings
    from storage_client.retention import purge_old_files

    settings = get_settings()
    days = args.days if args.days is not None else settings.storage_retention_days
    result = purge_old_files(settings.storage_root, retention_days=days, dry_run=args.dry_run)
    print(
        f"retention days={days} dry_run={args.dry_run} "
        f"scanned={result.scanned} deleted={result.deleted} skipped={result.skipped}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
