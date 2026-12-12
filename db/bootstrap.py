"""Idempotent PostgreSQL database creation, schema migration, and seed script."""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, urlunparse

import psycopg
from psycopg import sql

from parsers import normalize_walmart_sku_to_ean, parse_net_content
from worker.listing_cache import (
    compute_ingredients_hash,
    compute_meta_hash,
    compute_price_hash,
)

logger = logging.getLogger("db.bootstrap")
from worker.nutrition_parser import (
    _COLON_RE,
    _PAREN_MEASURE_RE,
    _PORCION_LABEL_RE,
    _PORCIONES_ENVASE_RE,
    _extract_serving_measure,
    _match_nutrient_stem,
    _parse_float,
    _standardize_nutrition_columns,
    compute_caloric_efficiency,
    compute_protein_economics,
    compute_protein_economics_detailed,
    normalize_text,
    reparse_nutrients_from_raw_rows,
)
from worker.analytics_engine import recompute_product_price_stats, refresh_protein_benchmarks
from worker.meal_templates_seed import seed_meal_templates
from worker.nutrition_enrichment import (
    evaluate_product_culinary_profile,
    extract_extra_nutrients_from_raw_table,
)
from worker.protein_quality import evaluate_protein_quality


def _resolve_dsn() -> str:
    dsn = os.getenv("DATABASE_URL")
    if dsn:
        return dsn
    user = os.getenv("POSTGRES_USER", "bass")
    password = os.getenv("POSTGRES_PASSWORD", "")
    host = os.getenv("POSTGRES_HOST", "localhost")
    port = os.getenv("POSTGRES_PORT", "5432")
    db_name = os.getenv("POSTGRES_DB", "supermercados")
    auth = f"{user}:{password}@" if password else f"{user}@"
    return f"postgresql://{auth}{host}:{port}/{db_name}"


def _maintenance_dsn(target_dsn: str) -> tuple[str, str]:
    parsed = urlparse(target_dsn)
    target_db = parsed.path.lstrip("/") or "supermercados"
    maint_parsed = parsed._replace(path="/postgres")
    return urlunparse(maint_parsed), target_db


def _reconcile_historical_nutrition_and_net_content(cur: Any) -> None:
    """Re-parse net_content from product names and backfill serving/per_serving/economics on existing rows."""
    cur.execute("SELECT id, name, unit_price, price_current, net_content_value, net_content_unit FROM products")
    for pid, name, unit_price, price_current, cur_net_val, cur_net_unit in cur.fetchall():
        new_val, new_unit = parse_net_content(name, unit_price, price_current=price_current)
        if new_val is not None and (cur_net_val is None or float(cur_net_val) != float(new_val)):
            cur.execute(
                "UPDATE products SET net_content_value = %s, net_content_unit = %s WHERE id = %s",
                (new_val, new_unit, pid),
            )

    cur.execute(
        """
        SELECT nf.product_id, nf.source, p.name, p.category_slug, p.net_content_value, p.net_content_unit, p.price_current,
               nf.serving_size_text, nf.serving_size_value, nf.serving_size_unit, nf.base_unit, nf.servings_per_container,
               nf.energy_kcal_per_100, nf.protein_g_per_100, nf.total_fat_g_per_100,
               nf.saturated_fat_g_per_100, nf.carbs_g_per_100, nf.sugars_g_per_100, nf.sodium_mg_per_100,
               nf.energy_kcal_per_serving, nf.protein_g_per_serving, nf.total_fat_g_per_serving,
               nf.saturated_fat_g_per_serving, nf.carbs_g_per_serving, nf.sugars_g_per_serving, nf.sodium_mg_per_serving,
               nf.total_protein_g_package, nf.clp_per_gram_protein, nf.raw_table
        FROM nutrition_facts nf
        JOIN products p ON p.id = nf.product_id
        """
    )
    rows = cur.fetchall()
    for r in rows:
        (
            product_id,
            source,
            prod_name,
            prod_category_slug,
            net_content_val,
            net_content_unit,
            price_current,
            srv_text,
            srv_val,
            srv_unit,
            base_unit,
            srv_cnt,
            e_100,
            p_100,
            tf_100,
            sf_100,
            c_100,
            su_100,
            so_100,
            e_srv,
            p_srv,
            tf_srv,
            sf_srv,
            c_srv,
            su_srv,
            so_srv,
            old_tot_prot,
            old_clp_g,
            raw_table,
        ) = r

        raw_dict = raw_table if isinstance(raw_table, dict) else {}
        raw_rows = raw_dict.get("raw_rows") if isinstance(raw_dict.get("raw_rows"), list) else []

        # Re-extract serving_size and servings_per_container from raw_rows if missing or bogus (e.g. '1' or '100g 1 Porcion')
        bogus_srv = (
            srv_val is None
            or (srv_text and "100" in str(srv_text).lower() and "porc" in str(srv_text).lower())
            or (srv_text and "cucharad" in str(srv_text).lower() and srv_val == 200.0)
        )
        new_srv_text = srv_text
        new_srv_val = float(srv_val) if srv_val is not None and not bogus_srv else None
        new_srv_unit = srv_unit if not bogus_srv else None
        new_srv_cnt = float(srv_cnt) if srv_cnt is not None else None

        if (new_srv_val is None or new_srv_cnt is None) and raw_rows:
            for line in raw_rows:
                row_text = str(line).replace(" | ", " ")
                norm = normalize_text(row_text)
                envase_match = _PORCIONES_ENVASE_RE.search(norm)
                if envase_match:
                    before_envase = row_text[: envase_match.start()]
                    if new_srv_val is None and _PORCION_LABEL_RE.search(normalize_text(before_envase)):
                        meas = _extract_serving_measure(before_envase)
                        if meas:
                            parts = _COLON_RE.split(before_envase, maxsplit=1)
                            new_srv_text = parts[-1].strip(" /|")
                            new_srv_val, new_srv_unit = meas
                    if new_srv_cnt is None:
                        after_envase = row_text[envase_match.end() :]
                        after_colon = _COLON_RE.split(after_envase, maxsplit=1)[-1]
                        after_colon_clean = re.split(
                            r"\b100\s*(?:ml|g|gr|cc)\b", after_colon, flags=re.IGNORECASE
                        )[0]
                        val = _parse_float(after_colon_clean)
                        if val is not None:
                            new_srv_cnt = val
                    continue

                is_col_header_row = bool(
                    re.search(r"\b100\s*(?:ml|g|gr|cc)\b", norm)
                    and re.search(
                        r"(?:\b1\s*p[o0]rc|\bp[o0]r\s*p[o0]rc|\bp[o0]rc\.|\bp[o0]rc[i1l6oó0]n\b)", norm
                    )
                    and not _COLON_RE.search(row_text)
                )
                if not is_col_header_row and new_srv_val is None:
                    has_porcion_lbl = bool(_PORCION_LABEL_RE.search(norm) or "pordion" in norm)
                    meas = _extract_serving_measure(row_text)
                    if (has_porcion_lbl and (_COLON_RE.search(row_text) or meas)) or (
                        meas and _PAREN_MEASURE_RE.search(row_text) and _match_nutrient_stem(norm) is None
                    ):
                        parts = _COLON_RE.split(row_text, maxsplit=1)
                        text_candidate = parts[-1].strip() if len(parts) > 1 else row_text.strip()
                        if text_candidate:
                            new_srv_text = text_candidate
                        if meas:
                            new_srv_val, new_srv_unit = meas

        if source == "image_ocr" and raw_rows:
            reparsed = reparse_nutrients_from_raw_rows(raw_rows, new_srv_val)
            record_map: dict[str, Any] = {
                "serving_size_text": new_srv_text,
                "serving_size_value": new_srv_val,
                "serving_size_unit": new_srv_unit,
                "servings_per_container": new_srv_cnt,
                **reparsed,
            }
        else:
            record_map = {
                "serving_size_text": new_srv_text,
                "serving_size_value": new_srv_val,
                "serving_size_unit": new_srv_unit,
                "servings_per_container": new_srv_cnt,
                "energy_kcal_per_100": float(e_100) if e_100 is not None else None,
                "protein_g_per_100": float(p_100) if p_100 is not None else None,
                "total_fat_g_per_100": float(tf_100) if tf_100 is not None else None,
                "saturated_fat_g_per_100": float(sf_100) if sf_100 is not None else None,
                "carbs_g_per_100": float(c_100) if c_100 is not None else None,
                "sugars_g_per_100": float(su_100) if su_100 is not None else None,
                "sodium_mg_per_100": float(so_100) if so_100 is not None else None,
                "energy_kcal_per_serving": None if bogus_srv else (float(e_srv) if e_srv is not None else None),
                "protein_g_per_serving": None if bogus_srv else (float(p_srv) if p_srv is not None else None),
                "total_fat_g_per_serving": None if bogus_srv else (float(tf_srv) if tf_srv is not None else None),
                "saturated_fat_g_per_serving": None if bogus_srv else (float(sf_srv) if sf_srv is not None else None),
                "carbs_g_per_serving": None if bogus_srv else (float(c_srv) if c_srv is not None else None),
                "sugars_g_per_serving": None if bogus_srv else (float(su_srv) if su_srv is not None else None),
                "sodium_mg_per_serving": None if bogus_srv else (float(so_srv) if so_srv is not None else None),
            }
            _standardize_nutrition_columns(record_map)

        tot_prot, clp_g, edible_res = compute_protein_economics_detailed(
            record_map["protein_g_per_100"],
            float(net_content_val) if net_content_val is not None else None,
            float(price_current) if price_current is not None else None,
            protein_g_per_serving=record_map["protein_g_per_serving"],
            serving_size_value=record_map["serving_size_value"],
            servings_per_container=record_map["servings_per_container"],
            base_unit=record_map.get("base_unit", base_unit),
            net_content_unit=net_content_unit,
            serving_size_unit=record_map.get("serving_size_unit"),
            name=prod_name,
            category_slug=prod_category_slug,
        )
        prot_kcal_pct, prot_per_100_kcal, kcal_for_20g = compute_caloric_efficiency(
            record_map["protein_g_per_100"],
            record_map["energy_kcal_per_100"],
            protein_g_per_serving=record_map["protein_g_per_serving"],
            energy_kcal_per_serving=record_map["energy_kcal_per_serving"],
        )

        cur.execute(
            """
            UPDATE nutrition_facts
            SET serving_size_text = %s,
                serving_size_value = %s,
                serving_size_unit = %s,
                servings_per_container = %s,
                energy_kcal_per_100 = %s,
                protein_g_per_100 = %s,
                total_fat_g_per_100 = %s,
                saturated_fat_g_per_100 = %s,
                carbs_g_per_100 = %s,
                sugars_g_per_100 = %s,
                sodium_mg_per_100 = %s,
                energy_kcal_per_serving = %s,
                protein_g_per_serving = %s,
                total_fat_g_per_serving = %s,
                saturated_fat_g_per_serving = %s,
                carbs_g_per_serving = %s,
                sugars_g_per_serving = %s,
                sodium_mg_per_serving = %s,
                total_protein_g_package = %s,
                clp_per_gram_protein = %s,
                protein_kcal_pct = %s,
                protein_per_100_kcal = %s,
                kcal_for_20g_protein = %s,
                edible_net_content_value = %s,
                edible_net_content_unit = %s,
                edible_content_source = %s,
                edible_content_status = %s,
                edible_yield_ratio = %s,
                edible_yield_reason = %s
            WHERE product_id = %s
            """,
            (
                record_map["serving_size_text"],
                record_map["serving_size_value"],
                record_map["serving_size_unit"],
                record_map["servings_per_container"],
                record_map["energy_kcal_per_100"],
                record_map["protein_g_per_100"],
                record_map["total_fat_g_per_100"],
                record_map["saturated_fat_g_per_100"],
                record_map["carbs_g_per_100"],
                record_map["sugars_g_per_100"],
                record_map["sodium_mg_per_100"],
                record_map["energy_kcal_per_serving"],
                record_map["protein_g_per_serving"],
                record_map["total_fat_g_per_serving"],
                record_map["saturated_fat_g_per_serving"],
                record_map["carbs_g_per_serving"],
                record_map["sugars_g_per_serving"],
                record_map["sodium_mg_per_serving"],
                tot_prot,
                clp_g,
                prot_kcal_pct,
                prot_per_100_kcal,
                kcal_for_20g,
                edible_res.value,
                edible_res.unit,
                edible_res.source,
                edible_res.status,
                edible_res.yield_ratio,
                edible_res.reason,
                product_id,
            ),
        )


def _backfill_lider_ean(cur: Any) -> dict[str, int]:
    """Idempotently populate products.ean for Lider using only verified SKU->EAN mappings."""
    cur.execute(
        """
        SELECT p.id, p.sku
        FROM products p
        JOIN supermarkets s ON s.id = p.supermarket_id
        WHERE s.slug = 'lider' AND p.ean IS NULL
        """
    )
    stats = {"verified_mapping": 0, "skipped_unverified": 0, "skipped_pack_03": 0, "skipped_invalid": 0}
    for pid, sku in cur.fetchall():
        digits = re.sub(r"\D", "", str(sku or ""))
        if not digits:
            stats["skipped_invalid"] += 1
            continue
        ean = normalize_walmart_sku_to_ean(digits)
        if ean:
            cur.execute("UPDATE products SET ean = %s WHERE id = %s AND ean IS NULL", (ean, pid))
            stats["verified_mapping"] += 1
        elif digits.startswith(("03", "0033")):
            stats["skipped_pack_03"] += 1
        else:
            stats["skipped_unverified"] += 1
    logger.info("Lider EAN backfill stats: %s", stats)
    return stats


def _reconcile_failed_image_galleries(cur: Any) -> int:
    """Mark ocr_status = 'images_unavailable' for pending OCR products whose gallery images all failed."""
    cur.execute(
        """
        UPDATE products p
        SET ocr_status = 'images_unavailable', updated_at = NOW()
        WHERE p.ocr_status = 'pending'
          AND EXISTS (SELECT 1 FROM product_images pi WHERE pi.product_id = p.id)
          AND NOT EXISTS (
              SELECT 1 FROM product_images pi
              WHERE pi.product_id = p.id AND pi.download_status IN ('pending', 'downloading', 'downloaded')
          )
        """
    )
    return int(cur.rowcount or 0)


def _reset_stale_in_flight_states(cur: Any) -> None:
    """Reset transient in-flight statuses left behind if the worker restarted mid-task."""
    cur.execute(
        """
        UPDATE products
        SET scrape_status = 'pending_details', updated_at = NOW()
        WHERE scrape_status = 'fetching_details'
        """
    )
    cur.execute(
        """
        UPDATE products
        SET ocr_status = 'pending', updated_at = NOW()
        WHERE ocr_status = 'processing'
        """
    )
    cur.execute(
        """
        UPDATE product_images
        SET download_status = 'pending'
        WHERE download_status = 'downloading'
        """
    )


def _backfill_hashes_and_initial_specs(cur: Any) -> dict[str, int]:
    """Idempotently populate dual hashes, catalog_status for 404/410 rows, and initial spec snapshots."""
    cur.execute(
        """
        SELECT id, name, net_content_value, net_content_unit, url, image_url,
               price_current, price_normal, in_stock, last_seen_at, updated_at
        FROM products
        WHERE price_hash IS NULL OR meta_hash IS NULL OR last_seen_at IS NULL
        """
    )
    hashed = 0
    for pid, name, net_val, net_unit, url, image_url, p_curr, p_norm, in_stock, last_seen, updated_at in cur.fetchall():
        p_hash = compute_price_hash(p_curr, p_norm, in_stock)
        m_hash = compute_meta_hash(
            name,
            float(net_val) if net_val is not None else None,
            net_unit,
            url,
            image_url,
        )
        cur.execute(
            """
            UPDATE products
            SET price_hash = COALESCE(price_hash, %s),
                meta_hash = COALESCE(meta_hash, %s),
                last_seen_at = COALESCE(last_seen_at, %s, NOW())
            WHERE id = %s
            """,
            (p_hash, m_hash, last_seen or updated_at, pid),
        )
        hashed += 1

    # Classify previously confirmed 404/410 detail_invalid rows as delisted
    cur.execute(
        """
        UPDATE products
        SET catalog_status = 'delisted',
            in_stock = FALSE,
            delisted_at = COALESCE(delisted_at, updated_at, NOW())
        WHERE scrape_status = 'detail_invalid'
          AND catalog_status <> 'delisted'
          AND (last_error LIKE 'HTTP 404%' OR last_error LIKE 'HTTP 410%')
        """
    )
    delisted_backfilled = int(cur.rowcount or 0)

    # Seed initial product_spec_history for details_ok products that have no snapshot yet
    cur.execute(
        """
        SELECT p.id, p.net_content_value, p.net_content_unit, p.price_current, p.ingredients,
               nf.protein_g_per_100, nf.energy_kcal_per_100, nf.source
        FROM products p
        LEFT JOIN nutrition_facts nf ON nf.product_id = p.id
        WHERE p.scrape_status = 'details_ok'
          AND NOT EXISTS (
              SELECT 1 FROM product_spec_history h WHERE h.product_id = p.id
          )
        """
    )
    specs_seeded = 0
    for pid, net_val, net_unit, p_curr, ingredients, prot_100, kcal_100, nf_source in cur.fetchall():
        cur.execute(
            """
            INSERT INTO product_spec_history (
                product_id, net_content_value, net_content_unit,
                protein_g_per_100, energy_kcal_per_100, price_current,
                ingredients_hash, nutrition_source, recorded_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NOW())
            """,
            (
                pid,
                net_val,
                net_unit,
                prot_100,
                kcal_100,
                p_curr,
                compute_ingredients_hash(ingredients),
                nf_source,
            ),
        )
        specs_seeded += 1

    stats = {"hashed": hashed, "delisted_backfilled": delisted_backfilled, "specs_seeded": specs_seeded}
    logger.info("Hashes & initial specs backfill: %s", stats)
    return stats


def _backfill_protein_quality(cur: Any) -> dict[str, int]:
    """Idempotently compute protein_quality_tier, is_fake_fit, and flags for existing products."""
    cur.execute(
        """
        SELECT p.id, p.name, p.ingredients, p.description, p.specifications, p.net_content_unit,
               nf.protein_g_per_100, nf.sugars_g_per_100, nf.protein_per_100_kcal, nf.base_unit
        FROM products p
        LEFT JOIN nutrition_facts nf ON nf.product_id = p.id
        WHERE p.ingredients IS NOT NULL OR nf.product_id IS NOT NULL
        """
    )
    evaluated = 0
    fake_fit_count = 0
    for pid, name, ingredients, desc, specs, net_unit, prot_100, sugars_100, prot_100_kcal, nf_base in cur.fetchall():
        res = evaluate_protein_quality(
            name=name,
            ingredients=ingredients,
            description=desc,
            specifications=specs if isinstance(specs, dict) else None,
            protein_g_per_100=float(prot_100) if prot_100 is not None else None,
            sugars_g_per_100=float(sugars_100) if sugars_100 is not None else None,
            protein_per_100_kcal=float(prot_100_kcal) if prot_100_kcal is not None else None,
            base_unit=nf_base or net_unit,
        )
        cur.execute(
            """
            UPDATE products
            SET protein_quality_tier = %s,
                is_fake_fit = %s,
                protein_quality_flags = %s::jsonb
            WHERE id = %s
            """,
            (res.tier, res.is_fake_fit, json.dumps(res.flags), pid),
        )
        evaluated += 1
        if res.is_fake_fit:
            fake_fit_count += 1
    stats = {"evaluated": evaluated, "fake_fit": fake_fit_count}
    logger.info("Protein quality backfill: %s", stats)
    return stats


def _backfill_price_stats_and_benchmarks(cur: Any) -> dict[str, Any]:
    """Seed/update real-food protein benchmarks and compute initial 60d price stats."""
    benchmarks = refresh_protein_benchmarks(cur)
    cur.execute(
        """
        SELECT DISTINCT product_id
        FROM price_history
        WHERE recorded_at >= NOW() - INTERVAL '90 days'
        """
    )
    pids = [int(r[0]) for r in cur.fetchall()]
    for pid in pids:
        recompute_product_price_stats(cur, pid, emit_alert=False)
    stats = {"price_stats_computed": len(pids), "benchmarks": benchmarks}
    logger.info("Price stats & benchmarks backfill: %s", stats)
    return stats


def _backfill_extra_nutrients_and_culinary_profiles(cur: Any) -> dict[str, int]:
    """Idempotently extract fiber/trans/cholesterol from raw_table and populate product_culinary_profile."""
    cur.execute(
        """
        SELECT product_id, raw_table, fiber_g_per_100, trans_fat_g_per_100, cholesterol_mg_per_100
        FROM nutrition_facts
        WHERE raw_table IS NOT NULL AND raw_table <> '{}'::jsonb
        """
    )
    extra_updated = 0
    for pid, raw_table, cur_fiber, cur_trans, cur_chol in cur.fetchall():
        if cur_fiber is not None and cur_trans is not None and cur_chol is not None:
            continue
        ext = extract_extra_nutrients_from_raw_table(raw_table if isinstance(raw_table, dict) else None)
        new_fiber = cur_fiber if cur_fiber is not None else ext.fiber_g_per_100
        new_trans = cur_trans if cur_trans is not None else ext.trans_fat_g_per_100
        new_chol = cur_chol if cur_chol is not None else ext.cholesterol_mg_per_100
        if (new_fiber, new_trans, new_chol) != (cur_fiber, cur_trans, cur_chol):
            cur.execute(
                """
                UPDATE nutrition_facts
                SET fiber_g_per_100 = %s,
                    trans_fat_g_per_100 = %s,
                    cholesterol_mg_per_100 = %s
                WHERE product_id = %s
                """,
                (new_fiber, new_trans, new_chol, pid),
            )
            extra_updated += 1

    cur.execute(
        """
        SELECT p.id, p.name, p.category_slug, p.ingredients,
               p.protein_quality_tier, COALESCE(p.is_fake_fit, FALSE) AS is_fake_fit,
               nf.energy_kcal_per_100, nf.protein_g_per_100, nf.saturated_fat_g_per_100,
               nf.sugars_g_per_100, nf.sodium_mg_per_100, nf.fiber_g_per_100,
               nf.trans_fat_g_per_100, nf.protein_per_100_kcal
        FROM products p
        LEFT JOIN nutrition_facts nf ON nf.product_id = p.id
        """
    )
    profiled = 0
    lego_matched = 0
    hypertension_safe = 0
    for (
        pid, name, cat_slug, ingredients, pq_tier, is_fake_fit,
        kcal_100, prot_100, sat_100, sugars_100, sodium_100, fiber_100,
        trans_100, prot_per_100_kcal,
    ) in cur.fetchall():
        prof = evaluate_product_culinary_profile(
            name=name,
            category_slug=cat_slug,
            ingredients=ingredients,
            energy_kcal_per_100=float(kcal_100) if kcal_100 is not None else None,
            protein_g_per_100=float(prot_100) if prot_100 is not None else None,
            saturated_fat_g_per_100=float(sat_100) if sat_100 is not None else None,
            sugars_g_per_100=float(sugars_100) if sugars_100 is not None else None,
            sodium_mg_per_100=float(sodium_100) if sodium_100 is not None else None,
            fiber_g_per_100=float(fiber_100) if fiber_100 is not None else None,
            trans_fat_g_per_100=float(trans_100) if trans_100 is not None else None,
            protein_per_100_kcal=float(prot_per_100_kcal) if prot_per_100_kcal is not None else None,
            protein_quality_tier=pq_tier,
            is_fake_fit=bool(is_fake_fit),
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
                pid,
                prof.ingredient_key,
                prof.flavor_profile,
                prof.meal_occasions,
                prof.culinary_roles,
                prof.allergens,
                json.dumps(prof.diet_flags),
                prof.health_score,
                prof.classification_source,
            ),
        )
        profiled += 1
        if prof.ingredient_key:
            lego_matched += 1
            if prof.diet_flags.get("hypertension_safe"):
                hypertension_safe += 1

    templates_seeded = seed_meal_templates(cur)
    stats = {
        "extra_nutrients_updated": extra_updated,
        "profiles_upserted": profiled,
        "lego_matched": lego_matched,
        "lego_hypertension_safe": hypertension_safe,
        "meal_templates_seeded": templates_seeded,
    }
    logger.info("Nutrition enrichment & meal templates backfill: %s", stats)
    return stats


def ensure_database_and_schema(dsn: str | None = None) -> str:
    """Create the target database if missing, apply schema.sql, and seed initial rows."""
    target_dsn = dsn or _resolve_dsn()
    maint_dsn, target_db = _maintenance_dsn(target_dsn)

    with psycopg.connect(maint_dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (target_db,))
            if cur.fetchone() is None:
                cur.execute(
                    sql.SQL("CREATE DATABASE {}").format(sql.Identifier(target_db))
                )

    schema_path = Path(__file__).resolve().parent / "schema.sql"
    schema_sql = schema_path.read_text(encoding="utf-8")

    with psycopg.connect(target_dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(schema_sql)
            cur.execute(
                """
                INSERT INTO supermarkets (slug, name, base_url)
                VALUES
                    ('lider', 'Lider', 'https://www.lider.cl'),
                    ('jumbo', 'Jumbo', 'https://www.jumbo.cl')
                ON CONFLICT (slug) DO NOTHING
                """
            )
            cur.execute("SELECT id FROM supermarkets WHERE slug = 'lider'")
            lider_id = cur.fetchone()[0]
            cur.execute("SELECT id FROM supermarkets WHERE slug = 'jumbo'")
            jumbo_id = cur.fetchone()[0]
            categories = [
                ("lacteos", "Lácteos", "lacteos", "https://www.lider.cl/search?q=lacteos", "https://www.jumbo.cl/busqueda?ft=lacteos"),
                ("carnes-y-aves", "Carnes y Aves", "carnes", "https://www.lider.cl/search?q=carnes", "https://www.jumbo.cl/busqueda?ft=carnes"),
                ("pescados-y-mariscos", "Pescados y Mariscos", "pescados", "https://www.lider.cl/search?q=pescados", "https://www.jumbo.cl/busqueda?ft=pescados"),
                ("huevos", "Huevos", "huevos", "https://www.lider.cl/search?q=huevos", "https://www.jumbo.cl/busqueda?ft=huevos"),
                ("quesos-y-fiambres", "Quesos y Fiambres", "quesos", "https://www.lider.cl/search?q=quesos", "https://www.jumbo.cl/busqueda?ft=quesos"),
                ("panaderia-y-pasteleria", "Panadería y Pastelería", "pan", "https://www.lider.cl/search?q=pan", "https://www.jumbo.cl/busqueda?ft=pan"),
                ("frutas-y-verduras", "Frutas y Verduras", "frutas y verduras", "https://www.lider.cl/search?q=frutas+y+verduras", "https://www.jumbo.cl/busqueda?ft=frutas+y+verduras"),
                ("despensa", "Despensa y Abarrotes", "despensa", "https://www.lider.cl/search?q=despensa", "https://www.jumbo.cl/busqueda?ft=despensa"),
                ("cereales-y-avena", "Cereales y Avena", "avena cereales", "https://www.lider.cl/search?q=avena+cereales", "https://www.jumbo.cl/busqueda?ft=avena+cereales"),
                ("bebidas-y-jugos", "Bebidas y Jugos", "bebidas", "https://www.lider.cl/search?q=bebidas", "https://www.jumbo.cl/busqueda?ft=bebidas"),
                ("congelados", "Congelados", "congelados", "https://www.lider.cl/search?q=congelados", "https://www.jumbo.cl/busqueda?ft=congelados"),
                ("snacks-y-dulces", "Snacks y Dulces", "snacks", "https://www.lider.cl/search?q=snacks", "https://www.jumbo.cl/busqueda?ft=snacks"),
                ("proteinas-y-suplementos", "Proteínas y Suplementos", "proteina", "https://www.lider.cl/search?q=proteina", "https://www.jumbo.cl/busqueda?ft=proteina"),
            ]
            cur.executemany(
                """
                INSERT INTO categories (supermarket_id, slug, name, search_query, start_url, is_active)
                VALUES (%s, %s, %s, %s, %s, TRUE)
                ON CONFLICT (supermarket_id, slug) DO NOTHING
                """,
                [(lider_id, slug, name, query, lider_url) for slug, name, query, lider_url, _ in categories],
            )
            cur.executemany(
                """
                INSERT INTO categories (supermarket_id, slug, name, search_query, start_url, is_active)
                VALUES (%s, %s, %s, %s, %s, TRUE)
                ON CONFLICT (supermarket_id, slug) DO NOTHING
                """,
                [(jumbo_id, slug, name, query, jumbo_url) for slug, name, query, _, jumbo_url in categories],
            )
            cur.execute("DELETE FROM worker_status WHERE worker_name = 'scraper_lane'")
            _reset_stale_in_flight_states(cur)
            _backfill_lider_ean(cur)
            _reconcile_historical_nutrition_and_net_content(cur)
            _reconcile_failed_image_galleries(cur)
            _backfill_hashes_and_initial_specs(cur)
            _backfill_protein_quality(cur)
            _backfill_price_stats_and_benchmarks(cur)
            _backfill_extra_nutrients_and_culinary_profiles(cur)
        conn.commit()

    return target_dsn


if __name__ == "__main__":
    resolved = ensure_database_and_schema()
    print(f"Database initialized: {resolved.rsplit('@', 1)[-1]}")
