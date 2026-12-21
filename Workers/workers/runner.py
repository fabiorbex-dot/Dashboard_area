"""Long-running worker loop — dequeue and process analysis jobs."""

from __future__ import annotations

import asyncio
import signal

from app.core.config import get_settings
from app.core.logging_utils import configure_logging, get_logger
from app.services import jobs as job_service
from db.session import get_session_factory
from workers.processor import process_analysis_job
from workers.queue import get_queue

log = get_logger("dac.worker.runner")


async def run_forever(*, once: bool = False) -> None:
    settings = get_settings()
    configure_logging(level=settings.log_level, json_logs=settings.log_json)
    queue = get_queue()
    log.info("worker_start backend=%s", settings.queue_backend)

    stop = asyncio.Event()

    def _stop(*_args: object) -> None:
        stop.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            asyncio.get_running_loop().add_signal_handler(sig, _stop)
        except (NotImplementedError, RuntimeError):
            # Windows / embedded loops may not support signal handlers
            pass

    while not stop.is_set():
        job_id = await queue.dequeue(timeout_seconds=2.0)
        if job_id is None:
            if once:
                break
            continue
        try:
            await process_analysis_job(job_id)
        except Exception as exc:
            log.error("job_failed job_id=%s err=%s", job_id, type(exc).__name__)
            factory = get_session_factory()
            async with factory() as session:
                try:
                    import uuid

                    await job_service.fail_job(
                        session,
                        uuid.UUID(job_id),
                        error=f"{type(exc).__name__}",
                    )
                except Exception:
                    log.error("job_fail_persist_error")
        if once:
            break

    log.info("worker_stop")


def main() -> None:
    asyncio.run(run_forever())


if __name__ == "__main__":
    main()
