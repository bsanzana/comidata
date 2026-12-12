"""Runtime configuration for the multi-lane supermarket worker."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class WorkerConfig:
    database_url: str
    image_dir: Path
    browser_profile_dir: Path
    scraper_mode: str
    detail_delay_min_s: float
    detail_delay_max_s: float
    listing_delay_s: float
    image_workers: int
    ocr_workers: int
    price_refresh_hours: int
    block_cooldown_s: int
    idle_poll_s: float
    http_cache_ttl_s: int = 3600
    http_cache_path: Path = Path("/app/data/http_cache.sqlite")
    db_pool_max_size: int = 12
    price_snapshot_days: int = 7
    delist_missed_sweeps: int = 2
    alert_webhook_url: str | None = None
    pause_discovery_scrapers: frozenset[str] = frozenset()

    @classmethod
    def from_env(cls) -> "WorkerConfig":
        dsn = os.getenv("DATABASE_URL")
        if not dsn:
            user = os.getenv("POSTGRES_USER", "bass")
            password = os.getenv("POSTGRES_PASSWORD", "")
            host = os.getenv("POSTGRES_HOST", "localhost")
            port = os.getenv("POSTGRES_PORT", "5432")
            db_name = os.getenv("POSTGRES_DB", "supermercados")
            auth = f"{user}:{password}@" if password else f"{user}@"
            dsn = f"postgresql://{auth}{host}:{port}/{db_name}"

        image_dir = Path(os.getenv("IMAGE_DIR", "/app/data/images"))
        default_cache_path = image_dir.parent / "http_cache.sqlite"
        image_workers = int(os.getenv("IMAGE_WORKERS", "4"))
        ocr_workers = int(os.getenv("OCR_WORKERS", "2"))
        default_pool_max = max(12, image_workers + ocr_workers + 6)
        raw_webhook = os.getenv("ALERT_WEBHOOK_URL", "").strip()
        pause_discovery = frozenset(
            s.strip().lower()
            for s in os.getenv("PAUSE_DISCOVERY", "").split(",")
            if s.strip()
        )

        return cls(
            database_url=dsn,
            image_dir=image_dir,
            browser_profile_dir=Path(os.getenv("BROWSER_PROFILE_DIR", "/app/.browser_profile")),
            scraper_mode=os.getenv("SCRAPER_MODE", "auto"),
            detail_delay_min_s=float(os.getenv("DETAIL_DELAY_MIN_S", "8.0")),
            detail_delay_max_s=float(os.getenv("DETAIL_DELAY_MAX_S", "12.0")),
            listing_delay_s=float(os.getenv("LISTING_DELAY_S", "4.0")),
            image_workers=image_workers,
            ocr_workers=ocr_workers,
            price_refresh_hours=int(os.getenv("PRICE_REFRESH_HOURS", "24")),
            block_cooldown_s=int(os.getenv("BLOCK_COOLDOWN_S", "300")),
            idle_poll_s=float(os.getenv("IDLE_POLL_S", "5.0")),
            http_cache_ttl_s=int(os.getenv("HTTP_CACHE_TTL_S", "3600")),
            http_cache_path=Path(os.getenv("HTTP_CACHE_PATH", str(default_cache_path))),
            db_pool_max_size=int(os.getenv("DB_POOL_MAX_SIZE", str(default_pool_max))),
            price_snapshot_days=int(os.getenv("PRICE_SNAPSHOT_DAYS", "7")),
            delist_missed_sweeps=int(os.getenv("DELIST_MISSED_SWEEPS", "2")),
            alert_webhook_url=raw_webhook or None,
            pause_discovery_scrapers=pause_discovery,
        )
