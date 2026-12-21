"""Smoke go-live: health → ready → login → job → poll → report path.

Requires a running API (+ worker). Env: SMOKE_BASE_URL, SMOKE_EMAIL, SMOKE_PASSWORD.
"""

from __future__ import annotations

import argparse
import os
import time
from typing import Any
from urllib.parse import urlparse

import httpx


def _assert_http_base(base: str) -> str:
    parsed = urlparse(base)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise SystemExit(f"invalid SMOKE_BASE_URL: {base!r}")
    return base.rstrip("/")


def main() -> int:
    parser = argparse.ArgumentParser(description="API smoke for go-live")
    parser.add_argument(
        "--base-url",
        default=os.environ.get("SMOKE_BASE_URL", "http://127.0.0.1:8000"),
    )
    parser.add_argument("--email", default=os.environ.get("SMOKE_EMAIL", "admin@example.local"))
    parser.add_argument("--password", default=os.environ.get("SMOKE_PASSWORD", ""))
    parser.add_argument("--skip-ready", action="store_true")
    parser.add_argument("--poll-seconds", type=float, default=60.0)
    args = parser.parse_args()
    base = _assert_http_base(args.base_url)
    api = f"{base}/api/v1"

    print(f"smoke base={base}")

    with httpx.Client(timeout=30.0) as client:
        health = client.get(f"{api}/health")
        if health.status_code != 200 or health.json().get("status") != "ok":
            print(f"FAIL health {health.status_code} {health.text}")
            return 1
        print("ok health")

        if not args.skip_ready:
            ready = client.get(f"{api}/ready")
            if ready.status_code != 200 or ready.json().get("status") != "ready":
                print(f"FAIL ready {ready.status_code} {ready.text}")
                return 1
            print("ok ready", ready.json().get("checks"))

        if not args.password:
            print("FAIL set SMOKE_PASSWORD or --password")
            return 1

        login = client.post(
            f"{api}/auth/login",
            json={"email": args.email, "password": args.password},
        )
        if login.status_code != 200 or "access_token" not in login.json():
            print(f"FAIL login {login.status_code}")
            return 1
        token = login.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        print("ok login")

        ring = [[18.05, 40.15], [18.15, 40.15], [18.15, 40.25], [18.05, 40.25], [18.05, 40.15]]
        created = client.post(
            f"{api}/analysis/jobs",
            headers=headers,
            json={"kind": "polygon", "polygon": {"coordinates": ring}, "label": "smoke"},
        )
        if created.status_code != 202:
            print(f"FAIL create job {created.status_code} {created.text}")
            return 1
        job_id = created.json()["job_id"]
        print("ok job queued", job_id)

        deadline = time.time() + args.poll_seconds
        job: dict[str, Any] = {}
        status = "queued"
        while time.time() < deadline:
            got = client.get(f"{api}/analysis/jobs/{job_id}", headers=headers)
            if got.status_code != 200:
                print(f"FAIL get job {got.status_code} {got.text}")
                return 1
            job = got.json()
            status = str(job.get("status", ""))
            if status in {"completed", "failed"}:
                break
            time.sleep(1.5)

        if status != "completed":
            print(f"FAIL job status={status} (worker running?)")
            return 1
        print("ok job completed")

        evidence = job.get("evidence") or []
        if not evidence:
            print("WARN no evidence rows")
        else:
            print(f"ok evidence n={len(evidence)}")

        report = job.get("report") or {}
        if report.get("available"):
            print("ok report available")
        else:
            rep = client.post(f"{api}/analysis/jobs/{job_id}/report", headers=headers)
            if rep.status_code not in {200, 201} or not rep.json().get("download_path"):
                print(f"FAIL report {rep.status_code} {rep.text}")
                return 1
            print("ok report generated")

        metrics = client.get(f"{api}/metrics")
        if metrics.status_code == 200:
            print("ok metrics", metrics.json().get("counters"))

    print("SMOKE OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
