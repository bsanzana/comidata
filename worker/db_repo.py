"""PostgreSQL repository with SKIP LOCKED queues for parallel worker lanes."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
from typing import Any

logger = logging.getLogger("worker.db_repo")

try:
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool
except ImportError:  # pragma: no cover
    dict_row = None  # type: ignore[assignment]
    ConnectionPool = None  # type: ignore[assignment,misc]

from parsers import ProductRecord, build_canonical_key, parse_net_content
from worker.analytics_engine import (
    SpecSnapshot,
    detect_shrinkflation,
    insert_dedup_alert,
    recompute_product_price_stats,
    refresh_protein_benchmarks,
)
from worker.listing_cache import (
    compute_ingredients_hash,
    compute_meta_hash,
    compute_price_hash,
)
from worker.nutrition_parser import (
    compute_caloric_efficiency,
    compute_protein_economics,
    compute_protein_economics_detailed,
    parse_nutrition_from_structured,
)
from worker.nutrition_enrichment import (
    evaluate_product_culinary_profile,
    extract_extra_nutrients_from_raw_table,
)
from worker.protein_quality import evaluate_protein_quality


def _parse_obs_dt(raw: str | datetime | None) -> datetime | None:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw if raw.tzinfo is not None else raw.replace(tzinfo=timezone.utc)
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _should_accept_observation(
    obs_dt: datetime | None,
    existing_dt: datetime | None,
    has_existing_value: bool,
) -> bool:
    """Return True if a new observation should replace the stored value and timestamp."""
    if obs_dt is not None:
        if existing_dt is None:
            return True
        return obs_dt >= existing_dt
    # Legacy caller without observation timestamp: only fill missing value, never overwrite dated one
    return not has_existing_value and existing_dt is None


def _has_usable_protein(nf: dict[str, Any] | None) -> bool:
    if not nf:
        return False
    p100 = nf.get("protein_g_per_100")
    psrv = nf.get("protein_g_per_serving")
    return (p100 is not None and float(p100) >= 0) or (psrv is not None and float(psrv) >= 0)


class WorkerRepository:
    def __init__(
        self,
        dsn: str,
        min_size: int = 2,
        max_size: int = 10,
        alert_webhook_url: str | None = None,
    ) -> None:
        self.alert_webhook_url = alert_webhook_url
        self.pool = ConnectionPool(
            conninfo=dsn,
            min_size=min_size,
            max_size=max_size,
            kwargs={"row_factory": dict_row},
        )

    def close(self) -> None:
        self.pool.close()

    def update_worker_status(
        self,
        worker_name: str,
        state: str,
        current_task: str | None = None,
        last_error: str | None = None,
        items_delta: int = 0,
        cooldown_until: datetime | None = None,
        current_product_id: int | None = None,
    ) -> None:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO worker_status (
                        worker_name, state, current_task, last_error, items_processed,
                        cooldown_until, current_product_id, heartbeat_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())
                    ON CONFLICT (worker_name) DO UPDATE SET
                        state = EXCLUDED.state,
                        current_task = EXCLUDED.current_task,
                        last_error = EXCLUDED.last_error,
                        items_processed = worker_status.items_processed + EXCLUDED.items_processed,
                        cooldown_until = EXCLUDED.cooldown_until,
                        current_product_id = EXCLUDED.current_product_id,
                        heartbeat_at = NOW()
                    """,
                    (
                        worker_name,
                        state,
                        current_task,
                        last_error,
                        items_delta,
                        cooldown_until,
                        current_product_id,
                    ),
                )
            conn.commit()

    def record_pipeline_event(
        self,
        lane: str,
        event_type: str,
        message: str,
        product_id: int | None = None,
        sku: str | None = None,
        product_name: str | None = None,
    ) -> None:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO pipeline_events (lane, event_type, product_id, sku, product_name, message)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (lane, event_type, product_id, sku, product_name, message[:500]),
                )
                cur.execute(
                    """
                    DELETE FROM pipeline_events
                    WHERE id <= (
                        SELECT id FROM pipeline_events ORDER BY id DESC OFFSET 500 LIMIT 1
                    )
                    """
                )
            conn.commit()

    def get_active_categories(self, supermarket_slug: str = "lider") -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT c.*, s.slug AS supermarket_slug, s.base_url
                    FROM categories c
                    JOIN supermarkets s ON s.id = c.supermarket_id
                    WHERE s.slug = %s AND c.is_active = TRUE
                    ORDER BY c.last_discovered_at ASC NULLS FIRST, c.id ASC
                    """,
                    (supermarket_slug,),
                )
                return list(cur.fetchall())

    def mark_category_discovered(self, category_id: int) -> None:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE categories SET last_discovered_at = NOW() WHERE id = %s",
                    (category_id,),
                )
            conn.commit()

    def refresh_benchmarks(self) -> dict[str, float]:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                res = refresh_protein_benchmarks(cur)
            conn.commit()
            return res

    def _emit_shrinkflation_if_any(
        self,
        cur: Any,
        product_id: int,
        product_name: str,
        old_spec: SpecSnapshot,
        new_spec: SpecSnapshot,
    ) -> None:
        for ev in detect_shrinkflation(product_name, old_spec, new_spec):
            insert_dedup_alert(
                cur,
                product_id=product_id,
                alert_type=ev.alert_type,
                severity=ev.severity,
                title=ev.title,
                details=ev.details,
                dedup_key=f"{ev.alert_type}:{product_id}:{ev.dedup_suffix}",
                webhook_url=self.alert_webhook_url,
            )

    def load_supermarket_hash_map(self, supermarket_id: int) -> list[dict[str, Any]]:
        """Load lightweight SKU -> hash/lifecycle rows into RAM before a sweep."""
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT
                        p.id,
                        p.sku,
                        p.price_hash,
                        p.meta_hash,
                        p.catalog_status,
                        ph.last_price_history_at
                    FROM products p
                    LEFT JOIN LATERAL (
                        SELECT MAX(recorded_at) AS last_price_history_at
                        FROM price_history
                        WHERE product_id = p.id
                    ) ph ON TRUE
                    WHERE p.supermarket_id = %s
                    """,
                    (supermarket_id,),
                )
                return list(cur.fetchall())

    def batch_touch_unchanged_skus(self, supermarket_id: int, skus: list[str]) -> int:
        """Single-query heartbeat for unchanged SKUs to preserve price/stock freshness."""
        if not skus:
            return 0
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE products
                    SET last_seen_at = NOW(),
                        price_updated_at = CASE
                            WHEN price_current IS NOT NULL THEN NOW()
                            ELSE price_updated_at
                        END,
                        stock_checked_at = CASE
                            WHEN in_stock IS NOT NULL THEN NOW()
                            ELSE stock_checked_at
                        END,
                        missed_sweeps = 0,
                        catalog_status = 'active',
                        delisted_at = NULL,
                        updated_at = NOW()
                    WHERE supermarket_id = %s AND sku = ANY(%s)
                    """,
                    (supermarket_id, skus),
                )
                count = int(cur.rowcount or 0)
            conn.commit()
            return count

    def record_periodic_price_snapshots(
        self,
        supermarket_id: int,
        skus: list[str],
        snapshot_interval_days: int = 7,
    ) -> int:
        """Insert periodic heartbeat points in price_history so 60d stats stay grounded."""
        if not skus:
            return 0
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO price_history (product_id, price_current, price_normal, in_stock, recorded_at)
                    SELECT p.id, p.price_current, p.price_normal, p.in_stock, NOW()
                    FROM products p
                    WHERE p.supermarket_id = %s
                      AND p.sku = ANY(%s)
                      AND p.price_current IS NOT NULL
                      AND p.price_current > 0
                      AND NOT EXISTS (
                          SELECT 1
                          FROM price_history ph
                          WHERE ph.product_id = p.id
                            AND ph.recorded_at >= NOW() - make_interval(days => %s)
                      )
                    """,
                    (supermarket_id, skus, max(1, int(snapshot_interval_days))),
                )
                inserted = int(cur.rowcount or 0)
            conn.commit()
            return inserted

    def finalize_category_sweep(
        self,
        supermarket_id: int,
        category_slug: str,
        seen_skus: list[str],
        *,
        delist_threshold: int = 2,
    ) -> dict[str, Any]:
        """Increment missed_sweeps for unseen SKUs after a clean full category sweep."""
        if not seen_skus:
            return {"missing": 0, "delisted": 0, "delisted_skus": [], "missing_skus": []}

        threshold = max(1, int(delist_threshold))
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE products
                    SET missed_sweeps = missed_sweeps + 1,
                        catalog_status = CASE
                            WHEN missed_sweeps + 1 >= %s THEN 'delisted'
                            ELSE 'missing_from_listing'
                        END,
                        in_stock = CASE
                            WHEN missed_sweeps + 1 >= %s THEN FALSE
                            ELSE in_stock
                        END,
                        delisted_at = CASE
                            WHEN missed_sweeps + 1 >= %s THEN COALESCE(delisted_at, NOW())
                            ELSE delisted_at
                        END,
                        updated_at = NOW()
                    WHERE supermarket_id = %s
                      AND category_slug = %s
                      AND catalog_status <> 'delisted'
                      AND NOT (sku = ANY(%s))
                    RETURNING id, sku, name, catalog_status, ocr_status, missed_sweeps
                    """,
                    (threshold, threshold, threshold, supermarket_id, category_slug, seen_skus),
                )
                affected = list(cur.fetchall())
                delisted_skus: list[str] = []
                missing_skus: list[str] = []
                for row in affected:
                    if row["catalog_status"] == "delisted":
                        delisted_skus.append(str(row["sku"]))
                        if row.get("ocr_status") == "done":
                            dedup_key = f"delisted:{row['id']}:{datetime.now(timezone.utc).strftime('%Y-%W')}"
                            cur.execute(
                                """
                                INSERT INTO product_alerts (
                                    product_id, alert_type, severity, title, details, dedup_key
                                ) VALUES (%s, 'delisted', 'info', %s, %s::jsonb, %s)
                                ON CONFLICT (dedup_key) DO NOTHING
                                """,
                                (
                                    int(row["id"]),
                                    f"Producto no disponible en catálogo: {row['name']}",
                                    json.dumps(
                                        {
                                            "reason": "missed_sweeps",
                                            "missed_sweeps": int(row["missed_sweeps"]),
                                            "category_slug": category_slug,
                                        }
                                    ),
                                    dedup_key,
                                ),
                            )
                    else:
                        missing_skus.append(str(row["sku"]))
            conn.commit()
            return {
                "missing": len(missing_skus),
                "delisted": len(delisted_skus),
                "delisted_skus": delisted_skus,
                "missing_skus": missing_skus,
            }

    def _record_spec_snapshot(
        self,
        cur: Any,
        product_id: int,
        *,
        net_content_value: float | None,
        net_content_unit: str | None,
        protein_g_per_100: float | None = None,
        energy_kcal_per_100: float | None = None,
        price_current: int | None = None,
        ingredients: str | None = None,
        nutrition_source: str | None = None,
    ) -> None:
        """Insert a spec/formula snapshot if it differs from the latest recorded snapshot."""
        ing_hash = compute_ingredients_hash(ingredients)
        cur.execute(
            """
            SELECT net_content_value, net_content_unit, protein_g_per_100,
                   energy_kcal_per_100, ingredients_hash
            FROM product_spec_history
            WHERE product_id = %s
            ORDER BY recorded_at DESC, id DESC
            LIMIT 1
            """,
            (product_id,),
        )
        latest = cur.fetchone()
        if isinstance(latest, dict):
            lat_net = latest.get("net_content_value")
            lat_unit = latest.get("net_content_unit")
            lat_prot = latest.get("protein_g_per_100")
            lat_kcal = latest.get("energy_kcal_per_100")
            lat_ing = latest.get("ingredients_hash")
            same_net = (lat_net is None and net_content_value is None) or (
                lat_net is not None
                and net_content_value is not None
                and abs(float(lat_net) - float(net_content_value)) < 1e-3
            )
            same_unit = lat_unit == net_content_unit
            same_prot = (lat_prot is None and protein_g_per_100 is None) or (
                lat_prot is not None
                and protein_g_per_100 is not None
                and abs(float(lat_prot) - float(protein_g_per_100)) < 1e-3
            )
            same_kcal = (lat_kcal is None and energy_kcal_per_100 is None) or (
                lat_kcal is not None
                and energy_kcal_per_100 is not None
                and abs(float(lat_kcal) - float(energy_kcal_per_100)) < 1e-2
            )
            same_ing = lat_ing == ing_hash
            if same_net and same_unit and same_prot and same_kcal and same_ing:
                return

        cur.execute(
            """
            INSERT INTO product_spec_history (
                product_id, net_content_value, net_content_unit,
                protein_g_per_100, energy_kcal_per_100, price_current,
                ingredients_hash, nutrition_source, recorded_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NOW())
            """,
            (
                product_id,
                net_content_value,
                net_content_unit,
                protein_g_per_100,
                energy_kcal_per_100,
                price_current,
                ing_hash,
                nutrition_source,
            ),
        )

    def _recompute_product_nutrition_economics(self, cur: Any, product_id: int) -> None:
        """Recompute protein economics, caloric efficiency, and protein quality inside a transaction."""
        cur.execute(
            """
            SELECT name, category_slug, description, ingredients, specifications,
                   price_current, net_content_value, net_content_unit
            FROM products
            WHERE id = %s
            FOR UPDATE
            """,
            (product_id,),
        )
        prod = cur.fetchone()
        if not prod:
            return
        cur.execute(
            """
            SELECT protein_g_per_100, protein_g_per_serving,
                   energy_kcal_per_100, energy_kcal_per_serving,
                   saturated_fat_g_per_100, sugars_g_per_100, sodium_mg_per_100,
                   fiber_g_per_100, trans_fat_g_per_100, cholesterol_mg_per_100,
                   raw_table,
                   serving_size_value, serving_size_unit, servings_per_container, base_unit
            FROM nutrition_facts
            WHERE product_id = %s
            """,
            (product_id,),
        )
        nf = cur.fetchone()
        prot_per_100_kcal: float | None = None
        fiber_100: float | None = None
        trans_100: float | None = None
        if nf:
            ext = extract_extra_nutrients_from_raw_table(
                nf.get("raw_table") if isinstance(nf.get("raw_table"), dict) else None
            )
            fiber_100 = float(nf["fiber_g_per_100"]) if nf.get("fiber_g_per_100") is not None else ext.fiber_g_per_100
            trans_100 = float(nf["trans_fat_g_per_100"]) if nf.get("trans_fat_g_per_100") is not None else ext.trans_fat_g_per_100
            chol_100 = float(nf["cholesterol_mg_per_100"]) if nf.get("cholesterol_mg_per_100") is not None else ext.cholesterol_mg_per_100

            total_prot, clp_per_g, edible_res = compute_protein_economics_detailed(
                float(nf["protein_g_per_100"]) if nf.get("protein_g_per_100") is not None else None,
                float(prod["net_content_value"]) if prod.get("net_content_value") is not None else None,
                prod.get("price_current"),
                protein_g_per_serving=float(nf["protein_g_per_serving"]) if nf.get("protein_g_per_serving") is not None else None,
                serving_size_value=float(nf["serving_size_value"]) if nf.get("serving_size_value") is not None else None,
                servings_per_container=float(nf["servings_per_container"]) if nf.get("servings_per_container") is not None else None,
                base_unit=nf.get("base_unit"),
                net_content_unit=prod.get("net_content_unit"),
                serving_size_unit=nf.get("serving_size_unit"),
                name=prod.get("name"),
                category_slug=prod.get("category_slug"),
            )
            prot_kcal_pct, prot_per_100_kcal, kcal_for_20g = compute_caloric_efficiency(
                float(nf["protein_g_per_100"]) if nf.get("protein_g_per_100") is not None else None,
                float(nf["energy_kcal_per_100"]) if nf.get("energy_kcal_per_100") is not None else None,
                protein_g_per_serving=float(nf["protein_g_per_serving"]) if nf.get("protein_g_per_serving") is not None else None,
                energy_kcal_per_serving=float(nf["energy_kcal_per_serving"]) if nf.get("energy_kcal_per_serving") is not None else None,
            )
            cur.execute(
                """
                UPDATE nutrition_facts
                SET total_protein_g_package = %s,
                    clp_per_gram_protein = %s,
                    protein_kcal_pct = %s,
                    protein_per_100_kcal = %s,
                    kcal_for_20g_protein = %s,
                    edible_net_content_value = %s,
                    edible_net_content_unit = %s,
                    edible_content_source = %s,
                    edible_content_status = %s,
                    edible_yield_ratio = %s,
                    edible_yield_reason = %s,
                    fiber_g_per_100 = %s,
                    trans_fat_g_per_100 = %s,
                    cholesterol_mg_per_100 = %s
                WHERE product_id = %s
                """,
                (
                    total_prot,
                    clp_per_g,
                    prot_kcal_pct,
                    prot_per_100_kcal,
                    kcal_for_20g,
                    edible_res.value,
                    edible_res.unit,
                    edible_res.source,
                    edible_res.status,
                    edible_res.yield_ratio,
                    edible_res.reason,
                    fiber_100,
                    trans_100,
                    chol_100,
                    product_id,
                ),
            )

        quality = evaluate_protein_quality(
            name=prod.get("name"),
            ingredients=prod.get("ingredients"),
            description=prod.get("description"),
            specifications=prod.get("specifications") if isinstance(prod.get("specifications"), dict) else None,
            protein_g_per_100=float(nf["protein_g_per_100"]) if nf and nf.get("protein_g_per_100") is not None else None,
            sugars_g_per_100=float(nf["sugars_g_per_100"]) if nf and nf.get("sugars_g_per_100") is not None else None,
            protein_per_100_kcal=prot_per_100_kcal,
            base_unit=(nf.get("base_unit") if nf else None) or prod.get("net_content_unit"),
        )
        cur.execute(
            """
            UPDATE products
            SET protein_quality_tier = %s,
                is_fake_fit = %s,
                protein_quality_flags = %s::jsonb
            WHERE id = %s
            """,
            (quality.tier, quality.is_fake_fit, json.dumps(quality.flags), product_id),
        )

        culinary = evaluate_product_culinary_profile(
            name=prod.get("name"),
            category_slug=prod.get("category_slug"),
            ingredients=prod.get("ingredients"),
            energy_kcal_per_100=float(nf["energy_kcal_per_100"]) if nf and nf.get("energy_kcal_per_100") is not None else None,
            protein_g_per_100=float(nf["protein_g_per_100"]) if nf and nf.get("protein_g_per_100") is not None else None,
            saturated_fat_g_per_100=float(nf["saturated_fat_g_per_100"]) if nf and nf.get("saturated_fat_g_per_100") is not None else None,
            sugars_g_per_100=float(nf["sugars_g_per_100"]) if nf and nf.get("sugars_g_per_100") is not None else None,
            sodium_mg_per_100=float(nf["sodium_mg_per_100"]) if nf and nf.get("sodium_mg_per_100") is not None else None,
            fiber_g_per_100=fiber_100,
            trans_fat_g_per_100=trans_100,
            protein_per_100_kcal=prot_per_100_kcal,
            protein_quality_tier=quality.tier,
            is_fake_fit=quality.is_fake_fit,
        )
        cur.execute(
            """
            INSERT INTO product_culinary_profile (
                product_id, ingredient_key, flavor_profile,
                meal_occasions, culinary_roles, allergens,
                diet_flags, health_score, classification_source, updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, NOW())
            ON CONFLICT (product_id) DO UPDATE SET
                ingredient_key = EXCLUDED.ingredient_key,
                flavor_profile = EXCLUDED.flavor_profile,
                meal_occasions = EXCLUDED.meal_occasions,
                culinary_roles = EXCLUDED.culinary_roles,
                allergens = EXCLUDED.allergens,
                diet_flags = EXCLUDED.diet_flags,
                health_score = EXCLUDED.health_score,
                classification_source = EXCLUDED.classification_source,
                updated_at = NOW()
            WHERE product_culinary_profile.classification_source <> 'manual'
            """,
            (
                product_id,
                culinary.ingredient_key,
                culinary.flavor_profile,
                culinary.meal_occasions,
                culinary.culinary_roles,
                culinary.allergens,
                json.dumps(culinary.diet_flags),
                culinary.health_score,
                culinary.classification_source,
            ),
        )

    def upsert_listing_product(
        self,
        supermarket_id: int,
        category_slug: str,
        record: ProductRecord,
    ) -> int | None:
        if not record.sku or not record.name:
            return None

        net_val, net_unit = parse_net_content(record.name, record.unit_price, price_current=record.price_current)
        canonical_key = build_canonical_key(record.brand, record.name, net_val, net_unit)
        price_current = int(record.price_current) if record.price_current is not None and record.price_current > 0 else None
        price_normal = int(record.price_normal) if record.price_normal is not None and record.price_normal > 0 else price_current
        price_obs_dt = _parse_obs_dt(record.price_observed_at)
        stock_obs_dt = _parse_obs_dt(record.stock_observed_at)
        new_ean = record.ean
        new_price_hash = compute_price_hash(price_current, price_normal, record.in_stock)
        new_meta_hash = compute_meta_hash(record.name, net_val, net_unit, record.url, record.image_url)

        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, ean, name, url, image_url, price_current, price_normal, price_updated_at,
                           in_stock, stock_checked_at, net_content_value, net_content_unit,
                           scrape_status, ocr_status, catalog_status, meta_hash, ingredients
                    FROM products
                    WHERE supermarket_id = %s AND sku = %s
                    FOR UPDATE
                    """,
                    (supermarket_id, record.sku),
                )
                existing = cur.fetchone()

                if existing is None:
                    cur.execute(
                        """
                        INSERT INTO products (
                            supermarket_id, sku, ean, canonical_key, name, brand, category_slug,
                            category_path, department, url, image_url,
                            net_content_value, net_content_unit,
                            price_current, price_normal, unit_price, in_stock,
                            price_updated_at, stock_checked_at,
                            catalog_status, last_seen_at, missed_sweeps, delisted_at,
                            price_hash, meta_hash, updated_at
                        ) VALUES (
                            %s, %s, %s, %s, %s, %s, %s,
                            %s::jsonb, %s, %s, %s,
                            %s, %s,
                            %s, %s, %s, %s,
                            %s, %s,
                            'active', NOW(), 0, NULL,
                            %s, %s, NOW()
                        )
                        RETURNING id
                        """,
                        (
                            supermarket_id,
                            record.sku,
                            new_ean,
                            canonical_key,
                            record.name,
                            record.brand,
                            category_slug,
                            json.dumps(record.category_path or []),
                            record.department,
                            record.url,
                            record.image_url,
                            net_val,
                            net_unit,
                            price_current,
                            price_normal,
                            record.unit_price,
                            record.in_stock,
                            price_obs_dt if price_current is not None else None,
                            stock_obs_dt if record.in_stock is not None else None,
                            new_price_hash,
                            new_meta_hash,
                        ),
                    )
                    product_id = int(cur.fetchone()["id"])
                    if price_current is not None:
                        cur.execute(
                            """
                            INSERT INTO price_history (product_id, price_current, price_normal, in_stock, recorded_at)
                            VALUES (%s, %s, %s, %s, COALESCE(%s, NOW()))
                            """,
                            (product_id, price_current, price_normal, record.in_stock, price_obs_dt),
                        )
                    conn.commit()
                    return product_id

                product_id = int(existing["id"])
                existing_ean = existing["ean"]
                effective_ean = existing_ean
                if existing_ean is None and new_ean is not None:
                    effective_ean = new_ean
                elif existing_ean is not None and new_ean is not None and existing_ean != new_ean:
                    logger.warning(
                        "EAN conflict in listing for product %s (%s): kept %s, ignored %s",
                        product_id,
                        record.sku,
                        existing_ean,
                        new_ean,
                    )
                    cur.execute(
                        """
                        INSERT INTO pipeline_events (lane, event_type, product_id, sku, product_name, message)
                        VALUES ('scraper_lane', 'ean_conflict', %s, %s, %s, %s)
                        """,
                        (product_id, record.sku, record.name, f"Conflicto EAN en listado: {existing_ean} vs {new_ean}"),
                    )

                accept_price = price_current is not None and _should_accept_observation(
                    price_obs_dt,
                    existing["price_updated_at"],
                    existing["price_current"] is not None,
                )
                eff_price = price_current if accept_price else existing["price_current"]
                eff_price_normal = price_normal if accept_price else existing.get("price_normal")
                eff_price_dt = price_obs_dt if accept_price else existing["price_updated_at"]

                accept_stock = record.in_stock is not None and _should_accept_observation(
                    stock_obs_dt,
                    existing["stock_checked_at"],
                    existing["in_stock"] is not None,
                )
                eff_stock = record.in_stock if accept_stock else existing["in_stock"]
                eff_stock_dt = stock_obs_dt if accept_stock else existing["stock_checked_at"]

                old_net_val = float(existing["net_content_value"]) if existing["net_content_value"] is not None else None
                old_net_unit = existing["net_content_unit"]
                net_changed = (
                    (net_val is not None and (old_net_val is None or abs(net_val - old_net_val) > 1e-3))
                    or (net_unit is not None and net_unit != old_net_unit)
                )
                image_changed = (
                    record.image_url is not None
                    and existing.get("image_url") is not None
                    and record.image_url != existing.get("image_url")
                )

                # Snapshot previous spec before overwriting net content or re-queuing details
                if existing["scrape_status"] == "details_ok" and (net_changed or image_changed):
                    cur.execute(
                        "SELECT protein_g_per_100, energy_kcal_per_100, source FROM nutrition_facts WHERE product_id = %s",
                        (product_id,),
                    )
                    nf_prev = cur.fetchone() or {}
                    self._record_spec_snapshot(
                        cur,
                        product_id,
                        net_content_value=old_net_val,
                        net_content_unit=old_net_unit,
                        protein_g_per_100=float(nf_prev["protein_g_per_100"]) if nf_prev.get("protein_g_per_100") is not None else None,
                        energy_kcal_per_100=float(nf_prev["energy_kcal_per_100"]) if nf_prev.get("energy_kcal_per_100") is not None else None,
                        price_current=existing.get("price_current"),
                        ingredients=existing.get("ingredients"),
                        nutrition_source=nf_prev.get("source"),
                    )

                reactivate_detail = (
                    (
                        existing["scrape_status"] in ("detail_invalid", "detail_retry_exhausted")
                        and record.url is not None
                        and record.url != existing["url"]
                    )
                    or (
                        existing["scrape_status"] == "details_ok"
                        and (net_changed or image_changed)
                    )
                )

                eff_price_hash = compute_price_hash(eff_price, eff_price_normal, eff_stock)
                eff_net_val = net_val if net_val is not None else old_net_val
                eff_net_unit = net_unit if net_unit is not None else old_net_unit
                eff_url = record.url or existing["url"]
                eff_img = record.image_url or existing.get("image_url")
                eff_meta_hash = compute_meta_hash(record.name, eff_net_val, eff_net_unit, eff_url, eff_img)

                was_delisted = existing.get("catalog_status") == "delisted"

                cur.execute(
                    """
                    UPDATE products
                    SET ean = %s,
                        canonical_key = COALESCE(%s, canonical_key),
                        name = %s,
                        brand = COALESCE(%s, brand),
                        category_slug = %s,
                        category_path = CASE
                            WHEN jsonb_array_length(%s::jsonb) > 0 THEN %s::jsonb
                            ELSE category_path
                        END,
                        department = COALESCE(%s, department),
                        url = COALESCE(%s, url),
                        image_url = COALESCE(%s, image_url),
                        net_content_value = COALESCE(%s, net_content_value),
                        net_content_unit = COALESCE(%s, net_content_unit),
                        price_current = %s,
                        price_normal = COALESCE(%s, price_normal),
                        unit_price = COALESCE(%s, unit_price),
                        in_stock = %s,
                        price_updated_at = %s,
                        stock_checked_at = %s,
                        catalog_status = 'active',
                        last_seen_at = NOW(),
                        missed_sweeps = 0,
                        delisted_at = NULL,
                        price_hash = %s,
                        meta_hash = %s,
                        scrape_status = CASE WHEN %s THEN 'pending_details' ELSE scrape_status END,
                        detail_attempts = CASE WHEN %s THEN 0 ELSE detail_attempts END,
                        detail_retry_at = CASE WHEN %s THEN NULL ELSE detail_retry_at END,
                        updated_at = NOW()
                    WHERE id = %s
                    """,
                    (
                        effective_ean,
                        canonical_key,
                        record.name,
                        record.brand,
                        category_slug,
                        json.dumps(record.category_path or []),
                        json.dumps(record.category_path or []),
                        record.department,
                        record.url,
                        record.image_url,
                        net_val,
                        net_unit,
                        eff_price,
                        eff_price_normal,
                        record.unit_price,
                        eff_stock,
                        eff_price_dt,
                        eff_stock_dt,
                        eff_price_hash,
                        eff_meta_hash,
                        reactivate_detail,
                        reactivate_detail,
                        reactivate_detail,
                        product_id,
                    ),
                )

                if was_delisted and existing.get("ocr_status") == "done":
                    dedup_key = f"resurrected:{product_id}:{datetime.now(timezone.utc).strftime('%Y-%W')}"
                    cur.execute(
                        """
                        INSERT INTO product_alerts (
                            product_id, alert_type, severity, title, details, dedup_key
                        ) VALUES (%s, 'resurrected', 'info', %s, %s::jsonb, %s)
                        ON CONFLICT (dedup_key) DO NOTHING
                        """,
                        (
                            product_id,
                            f"Producto volvió a estar disponible: {record.name}",
                            json.dumps({"price_current": eff_price, "url": eff_url}),
                            dedup_key,
                        ),
                    )

                if accept_price and price_current is not None and existing.get("price_current") != price_current:
                    cur.execute(
                        """
                        INSERT INTO price_history (product_id, price_current, price_normal, in_stock, recorded_at)
                        VALUES (%s, %s, %s, %s, COALESCE(%s, NOW()))
                        """,
                        (product_id, price_current, price_normal, eff_stock, price_obs_dt),
                    )
                    recompute_product_price_stats(
                        cur,
                        product_id,
                        emit_alert=True,
                        webhook_url=self.alert_webhook_url,
                    )

                if net_changed and old_net_val is not None and eff_net_val is not None:
                    self._emit_shrinkflation_if_any(
                        cur,
                        product_id,
                        record.name,
                        SpecSnapshot(
                            net_content_value=old_net_val,
                            net_content_unit=old_net_unit,
                            price_current=existing.get("price_current"),
                        ),
                        SpecSnapshot(
                            net_content_value=eff_net_val,
                            net_content_unit=eff_net_unit,
                            price_current=eff_price,
                        ),
                    )

                if (accept_price and existing["price_current"] != price_current) or net_changed:
                    self._recompute_product_nutrition_economics(cur, product_id)

            conn.commit()
            return product_id

    def claim_pending_detail_product(self, supermarket_id: int) -> dict[str, Any] | None:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    WITH candidate AS (
                        SELECT id
                        FROM products
                        WHERE supermarket_id = %s
                          AND scrape_status = 'pending_details'
                          AND url IS NOT NULL
                          AND (detail_retry_at IS NULL OR detail_retry_at <= NOW())
                        ORDER BY id ASC
                        LIMIT 1
                        FOR UPDATE SKIP LOCKED
                    )
                    UPDATE products p
                    SET scrape_status = 'fetching_details', updated_at = NOW()
                    FROM candidate
                    WHERE p.id = candidate.id
                    RETURNING p.id, p.sku, p.name, p.url
                    """,
                    (supermarket_id,),
                )
                row = cur.fetchone()
            conn.commit()
            return row

    def release_detail_product(self, product_id: int) -> None:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE products
                    SET scrape_status = 'pending_details', updated_at = NOW()
                    WHERE id = %s AND scrape_status = 'fetching_details'
                    """,
                    (product_id,),
                )
            conn.commit()

    def mark_detail_invalid(self, product_id: int, reason: str, *, mark_delisted: bool = False) -> None:
        is_delisted = mark_delisted or any(code in reason for code in ("HTTP 404", "HTTP 410"))
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE products
                    SET scrape_status = 'detail_invalid',
                        catalog_status = CASE WHEN %s THEN 'delisted' ELSE catalog_status END,
                        in_stock = CASE WHEN %s THEN FALSE ELSE in_stock END,
                        delisted_at = CASE WHEN %s THEN COALESCE(delisted_at, NOW()) ELSE delisted_at END,
                        last_error = %s,
                        updated_at = NOW()
                    WHERE id = %s
                    RETURNING id, name, ocr_status
                    """,
                    (is_delisted, is_delisted, is_delisted, reason[:500], product_id),
                )
                row = cur.fetchone()
                if is_delisted and row and row.get("ocr_status") == "done":
                    dedup_key = f"delisted:{product_id}:{datetime.now(timezone.utc).strftime('%Y-%W')}"
                    cur.execute(
                        """
                        INSERT INTO product_alerts (
                            product_id, alert_type, severity, title, details, dedup_key
                        ) VALUES (%s, 'delisted', 'info', %s, %s::jsonb, %s)
                        ON CONFLICT (dedup_key) DO NOTHING
                        """,
                        (
                            product_id,
                            f"Producto caído en supermercado: {row['name']}",
                            json.dumps({"reason": reason[:200]}),
                            dedup_key,
                        ),
                    )
            conn.commit()

    def schedule_detail_retry(self, product_id: int, error: str) -> str:
        """Increment detail_attempts and schedule backoff (5m, 30m) or exhaust after 3rd failure."""
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE products
                    SET detail_attempts = detail_attempts + 1,
                        scrape_status = CASE
                            WHEN detail_attempts + 1 >= 3 THEN 'detail_retry_exhausted'
                            ELSE 'pending_details'
                        END,
                        detail_retry_at = CASE
                            WHEN detail_attempts + 1 = 1 THEN NOW() + INTERVAL '5 minutes'
                            WHEN detail_attempts + 1 = 2 THEN NOW() + INTERVAL '30 minutes'
                            ELSE NULL
                        END,
                        last_error = %s,
                        updated_at = NOW()
                    WHERE id = %s
                    RETURNING scrape_status
                    """,
                    (error[:500], product_id),
                )
                row = cur.fetchone()
            conn.commit()
            return str(row["scrape_status"]) if row else "detail_retry_exhausted"

    def _upsert_nutrition_facts(
        self,
        cur: Any,
        product_id: int,
        source: str,
        source_image_id: int | None,
        parsed: dict[str, Any],
        total_protein: float | None,
        clp_per_g: float | None,
    ) -> None:
        cur.execute(
            """
            INSERT INTO nutrition_facts (
                product_id, source, source_image_id,
                serving_size_text, serving_size_value, serving_size_unit, base_unit, servings_per_container,
                energy_kcal_per_100, protein_g_per_100, total_fat_g_per_100,
                saturated_fat_g_per_100, carbs_g_per_100, sugars_g_per_100, sodium_mg_per_100,
                energy_kcal_per_serving, protein_g_per_serving, total_fat_g_per_serving,
                saturated_fat_g_per_serving, carbs_g_per_serving, sugars_g_per_serving, sodium_mg_per_serving,
                total_protein_g_package, clp_per_gram_protein, raw_table, extracted_at
            ) VALUES (
                %s, %s, %s,
                %s, %s, %s, %s, %s,
                %s, %s, %s,
                %s, %s, %s, %s,
                %s, %s, %s,
                %s, %s, %s, %s,
                %s, %s, %s::jsonb, NOW()
            )
            ON CONFLICT (product_id) DO UPDATE SET
                source = EXCLUDED.source,
                source_image_id = EXCLUDED.source_image_id,
                serving_size_text = EXCLUDED.serving_size_text,
                serving_size_value = EXCLUDED.serving_size_value,
                serving_size_unit = EXCLUDED.serving_size_unit,
                base_unit = EXCLUDED.base_unit,
                servings_per_container = EXCLUDED.servings_per_container,
                energy_kcal_per_100 = EXCLUDED.energy_kcal_per_100,
                protein_g_per_100 = EXCLUDED.protein_g_per_100,
                total_fat_g_per_100 = EXCLUDED.total_fat_g_per_100,
                saturated_fat_g_per_100 = EXCLUDED.saturated_fat_g_per_100,
                carbs_g_per_100 = EXCLUDED.carbs_g_per_100,
                sugars_g_per_100 = EXCLUDED.sugars_g_per_100,
                sodium_mg_per_100 = EXCLUDED.sodium_mg_per_100,
                energy_kcal_per_serving = EXCLUDED.energy_kcal_per_serving,
                protein_g_per_serving = EXCLUDED.protein_g_per_serving,
                total_fat_g_per_serving = EXCLUDED.total_fat_g_per_serving,
                saturated_fat_g_per_serving = EXCLUDED.saturated_fat_g_per_serving,
                carbs_g_per_serving = EXCLUDED.carbs_g_per_serving,
                sugars_g_per_serving = EXCLUDED.sugars_g_per_serving,
                sodium_mg_per_serving = EXCLUDED.sodium_mg_per_serving,
                total_protein_g_package = EXCLUDED.total_protein_g_package,
                clp_per_gram_protein = EXCLUDED.clp_per_gram_protein,
                raw_table = EXCLUDED.raw_table,
                extracted_at = NOW()
            """,
            (
                product_id,
                source,
                source_image_id,
                parsed.get("serving_size_text"),
                parsed.get("serving_size_value"),
                parsed.get("serving_size_unit"),
                parsed.get("base_unit"),
                parsed.get("servings_per_container"),
                parsed.get("energy_kcal_per_100"),
                parsed.get("protein_g_per_100"),
                parsed.get("total_fat_g_per_100"),
                parsed.get("saturated_fat_g_per_100"),
                parsed.get("carbs_g_per_100"),
                parsed.get("sugars_g_per_100"),
                parsed.get("sodium_mg_per_100"),
                parsed.get("energy_kcal_per_serving"),
                parsed.get("protein_g_per_serving"),
                parsed.get("total_fat_g_per_serving"),
                parsed.get("saturated_fat_g_per_serving"),
                parsed.get("carbs_g_per_serving"),
                parsed.get("sugars_g_per_serving"),
                parsed.get("sodium_mg_per_serving"),
                total_protein,
                clp_per_g,
                json.dumps(parsed),
            ),
        )

    def save_product_details(self, product_id: int, record: ProductRecord) -> bool:
        images = record.images or ([record.image_url] if record.image_url else [])
        structured_nutrition = parse_nutrition_from_structured(record.nutrition_facts)
        has_protein = _has_usable_protein(structured_nutrition)
        if structured_nutrition is not None and has_protein:
            ocr_status = "done"
        elif len(images) > 0:
            ocr_status = "pending"
        elif structured_nutrition is not None:
            ocr_status = "no_protein_found"
        else:
            ocr_status = "no_table_found"

        net_val, net_unit = parse_net_content(record.name, record.unit_price, price_current=record.price_current)
        canonical_key = build_canonical_key(record.brand, record.name, net_val, net_unit)
        price_current = int(record.price_current) if record.price_current is not None and record.price_current > 0 else None
        price_normal = int(record.price_normal) if record.price_normal is not None and record.price_normal > 0 else price_current
        price_obs_dt = _parse_obs_dt(record.price_observed_at)
        stock_obs_dt = _parse_obs_dt(record.stock_observed_at)

        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, sku, name, ean, url, image_url, price_current, price_normal, price_updated_at,
                           in_stock, stock_checked_at, net_content_value, net_content_unit, ingredients
                    FROM products
                    WHERE id = %s
                    FOR UPDATE
                    """,
                    (product_id,),
                )
                existing = cur.fetchone()
                if not existing:
                    return False

                existing_ean = existing.get("ean")
                new_ean = record.ean
                if existing_ean is not None and new_ean is not None and existing_ean != new_ean:
                    msg = f"Conflicto EAN en detalle ({existing.get('sku')}): {existing_ean} vs {new_ean}"
                    logger.warning(msg)
                    cur.execute(
                        """
                        UPDATE products
                        SET scrape_status = 'detail_invalid',
                            last_error = %s,
                            updated_at = NOW()
                        WHERE id = %s
                        """,
                        (msg[:500], product_id),
                    )
                    cur.execute(
                        """
                        INSERT INTO pipeline_events (lane, event_type, product_id, sku, product_name, message)
                        VALUES ('scraper_lane', 'ean_conflict', %s, %s, %s, %s)
                        """,
                        (product_id, existing.get("sku"), existing.get("name"), msg[:500]),
                    )
                    conn.commit()
                    return False

                effective_ean = existing_ean if existing_ean is not None else new_ean

                accept_price = price_current is not None and _should_accept_observation(
                    price_obs_dt,
                    existing.get("price_updated_at"),
                    existing.get("price_current") is not None,
                )
                eff_price = price_current if accept_price else existing.get("price_current")
                eff_price_normal = price_normal if accept_price else existing.get("price_normal")
                eff_price_dt = price_obs_dt if accept_price else existing.get("price_updated_at")

                accept_stock = record.in_stock is not None and _should_accept_observation(
                    stock_obs_dt,
                    existing.get("stock_checked_at"),
                    existing.get("in_stock") is not None,
                )
                eff_stock = record.in_stock if accept_stock else existing.get("in_stock")
                eff_stock_dt = stock_obs_dt if accept_stock else existing.get("stock_checked_at")

                old_net_val = float(existing["net_content_value"]) if existing.get("net_content_value") is not None else None
                old_net_unit = existing.get("net_content_unit")
                eff_net_val = net_val if net_val is not None else old_net_val
                eff_net_unit = net_unit if net_unit is not None else old_net_unit
                eff_img = record.image_url or (images[0] if images else existing.get("image_url"))
                eff_ingredients = record.ingredients or existing.get("ingredients")
                eff_price_hash = compute_price_hash(eff_price, eff_price_normal, eff_stock)
                eff_meta_hash = compute_meta_hash(existing.get("name"), eff_net_val, eff_net_unit, existing.get("url"), eff_img)

                if old_net_val is not None and eff_net_val is not None and abs(old_net_val - eff_net_val) > 1e-3:
                    cur.execute(
                        "SELECT protein_g_per_100, energy_kcal_per_100, source FROM nutrition_facts WHERE product_id = %s",
                        (product_id,),
                    )
                    nf_prev = cur.fetchone() or {}
                    self._record_spec_snapshot(
                        cur,
                        product_id,
                        net_content_value=old_net_val,
                        net_content_unit=old_net_unit,
                        protein_g_per_100=float(nf_prev["protein_g_per_100"]) if nf_prev.get("protein_g_per_100") is not None else None,
                        energy_kcal_per_100=float(nf_prev["energy_kcal_per_100"]) if nf_prev.get("energy_kcal_per_100") is not None else None,
                        price_current=existing.get("price_current"),
                        ingredients=existing.get("ingredients"),
                        nutrition_source=nf_prev.get("source"),
                    )

                cur.execute(
                    """
                    UPDATE products
                    SET ean = %s,
                        canonical_key = COALESCE(%s, canonical_key),
                        brand = COALESCE(%s, brand),
                        images = CASE WHEN jsonb_array_length(%s::jsonb) > 0 THEN %s::jsonb ELSE images END,
                        image_url = COALESCE(%s, image_url),
                        description = COALESCE(%s, description),
                        ingredients = COALESCE(%s, ingredients),
                        specifications = COALESCE(NULLIF(%s::jsonb, '{}'::jsonb), specifications),
                        net_content_value = COALESCE(%s, net_content_value),
                        net_content_unit = COALESCE(%s, net_content_unit),
                        price_current = %s,
                        price_normal = COALESCE(%s, price_normal),
                        unit_price = COALESCE(%s, unit_price),
                        in_stock = %s,
                        price_updated_at = %s,
                        stock_checked_at = %s,
                        catalog_status = 'active',
                        last_seen_at = NOW(),
                        missed_sweeps = 0,
                        delisted_at = NULL,
                        price_hash = %s,
                        meta_hash = %s,
                        scrape_status = 'details_ok',
                        ocr_status = %s,
                        detail_attempts = 0,
                        detail_retry_at = NULL,
                        last_error = NULL,
                        details_fetched_at = NOW(),
                        updated_at = NOW()
                    WHERE id = %s
                    """,
                    (
                        effective_ean,
                        canonical_key,
                        record.brand,
                        json.dumps(images),
                        json.dumps(images),
                        eff_img,
                        record.description,
                        record.ingredients,
                        json.dumps(record.specifications or {}),
                        net_val,
                        net_unit,
                        eff_price,
                        eff_price_normal,
                        record.unit_price,
                        eff_stock,
                        eff_price_dt,
                        eff_stock_dt,
                        eff_price_hash,
                        eff_meta_hash,
                        ocr_status,
                        product_id,
                    ),
                )

                self._record_spec_snapshot(
                    cur,
                    product_id,
                    net_content_value=eff_net_val,
                    net_content_unit=eff_net_unit,
                    protein_g_per_100=structured_nutrition.get("protein_g_per_100") if structured_nutrition else None,
                    energy_kcal_per_100=structured_nutrition.get("energy_kcal_per_100") if structured_nutrition else None,
                    price_current=eff_price,
                    ingredients=eff_ingredients,
                    nutrition_source="html_structured" if structured_nutrition else None,
                )

                if accept_price and price_current is not None and existing.get("price_current") != price_current:
                    cur.execute(
                        """
                        INSERT INTO price_history (product_id, price_current, price_normal, in_stock, recorded_at)
                        VALUES (%s, %s, %s, %s, COALESCE(%s, NOW()))
                        """,
                        (product_id, price_current, price_normal, eff_stock, price_obs_dt),
                    )
                    recompute_product_price_stats(
                        cur,
                        product_id,
                        emit_alert=True,
                        webhook_url=self.alert_webhook_url,
                    )

                if old_net_val is not None and eff_net_val is not None and abs(old_net_val - eff_net_val) > 1e-3:
                    self._emit_shrinkflation_if_any(
                        cur,
                        product_id,
                        str(existing.get("name") or record.name or ""),
                        SpecSnapshot(
                            net_content_value=old_net_val,
                            net_content_unit=old_net_unit,
                            price_current=existing.get("price_current"),
                        ),
                        SpecSnapshot(
                            net_content_value=eff_net_val,
                            net_content_unit=eff_net_unit,
                            price_current=eff_price,
                        ),
                    )

                for idx, img_url in enumerate(images):
                    cur.execute(
                        """
                        INSERT INTO product_images (product_id, position, source_url, download_status)
                        VALUES (%s, %s, %s, 'pending')
                        ON CONFLICT (product_id, source_url) DO NOTHING
                        """,
                        (product_id, idx, img_url),
                    )

                if structured_nutrition is not None:
                    self._upsert_nutrition_facts(
                        cur=cur,
                        product_id=product_id,
                        source="html_structured",
                        source_image_id=None,
                        parsed=structured_nutrition,
                        total_protein=None,
                        clp_per_g=None,
                    )

                self._recompute_product_nutrition_economics(cur, product_id)
            conn.commit()
            return True

    def mark_product_scrape_error(self, product_id: int, status: str, error: str) -> None:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE products
                    SET scrape_status = %s, last_error = %s, updated_at = NOW()
                    WHERE id = %s
                    """,
                    (status, error[:500], product_id),
                )
            conn.commit()

    def claim_pending_images(self, limit: int = 4) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    WITH picked AS (
                        SELECT pi.id
                        FROM product_images pi
                        WHERE pi.download_status = 'pending'
                        ORDER BY pi.id ASC
                        LIMIT %s
                        FOR UPDATE SKIP LOCKED
                    )
                    UPDATE product_images pi
                    SET download_status = 'downloading'
                    FROM picked, products p, supermarkets s
                    WHERE pi.id = picked.id
                      AND p.id = pi.product_id
                      AND s.id = p.supermarket_id
                    RETURNING pi.id, pi.product_id, pi.position, pi.source_url,
                              p.sku, s.slug AS supermarket_slug
                    """,
                    (limit,),
                )
                rows = list(cur.fetchall())
            conn.commit()
            return rows

    def mark_image_downloaded(self, image_id: int, local_path: str) -> None:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE product_images
                    SET download_status = 'downloaded', local_path = %s
                    WHERE id = %s
                    """,
                    (local_path, image_id),
                )
            conn.commit()

    def mark_image_failed(self, image_id: int) -> None:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE product_images SET download_status = 'failed' WHERE id = %s",
                    (image_id,),
                )
            conn.commit()

    def finalize_product_image_download(self, product_id: int) -> str | None:
        """Check gallery completion serialized per product; mark images_unavailable if all failed."""
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, ocr_status FROM products WHERE id = %s FOR UPDATE",
                    (product_id,),
                )
                prod = cur.fetchone()
                if not prod or prod["ocr_status"] != "pending":
                    conn.commit()
                    return None
                cur.execute(
                    """
                    SELECT
                        COUNT(*)::int AS total,
                        COUNT(*) FILTER (WHERE download_status IN ('pending', 'downloading'))::int AS active,
                        COUNT(*) FILTER (WHERE download_status = 'downloaded')::int AS downloaded
                    FROM product_images
                    WHERE product_id = %s
                    """,
                    (product_id,),
                )
                stats = cur.fetchone() or {"total": 0, "active": 0, "downloaded": 0}
                if stats["total"] > 0 and stats["active"] == 0 and stats["downloaded"] == 0:
                    cur.execute(
                        "UPDATE products SET ocr_status = 'images_unavailable', updated_at = NOW() WHERE id = %s",
                        (product_id,),
                    )
                    conn.commit()
                    return "images_unavailable"
            conn.commit()
            return None

    def claim_pending_ocr_product(self) -> dict[str, Any] | None:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    WITH candidate AS (
                        SELECT p.id
                        FROM products p
                        WHERE p.ocr_status = 'pending'
                          AND p.scrape_status = 'details_ok'
                          AND EXISTS (
                              SELECT 1 FROM product_images pi
                              WHERE pi.product_id = p.id AND pi.download_status = 'downloaded'
                          )
                          AND NOT EXISTS (
                              SELECT 1 FROM product_images pi
                              WHERE pi.product_id = p.id AND pi.download_status IN ('pending', 'downloading')
                          )
                        ORDER BY p.id ASC
                        LIMIT 1
                        FOR UPDATE SKIP LOCKED
                    )
                    UPDATE products p
                    SET ocr_status = 'processing', updated_at = NOW()
                    FROM candidate
                    WHERE p.id = candidate.id
                    RETURNING p.id, p.sku, p.name, p.price_current, p.net_content_value, p.net_content_unit
                    """
                )
                prod = cur.fetchone()
                if not prod:
                    conn.commit()
                    return None

                cur.execute(
                    """
                    SELECT id, position, local_path
                    FROM product_images
                    WHERE product_id = %s AND download_status = 'downloaded' AND local_path IS NOT NULL
                    ORDER BY position DESC
                    """,
                    (prod["id"],),
                )
                prod["downloaded_images"] = list(cur.fetchall())
            conn.commit()
            return prod

    def save_ocr_result(
        self,
        product_id: int,
        image_id: int,
        parsed: dict[str, Any],
        total_protein: float | None,
        clp_per_g: float | None,
        raw_text: str,
    ) -> str:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id FROM products WHERE id = %s FOR UPDATE",
                    (product_id,),
                )
                cur.execute(
                    """
                    UPDATE product_images
                    SET is_nutrition_table = TRUE,
                        ocr_raw_text = %s,
                        ocr_confidence = %s
                    WHERE id = %s
                    """,
                    (raw_text, parsed.get("confidence"), image_id),
                )
                cur.execute("SELECT * FROM nutrition_facts WHERE product_id = %s", (product_id,))
                existing_nf = cur.fetchone()

                consolidated = dict(parsed)
                source = "image_ocr"
                if existing_nf and existing_nf.get("source") in ("html_structured", "html+ocr"):
                    html_base = existing_nf.get("base_unit")
                    ocr_base = parsed.get("base_unit")
                    if html_base in ("g", "ml") and ocr_base == html_base:
                        source = "html+ocr"
                        consolidated["base_unit"] = html_base
                        consolidated["serving_size_text"] = existing_nf.get("serving_size_text") or parsed.get("serving_size_text")
                        eff_srv = existing_nf.get("serving_size_value") or parsed.get("serving_size_value")
                        consolidated["serving_size_value"] = float(eff_srv) if eff_srv is not None else None
                        consolidated["serving_size_unit"] = existing_nf.get("serving_size_unit") or parsed.get("serving_size_unit")
                        consolidated["servings_per_container"] = existing_nf.get("servings_per_container") or parsed.get("servings_per_container")
                        for stem in ("energy_kcal", "protein_g", "total_fat_g", "saturated_fat_g", "carbs_g", "sugars_g", "sodium_mg"):
                            k100 = f"{stem}_per_100"
                            ksrv = f"{stem}_per_serving"
                            v100 = existing_nf.get(k100) if existing_nf.get(k100) is not None else parsed.get(k100)
                            consolidated[k100] = float(v100) if v100 is not None else None
                            if consolidated[k100] is not None and consolidated["serving_size_value"] and consolidated["serving_size_unit"] == html_base:
                                consolidated[ksrv] = round((consolidated[k100] * float(consolidated["serving_size_value"])) / 100.0, 2)
                            else:
                                vsrv = existing_nf.get(ksrv) if existing_nf.get(ksrv) is not None else parsed.get(ksrv)
                                consolidated[ksrv] = float(vsrv) if vsrv is not None else None

                self._upsert_nutrition_facts(
                    cur=cur,
                    product_id=product_id,
                    source=source,
                    source_image_id=image_id,
                    parsed=consolidated,
                    total_protein=total_protein,
                    clp_per_g=clp_per_g,
                )
                cur.execute(
                    "SELECT name, net_content_value, net_content_unit, price_current, ingredients FROM products WHERE id = %s",
                    (product_id,),
                )
                prod_meta = cur.fetchone() or {}
                self._record_spec_snapshot(
                    cur,
                    product_id,
                    net_content_value=float(prod_meta["net_content_value"]) if prod_meta.get("net_content_value") is not None else None,
                    net_content_unit=prod_meta.get("net_content_unit"),
                    protein_g_per_100=consolidated.get("protein_g_per_100"),
                    energy_kcal_per_100=consolidated.get("energy_kcal_per_100"),
                    price_current=prod_meta.get("price_current"),
                    ingredients=prod_meta.get("ingredients"),
                    nutrition_source=source,
                )
                if existing_nf is not None:
                    self._emit_shrinkflation_if_any(
                        cur,
                        product_id,
                        str(prod_meta.get("name") or ""),
                        SpecSnapshot(
                            protein_g_per_100=float(existing_nf["protein_g_per_100"]) if existing_nf.get("protein_g_per_100") is not None else None,
                            energy_kcal_per_100=float(existing_nf["energy_kcal_per_100"]) if existing_nf.get("energy_kcal_per_100") is not None else None,
                            price_current=prod_meta.get("price_current"),
                        ),
                        SpecSnapshot(
                            protein_g_per_100=consolidated.get("protein_g_per_100"),
                            energy_kcal_per_100=consolidated.get("energy_kcal_per_100"),
                            price_current=prod_meta.get("price_current"),
                        ),
                    )
                self._recompute_product_nutrition_economics(cur, product_id)
                new_status = "done" if _has_usable_protein(consolidated) else "no_protein_found"
                cur.execute(
                    "UPDATE products SET ocr_status = %s, updated_at = NOW() WHERE id = %s",
                    (new_status, product_id),
                )
            conn.commit()
            return new_status

    def mark_ocr_status(self, product_id: int, status: str) -> None:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE products SET ocr_status = %s, updated_at = NOW() WHERE id = %s",
                    (status, product_id),
                )
            conn.commit()
