"""Entrypoint for the multi-lane supermarket worker."""

from __future__ import annotations

import logging
import os
import signal
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from db.bootstrap import ensure_database_and_schema
from supermarkets import JumboAdapter, LiderAdapter
from worker.config import WorkerConfig
from worker.db_repo import WorkerRepository
from worker.image_lane import run_image_lane
from worker.ocr_lane import run_ocr_lane
from worker.scraper_lane import run_scraper_lane

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("worker.main")


def main() -> int:
    cfg = WorkerConfig.from_env()
    logger.info("Bootstrapping PostgreSQL database and schema...")
    dsn = ensure_database_and_schema(cfg.database_url)

    repo = WorkerRepository(
        dsn,
        max_size=cfg.db_pool_max_size,
        alert_webhook_url=cfg.alert_webhook_url,
    )
    stop_event = threading.Event()

    def _handle_signal(signum: int, _frame: object) -> None:
        logger.info("Received signal %s, shutting down gracefully...", signum)
        stop_event.set()

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    enabled_scrapers = {
        s.strip().lower()
        for s in os.getenv("ENABLED_SCRAPERS", "lider,jumbo").split(",")
        if s.strip()
    }
    threads = []
    if "lider" in enabled_scrapers:
        threads.append(
            threading.Thread(
                target=run_scraper_lane,
                args=(repo, cfg, stop_event, LiderAdapter()),
                name="scraper-lider",
                daemon=True,
            )
        )
    if "jumbo" in enabled_scrapers:
        threads.append(
            threading.Thread(
                target=run_scraper_lane,
                args=(repo, cfg, stop_event, JumboAdapter()),
                name="scraper-jumbo",
                daemon=True,
            )
        )
    threads.extend(
        [
            threading.Thread(target=run_image_lane, args=(repo, cfg, stop_event), name="image-lane", daemon=True),
            threading.Thread(target=run_ocr_lane, args=(repo, cfg, stop_event), name="ocr-lane", daemon=True),
        ]
    )

    for t in threads:
        t.start()
        logger.info("Started %s", t.name)

    try:
        while not stop_event.is_set():
            stop_event.wait(1.0)
    finally:
        for t in threads:
            t.join(timeout=10.0)
        repo.close()
        logger.info("Worker stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
