"""Worker entry point: ``python -m didban.worker``."""

from __future__ import annotations

import logging
import signal
import sys
import threading

from didban.integrations import gapgpt, model_gateway
from didban.persistence.database import get_engine
from didban.persistence.migrator import current_version, latest_version
from didban.settings import get_settings
from didban.worker.runner import run_once

logger = logging.getLogger("didban.worker")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    settings = get_settings()
    with get_engine().connect() as conn:
        if current_version(conn) != latest_version():
            logger.error("database schema is not current; run the migration service first")
            return 1
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    model_provider = (
        gapgpt.configured(settings)
        if settings.ai_provider
        else model_gateway.configured(settings)
    )
    logger.info("worker started")
    while not stop.is_set():
        try:
            processed = run_once(settings.worker_batch_size, model_provider=model_provider)
        except Exception:
            logger.exception("worker cycle failed")
            processed = 0
        if processed == 0:
            stop.wait(settings.worker_poll_seconds)
    logger.info("worker stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
