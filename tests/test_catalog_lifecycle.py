"""Unit tests for sweep-complete guard, unchanged batch touch, and delisted lifecycle."""

from __future__ import annotations

import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from parsers import BlockDetectedError, ProductRecord
from worker.config import WorkerConfig
from worker.listing_cache import ListingMemoryCache, compute_meta_hash, compute_price_hash
from worker.scraper_lane import _discover_category


class FakeAdapter:
    slug = "lider"

    def build_search_url(self, query: str) -> str:
        return f"https://www.lider.cl/search?q={query}"

    def build_page_url(self, base_url: str, page_num: int) -> str:
        return f"{base_url}&page={page_num}"

    def extract_search_pagination(self, page: Any) -> dict[str, int]:
        return {"max_page": page["max_page"]}

    def extract_search_products(self, page: Any, limit: int | None = None, adaptive: bool = True) -> list[ProductRecord]:
        return page["products"]


class FakeClient:
    def __init__(self, pages: dict[str, Any]) -> None:
        self.pages = pages

    def fetch(self, url: str) -> Any:
        result = self.pages[url]
        if isinstance(result, Exception):
            raise result
        return result


class FakeRepo:
    def __init__(self) -> None:
        self.upserted: list[str] = []
        self.touched: list[list[str]] = []
        self.snapshots: list[list[str]] = []
        self.finalized: list[tuple[int, str, list[str]]] = []
        self.discovered_categories: list[int] = []
        self.next_id = 100

    def update_worker_status(self, *args: Any, **kwargs: Any) -> None:
        pass

    def upsert_listing_product(self, supermarket_id: int, category_slug: str, rec: ProductRecord) -> int:
        self.upserted.append(rec.sku)
        self.next_id += 1
        return self.next_id

    def batch_touch_unchanged_skus(self, supermarket_id: int, skus: list[str]) -> int:
        self.touched.append(list(skus))
        return len(skus)

    def record_periodic_price_snapshots(self, supermarket_id: int, skus: list[str], snapshot_interval_days: int = 7) -> int:
        self.snapshots.append(list(skus))
        return len(skus)

    def finalize_category_sweep(
        self,
        supermarket_id: int,
        category_slug: str,
        seen_skus: list[str],
        delist_threshold: int = 2,
    ) -> dict[str, Any]:
        self.finalized.append((supermarket_id, category_slug, list(seen_skus)))
        return {"missing": 1, "delisted": 0, "missing_skus": ["SKU-GONE"], "delisted_skus": []}

    def mark_category_discovered(self, category_id: int) -> None:
        self.discovered_categories.append(category_id)


def _make_cfg() -> WorkerConfig:
    return WorkerConfig(
        database_url="postgresql://test",
        image_dir=Path("/tmp"),
        browser_profile_dir=Path("/tmp"),
        scraper_mode="auto",
        detail_delay_min_s=0.0,
        detail_delay_max_s=0.0,
        listing_delay_s=0.0,
        image_workers=1,
        ocr_workers=1,
        price_refresh_hours=24,
        block_cooldown_s=60,
        idle_poll_s=1.0,
        price_snapshot_days=7,
        delist_missed_sweeps=2,
    )


def test_discover_category_skips_unchanged_writes_and_finalizes_clean_sweep():
    now = datetime.now(timezone.utc)
    rec_same = ProductRecord(
        sku="SKU-SAME",
        name="Leche Proteina 1 L",
        price_current=1590,
        price_normal=1790,
        in_stock=True,
        url="https://lider.cl/p/same",
        image_url="https://img/same.jpg",
    )
    rec_changed = ProductRecord(
        sku="SKU-CHANGED",
        name="Yogurt Proteina 150 g",
        price_current=790,
        price_normal=990,
        in_stock=True,
        url="https://lider.cl/p/changed",
        image_url="https://img/changed.jpg",
    )
    rec_new = ProductRecord(
        sku="SKU-NEW",
        name="Barrita Proteica 45 g",
        price_current=1800,
        price_normal=1800,
        in_stock=True,
        url="https://lider.cl/p/new",
        image_url="https://img/new.jpg",
    )

    cache = ListingMemoryCache()
    cache.load(
        [
            {
                "id": 1,
                "sku": "SKU-SAME",
                "price_hash": compute_price_hash(1590, 1790, True),
                "meta_hash": compute_meta_hash("Leche Proteina 1 L", 1000.0, "ml", "https://lider.cl/p/same", "https://img/same.jpg"),
                "catalog_status": "active",
                "last_price_history_at": now - timedelta(days=1),
            },
            {
                "id": 2,
                "sku": "SKU-CHANGED",
                "price_hash": compute_price_hash(990, 990, True),  # old price
                "meta_hash": compute_meta_hash("Yogurt Proteina 150 g", 150.0, "g", "https://lider.cl/p/changed", "https://img/changed.jpg"),
                "catalog_status": "active",
                "last_price_history_at": now - timedelta(days=1),
            },
            {
                "id": 3,
                "sku": "SKU-GONE",
                "price_hash": compute_price_hash(1000, 1000, True),
                "meta_hash": compute_meta_hash("Producto Borrado 100 g", 100.0, "g", "https://lider.cl/p/gone", "https://img/gone.jpg"),
                "catalog_status": "active",
                "last_price_history_at": now - timedelta(days=1),
            },
        ]
    )

    client = FakeClient(
        {
            "https://www.lider.cl/search?q=lacteos&page=1": {
                "max_page": 1,
                "products": [rec_same, rec_changed, rec_new],
            }
        }
    )
    repo = FakeRepo()
    cat = {"id": 5, "supermarket_id": 1, "slug": "lacteos", "search_query": "lacteos", "start_url": "https://www.lider.cl/search?q=lacteos"}

    _discover_category(client, repo, _make_cfg(), cat, threading.Event(), FakeAdapter(), "scraper_lider", cache)

    # Unchanged SKU was NOT individually upserted; it was batch-touched
    assert repo.upserted == ["SKU-CHANGED", "SKU-NEW"]
    assert repo.touched == [["SKU-SAME"]]
    assert repo.snapshots == []
    # Clean sweep triggered finalize_category_sweep and updated RAM status for missing SKU
    assert len(repo.finalized) == 1
    assert set(repo.finalized[0][2]) == {"SKU-SAME", "SKU-CHANGED", "SKU-NEW"}
    assert repo.discovered_categories == [5]
    assert cache.get("SKU-GONE").catalog_status == "missing_from_listing"


def test_discover_category_aborts_cleanly_on_block_without_delisting():
    cache = ListingMemoryCache()
    client = FakeClient(
        {
            "https://www.lider.cl/search?q=lacteos&page=1": {
                "max_page": 2,
                "products": [ProductRecord(sku="SKU-1", name="Leche 1 L", price_current=1000, in_stock=True)],
            },
            "https://www.lider.cl/search?q=lacteos&page=2": BlockDetectedError("Bot challenge"),
        }
    )
    repo = FakeRepo()
    cat = {"id": 5, "supermarket_id": 1, "slug": "lacteos", "search_query": "lacteos", "start_url": "https://www.lider.cl/search?q=lacteos"}

    with pytest.raises(BlockDetectedError):
        _discover_category(client, repo, _make_cfg(), cat, threading.Event(), FakeAdapter(), "scraper_lider", cache)

    # Sweep-Complete Guard: must NOT mark unseen products as missing/delisted or mark category discovered
    assert repo.finalized == []
    assert repo.discovered_categories == []
