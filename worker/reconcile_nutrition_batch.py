"""Batch audit, net-content recomputation, and re-queue script for nutrition_facts."""

from __future__ import annotations

import logging
import os

import psycopg
from psycopg.rows import dict_row

from parsers import parse_net_content
from worker.nutrition_parser import (
    compute_protein_economics_detailed,
    reparse_nutrients_from_raw_rows,
    validate_nutrition_physics,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("reconcile_batch")


def run_batch(dsn: str) -> dict[str, int]:
    """Recompute net_content_value, base_unit, edible content, protein economics, and re-queue invalid OCR rows."""
    stats = {
        "products_scanned": 0,
        "net_content_updated": 0,
        "base_unit_backfilled": 0,
        "checked_nf": 0,
        "updated_economics": 0,
        "requeued_for_pass2": 0,
        "status_verified": 0,
        "status_adjusted": 0,
        "status_doubtful": 0,
    }
    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        # Phase 1: Recompute net_content_value / net_content_unit for all details_ok products
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, name, unit_price, price_current, net_content_value, net_content_unit
                FROM products
                WHERE scrape_status = 'details_ok'
                ORDER BY id
                """
            )
            prods = cur.fetchall()

        with conn.cursor() as cur:
            for p in prods:
                stats["products_scanned"] += 1
                new_val, new_unit = parse_net_content(
                    p.get("name"), p.get("unit_price"), price_current=p.get("price_current")
                )
                if new_val is None or new_unit is None:
                    continue
                old_val = float(p["net_content_value"]) if p["net_content_value"] is not None else None
                old_unit = p.get("net_content_unit")
                if old_val != new_val or old_unit != new_unit:
                    cur.execute(
                        """
                        UPDATE products
                        SET net_content_value = %s,
                            net_content_unit = %s,
                            updated_at = NOW()
                        WHERE id = %s
                        """,
                        (new_val, new_unit, p["id"]),
                    )
                    stats["net_content_updated"] += 1

        # Phase 2: Backfill base_unit from serving_size_unit or products.net_content_unit where missing
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE nutrition_facts nf
                SET base_unit = CASE
                    WHEN nf.serving_size_unit IN ('g', 'ml') THEN nf.serving_size_unit
                    WHEN p.net_content_unit IN ('g', 'ml') THEN p.net_content_unit
                    ELSE NULL
                END
                FROM products p
                WHERE nf.product_id = p.id
                  AND nf.base_unit IS NULL
                  AND (nf.serving_size_unit IN ('g', 'ml') OR p.net_content_unit IN ('g', 'ml'))
                """
            )
            stats["base_unit_backfilled"] = cur.rowcount or 0

        # Phase 3: Re-evaluate nutrition_facts (edible content + economics for all, physics guardrails for image_ocr)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT p.id, p.name, p.category_slug, p.price_current, p.net_content_value, p.net_content_unit,
                       nf.source, nf.serving_size_value, nf.serving_size_unit, nf.base_unit,
                       nf.servings_per_container, nf.energy_kcal_per_100,
                       nf.protein_g_per_100, nf.protein_g_per_serving,
                       nf.carbs_g_per_100, nf.total_fat_g_per_100,
                       nf.total_protein_g_package, nf.clp_per_gram_protein,
                       nf.edible_net_content_value, nf.edible_net_content_unit,
                       nf.edible_content_source, nf.edible_content_status,
                       nf.edible_yield_ratio, nf.edible_yield_reason,
                       nf.raw_table
                FROM products p
                JOIN nutrition_facts nf ON nf.product_id = p.id
                WHERE p.scrape_status = 'details_ok'
                ORDER BY p.id
                """
            )
            rows = cur.fetchall()

        with conn.cursor() as cur:
            for r in rows:
                stats["checked_nf"] += 1
                source = r.get("source")
                raw_table = r.get("raw_table") or {}
                raw_rows = raw_table.get("raw_rows") or []

                parsed_like = {
                    "confidence": raw_table.get("confidence"),
                    "serving_size_value": float(r["serving_size_value"]) if r["serving_size_value"] is not None else None,
                    "energy_kcal_per_100": float(r["energy_kcal_per_100"]) if r["energy_kcal_per_100"] is not None else None,
                    "protein_g_per_100": float(r["protein_g_per_100"]) if r["protein_g_per_100"] is not None else None,
                    "protein_g_per_serving": float(r["protein_g_per_serving"]) if r["protein_g_per_serving"] is not None else None,
                    "carbs_g_per_100": float(r["carbs_g_per_100"]) if r["carbs_g_per_100"] is not None else None,
                    "total_fat_g_per_100": float(r["total_fat_g_per_100"]) if r["total_fat_g_per_100"] is not None else None,
                }

                ok = True
                if source == "image_ocr":
                    ok, _ = validate_nutrition_physics(parsed_like)
                    if not ok and raw_rows:
                        rep = reparse_nutrients_from_raw_rows(
                            raw_rows,
                            serving_size_value=parsed_like["serving_size_value"],
                        )
                        rep["confidence"] = parsed_like["confidence"]
                        rep["serving_size_value"] = parsed_like["serving_size_value"]
                        rep_ok, _ = validate_nutrition_physics(rep)
                        if rep_ok:
                            parsed_like = rep
                            ok = True

                total_prot, clp_per_g, edible_res = compute_protein_economics_detailed(
                    parsed_like.get("protein_g_per_100"),
                    float(r["net_content_value"]) if r["net_content_value"] is not None else None,
                    r.get("price_current"),
                    protein_g_per_serving=parsed_like.get("protein_g_per_serving"),
                    serving_size_value=parsed_like.get("serving_size_value"),
                    servings_per_container=float(r["servings_per_container"]) if r["servings_per_container"] is not None else None,
                    base_unit=r.get("base_unit"),
                    net_content_unit=r.get("net_content_unit"),
                    serving_size_unit=r.get("serving_size_unit"),
                    name=r.get("name"),
                    category_slug=r.get("category_slug"),
                )

                if source == "image_ocr" and (not ok or (edible_res.status != "doubtful" and total_prot is None)):
                    cur.execute("DELETE FROM nutrition_facts WHERE product_id = %s", (r["id"],))
                    cur.execute(
                        "UPDATE products SET ocr_status = 'pending', updated_at = NOW() WHERE id = %s",
                        (r["id"],),
                    )
                    stats["requeued_for_pass2"] += 1
                    continue

                status_key = f"status_{edible_res.status}"
                if status_key in stats:
                    stats[status_key] += 1

                old_tot = float(r["total_protein_g_package"]) if r["total_protein_g_package"] is not None else None
                old_clp = float(r["clp_per_gram_protein"]) if r["clp_per_gram_protein"] is not None else None
                old_ed_val = float(r["edible_net_content_value"]) if r["edible_net_content_value"] is not None else None
                old_ed_ratio = float(r["edible_yield_ratio"]) if r["edible_yield_ratio"] is not None else None
                changed = (
                    old_tot != total_prot
                    or old_clp != clp_per_g
                    or old_ed_val != edible_res.value
                    or r.get("edible_net_content_unit") != edible_res.unit
                    or r.get("edible_content_source") != edible_res.source
                    or r.get("edible_content_status") != edible_res.status
                    or old_ed_ratio != edible_res.yield_ratio
                    or r.get("edible_yield_reason") != edible_res.reason
                )
                if changed:
                    cur.execute(
                        """
                        UPDATE nutrition_facts
                        SET total_protein_g_package = %s,
                            clp_per_gram_protein = %s,
                            edible_net_content_value = %s,
                            edible_net_content_unit = %s,
                            edible_content_source = %s,
                            edible_content_status = %s,
                            edible_yield_ratio = %s,
                            edible_yield_reason = %s,
                            extracted_at = NOW()
                        WHERE product_id = %s
                        """,
                        (
                            total_prot,
                            clp_per_g,
                            edible_res.value,
                            edible_res.unit,
                            edible_res.source,
                            edible_res.status,
                            edible_res.yield_ratio,
                            edible_res.reason,
                            r["id"],
                        ),
                    )
                    stats["updated_economics"] += 1
        conn.commit()
    return stats


if __name__ == "__main__":
    dsn = os.environ["DATABASE_URL"]
    res = run_batch(dsn)
    logger.info("Batch complete: %s", res)
