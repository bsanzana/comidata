"""End-to-end integration tests against postgres_dev (port 5435).

Uses isolated TEST-E2E-* SKUs and cleans up all created rows in a finally block.
"""

from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

psycopg = pytest.importorskip("psycopg")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from db.bootstrap import ensure_database_and_schema
from parsers import ProductRecord
from worker.analytics_engine import recompute_product_price_stats
from worker.db_repo import WorkerRepository
from worker.listing_cache import ListingMemoryCache, compute_meta_hash, compute_price_hash

DEV_DSN = (
    os.getenv("TEST_DATABASE_URL")
    or os.getenv("DATABASE_URL")
    or "postgresql://bass:supermercados@localhost:5435/supermercados"
)


def _pg_dev_available() -> bool:
    try:
        with psycopg.connect(DEV_DSN, connect_timeout=2):
            return True
    except Exception:
        return False


@pytest.mark.skipif(not _pg_dev_available(), reason="postgres_dev (localhost:5435) is not running")
def test_full_pipeline_lifecycle_on_postgres_dev():
    # 1. Idempotent bootstrap (run twice)
    ensure_database_and_schema(DEV_DSN)
    ensure_database_and_schema(DEV_DSN)

    repo = WorkerRepository(DEV_DSN, min_size=1, max_size=4)
    sku_a = "TEST-E2E-PROTEIN-001"
    sku_b = "TEST-E2E-PROTEIN-002"
    cat_slug = "test-e2e-cat"

    with psycopg.connect(DEV_DSN) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM supermarkets WHERE slug = 'lider'")
            supermarket_id = int(cur.fetchone()[0])

    created_ids: list[int] = []
    try:
        now = datetime.now(timezone.utc)
        rec_a = ProductRecord(
            sku=sku_a,
            name="Yogurt High Protein Natural 200 g",
            brand="TestBrand",
            price_current=2000,
            price_normal=2000,
            in_stock=True,
            url="https://www.lider.cl/ip/test-e2e-001",
            image_url="https://img.test/001.jpg",
            price_observed_at=now.isoformat(),
            stock_observed_at=now.isoformat(),
        )
        pid_a = repo.upsert_listing_product(supermarket_id, cat_slug, rec_a)
        assert pid_a is not None
        created_ids.append(pid_a)

        rec_b = ProductRecord(
            sku=sku_b,
            name="Leche Proteica 1 L",
            brand="TestBrand",
            price_current=1800,
            price_normal=1800,
            in_stock=True,
            url="https://www.lider.cl/ip/test-e2e-002",
            image_url="https://img.test/002.jpg",
            price_observed_at=now.isoformat(),
            stock_observed_at=now.isoformat(),
        )
        pid_b = repo.upsert_listing_product(supermarket_id, cat_slug, rec_b)
        assert pid_b is not None
        created_ids.append(pid_b)

        # 2. RAM cache load + O(1) unchanged classification + batch touch (0 new price_history rows)
        cache = ListingMemoryCache()
        cache.load(repo.load_supermarket_hash_map(supermarket_id))
        ph_a = compute_price_hash(2000, 2000, True)
        mh_a = compute_meta_hash(rec_a.name, 200.0, "g", rec_a.url, rec_a.image_url)
        assert cache.classify(sku_a, ph_a, mh_a, now=now) == "unchanged"

        touched = repo.batch_touch_unchanged_skus(supermarket_id, [sku_a])
        assert touched == 1

        with psycopg.connect(DEV_DSN) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM price_history WHERE product_id = %s", (pid_a,))
                assert cur.fetchone()[0] == 1

                # Seed 50 days of historical price at $2000 so 60d stats have valid history
                cur.execute("DELETE FROM price_history WHERE product_id = %s", (pid_a,))
                for days_ago in (50, 35, 20, 10):
                    cur.execute(
                        """
                        INSERT INTO price_history (product_id, price_current, price_normal, in_stock, recorded_at)
                        VALUES (%s, 2000, 2000, TRUE, %s)
                        """,
                        (pid_a, now - timedelta(days=days_ago)),
                    )
                # Mark ocr_status='done' and scrape_status='details_ok' so alerts & spec tracking fire
                cur.execute(
                    """
                    UPDATE products
                    SET scrape_status = 'details_ok', ocr_status = 'done',
                        price_updated_at = %s
                    WHERE id = %s
                    """,
                    (now - timedelta(days=10), pid_a),
                )
            conn.commit()

        # 3. Periodic weekly snapshot inserts 1 heartbeat row since last row is 10d old
        snaps = repo.record_periodic_price_snapshots(supermarket_id, [sku_a], snapshot_interval_days=7)
        assert snaps == 1

        # 4. Real 20% price drop -> is_real_deal = True + alert
        rec_a_deal = ProductRecord(
            sku=sku_a,
            name="Yogurt High Protein Natural 200 g",
            brand="TestBrand",
            price_current=1590,
            price_normal=2000,
            in_stock=True,
            url="https://www.lider.cl/ip/test-e2e-001",
            image_url="https://img.test/001.jpg",
            price_observed_at=(now + timedelta(minutes=1)).isoformat(),
            stock_observed_at=(now + timedelta(minutes=1)).isoformat(),
        )
        repo.upsert_listing_product(supermarket_id, cat_slug, rec_a_deal)

        with psycopg.connect(DEV_DSN) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT is_real_deal, is_inflated_discount, median_price_60d FROM product_price_stats WHERE product_id = %s",
                    (pid_a,),
                )
                is_deal, is_inflated, med60 = cur.fetchone()
                assert is_deal is True
                assert is_inflated is False
                assert float(med60) == 2000.0

                cur.execute(
                    "SELECT COUNT(*) FROM product_alerts WHERE product_id = %s AND alert_type IN ('real_deal', 'all_time_low_60d')",
                    (pid_a,),
                )
                assert cur.fetchone()[0] == 1

        # 5. Inflated discount check: price returns to $2000 with fake price_normal=$2600
        with psycopg.connect(DEV_DSN) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE products SET price_current = 2000, price_normal = 2600 WHERE id = %s",
                    (pid_a,),
                )
                st = recompute_product_price_stats(cur, pid_a, emit_alert=False)
                assert st is not None
                assert st.is_inflated_discount is True
                assert st.is_real_deal is False
            conn.commit()

        # 6. Shrinkflation: net content drops 200 g -> 160 g at same $2000 price
        rec_a_shrink = ProductRecord(
            sku=sku_a,
            name="Yogurt High Protein Natural 160 g",
            brand="TestBrand",
            price_current=2000,
            price_normal=2000,
            in_stock=True,
            url="https://www.lider.cl/ip/test-e2e-001",
            image_url="https://img.test/001.jpg",
            price_observed_at=(now + timedelta(minutes=2)).isoformat(),
            stock_observed_at=(now + timedelta(minutes=2)).isoformat(),
        )
        repo.upsert_listing_product(supermarket_id, cat_slug, rec_a_shrink)

        with psycopg.connect(DEV_DSN) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) FROM product_alerts WHERE product_id = %s AND alert_type = 'shrinkflation_net'",
                    (pid_a,),
                )
                assert cur.fetchone()[0] == 1

        # 7. Delisted lifecycle: 2 clean sweeps where only sku_b is seen -> sku_a becomes delisted
        sweep1 = repo.finalize_category_sweep(supermarket_id, cat_slug, [sku_b], delist_threshold=2)
        assert sweep1["missing"] == 1
        assert sweep1["delisted"] == 0

        sweep2 = repo.finalize_category_sweep(supermarket_id, cat_slug, [sku_b], delist_threshold=2)
        assert sweep2["delisted"] == 1
        assert sku_a in sweep2["delisted_skus"]

        with psycopg.connect(DEV_DSN) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT catalog_status, in_stock FROM products WHERE id = %s", (pid_a,))
                status, in_stock = cur.fetchone()
                assert status == "delisted"
                assert in_stock is False

        # Reappearance resurrects product
        repo.upsert_listing_product(supermarket_id, cat_slug, rec_a_shrink)
        with psycopg.connect(DEV_DSN) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT catalog_status, missed_sweeps FROM products WHERE id = %s", (pid_a,))
                status, missed = cur.fetchone()
                assert status == "active"
                assert missed == 0
                cur.execute(
                    "SELECT COUNT(*) FROM product_alerts WHERE product_id = %s AND alert_type = 'resurrected'",
                    (pid_a,),
                )
                assert cur.fetchone()[0] == 1
    finally:
        if created_ids:
            with psycopg.connect(DEV_DSN) as conn:
                with conn.cursor() as cur:
                    cur.execute("DELETE FROM products WHERE id = ANY(%s)", (created_ids,))
                conn.commit()
        repo.close()
