"""Unit tests for the thread-safe dual-hash in-memory listing cache."""

from __future__ import annotations

import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from worker.listing_cache import (
    CachedSkuState,
    ListingMemoryCache,
    compute_ingredients_hash,
    compute_meta_hash,
    compute_price_hash,
)


def test_price_hash_is_deterministic_and_sensitive_to_commercial_changes():
    h1 = compute_price_hash(1990, 2490, True)
    h2 = compute_price_hash(1990, 2490, True)
    assert h1 == h2
    assert len(h1) == 16  # 8-byte blake2b hex

    # Price change -> different hash
    assert compute_price_hash(1890, 2490, True) != h1
    # Normal price (offer) change -> different hash
    assert compute_price_hash(1990, 2990, True) != h1
    # Stock change -> different hash
    assert compute_price_hash(1990, 2490, False) != h1
    # Missing normal price falls back to current price consistently
    assert compute_price_hash(1990, None, True) == compute_price_hash(1990, 1990, True)


def test_meta_hash_normalizes_whitespace_and_detects_packaging_changes():
    h1 = compute_meta_hash("Yogurt  Proteina 150 g", 150.0, "g", "https://example.cl/p/1", "https://img/1.jpg")
    h2 = compute_meta_hash("yogurt proteina 150 g", 150, "G", "https://example.cl/p/1", "https://img/1.jpg")
    assert h1 == h2

    # Shrinkflation in net content -> different meta hash
    assert compute_meta_hash("Yogurt Proteina 140 g", 140.0, "g", "https://example.cl/p/1", "https://img/1.jpg") != h1
    # Packaging image change -> different meta hash
    assert compute_meta_hash("Yogurt Proteina 150 g", 150.0, "g", "https://example.cl/p/1", "https://img/2.jpg") != h1


def test_ingredients_hash_ignores_accents_and_casing():
    h1 = compute_ingredients_hash("Leche descremada, Proteína de suero, Azúcar.")
    h2 = compute_ingredients_hash("  leche   descremada, proteina de suero, azucar. ")
    assert h1 is not None
    assert h1 == h2
    assert compute_ingredients_hash("   ") is None


def test_classify_all_transitions_and_weekly_snapshot():
    cache = ListingMemoryCache()
    now = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)
    p_hash = compute_price_hash(1500, 1800, True)
    m_hash = compute_meta_hash("Leche Proteina 1 L", 1000, "ml", "https://lider.cl/1", "https://img/1.jpg")

    cache.load(
        [
            {
                "id": 10,
                "sku": "SKU-FRESH",
                "price_hash": p_hash,
                "meta_hash": m_hash,
                "catalog_status": "active",
                "last_price_history_at": now - timedelta(days=2),
            },
            {
                "id": 11,
                "sku": "SKU-OLD-SNAP",
                "price_hash": p_hash,
                "meta_hash": m_hash,
                "catalog_status": "active",
                "last_price_history_at": now - timedelta(days=8),
            },
            {
                "id": 12,
                "sku": "SKU-DELISTED",
                "price_hash": p_hash,
                "meta_hash": m_hash,
                "catalog_status": "delisted",
                "last_price_history_at": now - timedelta(days=15),
            },
        ]
    )

    assert cache.classify("SKU-NEW", p_hash, m_hash, now=now) == "new"
    assert cache.classify("SKU-FRESH", p_hash, m_hash, now=now) == "unchanged"
    assert cache.classify("SKU-OLD-SNAP", p_hash, m_hash, now=now) == "unchanged_needs_snapshot"
    assert cache.classify("SKU-DELISTED", p_hash, m_hash, now=now) == "resurrected"

    p_hash_2 = compute_price_hash(1390, 1800, True)
    m_hash_2 = compute_meta_hash("Leche Proteina 900 ml", 900, "ml", "https://lider.cl/1", "https://img/1.jpg")
    assert cache.classify("SKU-FRESH", p_hash_2, m_hash, now=now) == "price_changed"
    assert cache.classify("SKU-FRESH", p_hash, m_hash_2, now=now) == "meta_changed"
    assert cache.classify("SKU-FRESH", p_hash_2, m_hash_2, now=now) == "both_changed"

    # After recording weekly snapshot, SKU-OLD-SNAP becomes unchanged
    cache.mark_snapshot_recorded(["SKU-OLD-SNAP"], now)
    assert cache.classify("SKU-OLD-SNAP", p_hash, m_hash, now=now) == "unchanged"


def test_listing_cache_thread_safety():
    cache = ListingMemoryCache()
    errors: list[Exception] = []

    def worker(tid: int) -> None:
        try:
            for i in range(200):
                sku = f"SKU-{tid}-{i}"
                ph = compute_price_hash(1000 + i, 1200 + i, True)
                mh = compute_meta_hash(f"Prod {i}", 100, "g", f"u/{i}", f"img/{i}")
                cache.update(sku, CachedSkuState(product_id=i, price_hash=ph, meta_hash=mh))
                assert cache.classify(sku, ph, mh, snapshot_interval_days=0) == "unchanged"
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(t,)) for t in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    assert len(cache) == 800
