"use server";

import { cache } from "react";
import { revalidatePath, revalidateTag, unstable_cache } from "next/cache";
import { pool } from "@/lib/db";

function invalidateTag(tag: string) {
  revalidateTag(tag, "max");
}

export type RankingSort =
  | "clp_per_g"
  | "protein_per_100_kcal"
  | "discount_vs_median"
  | "price_per_serving"
  | "protein_per_serving"
  | "serving_size_desc"
  | "protein_per_100"
  | "price_per_100"
  | "savings_clp_desc"
  | "protein_diff_desc";

const PRICE_FRESHNESS_HOURS = Number(process.env.PRICE_FRESHNESS_HOURS || 72);

export type AuditIssueCategory =
  | "atwater_mismatch"
  | "zero_prot_dairy"
  | "extreme_clp_per_g"
  | "suspect_pack_net"
  | "edible_doubtful"
  | "edible_adjusted"
  | "missing_base_unit"
  | "net_content_diff"
  | "nutrition_diff"
  | "extreme_price_ratio"
  | "serving_gt_net"
  | "detail_invalid"
  | "images_unavailable"
  | "missing_nutrition_reocr"
  | "one_sided_nutrition"
  | "missing_price"
  | "missing_nutrition_no_photo"
  | "missing_net_content"
  | "missing_ean"
  | "missing_serving_size";

export type AuditResolutionType = "unfixable_source" | "verified_ok";
export type AuditTriageFilter = "open" | "resolved" | "all";

const SINGLE_AUDIT_CONDITIONS: Record<
  Exclude<AuditIssueCategory, "net_content_diff" | "nutrition_diff" | "one_sided_nutrition" | "extreme_price_ratio">,
  string
> = {
  suspect_pack_net: `p.scrape_status = 'details_ok'
    AND p.name ~* '\\ypack\\y|\\ymultipack\\y'
    AND p.net_content_value IS NOT NULL
    AND p.net_content_value <= 250
    AND p.name !~* '(\\d+\\s*(?:g|gr|ml|cc)\\s+\\d+\\s*un\\.?|\\bmultipack\\s+\\d+\\s*un\\.?)'`,
  atwater_mismatch: `p.scrape_status = 'details_ok'
    AND nf.energy_kcal_per_100 >= 20
    AND nf.protein_g_per_100 IS NOT NULL
    AND nf.carbs_g_per_100 IS NOT NULL
    AND nf.total_fat_g_per_100 IS NOT NULL
    AND ABS((4*nf.protein_g_per_100 + 4*nf.carbs_g_per_100 + 9*nf.total_fat_g_per_100) - nf.energy_kcal_per_100) / nf.energy_kcal_per_100 > 0.35`,
  zero_prot_dairy: `p.scrape_status = 'details_ok'
    AND nf.protein_g_per_100 = 0
    AND p.name ~* 'yoghurt|yogurt|leche|queso|quesillo|ricotta|kefir'
    AND p.name !~* 'saborizante|margarina|suced[aá]neo|vegetal|sin leche|coyac|dulce de leche'`,
  serving_gt_net: `p.scrape_status = 'details_ok'
    AND nf.serving_size_value IS NOT NULL
    AND p.net_content_value IS NOT NULL
    AND nf.serving_size_value > p.net_content_value * 1.15
    AND (nf.serving_size_value - p.net_content_value) > 15
    AND p.name !~* 'polvo|concentrado|saborizante'`,
  extreme_clp_per_g: `p.scrape_status = 'details_ok'
    AND nf.clp_per_gram_protein IS NOT NULL
    AND (nf.clp_per_gram_protein < 15 OR (nf.clp_per_gram_protein > 1500 AND COALESCE(nf.protein_g_per_100, 0) > 1.5))`,
  edible_doubtful: `p.scrape_status = 'details_ok'
    AND nf.edible_content_status = 'doubtful'`,
  edible_adjusted: `p.scrape_status = 'details_ok'
    AND nf.edible_content_status = 'adjusted'`,
  detail_invalid: `p.scrape_status = 'detail_invalid'`,
  images_unavailable: `p.scrape_status = 'details_ok' AND p.ocr_status = 'images_unavailable'`,
  missing_nutrition_reocr: `p.scrape_status = 'details_ok' AND nf.product_id IS NULL AND p.ocr_status <> 'images_unavailable' AND COALESCE(ic.dl_imgs, 0) >= 2`,
  missing_nutrition_no_photo: `p.scrape_status = 'details_ok' AND nf.product_id IS NULL AND p.ocr_status <> 'images_unavailable' AND COALESCE(ic.dl_imgs, 0) <= 1`,
  missing_net_content: `p.scrape_status = 'details_ok' AND p.net_content_value IS NULL`,
  missing_ean: `p.scrape_status = 'details_ok' AND p.ean IS NULL`,
  missing_base_unit: `p.scrape_status = 'details_ok' AND nf.product_id IS NOT NULL AND nf.base_unit IS NULL`,
  missing_serving_size: `p.scrape_status = 'details_ok' AND nf.product_id IS NOT NULL AND nf.serving_size_value IS NULL`,
  missing_price: `p.scrape_status = 'details_ok' AND (p.price_current IS NULL OR p.price_current <= 0)`,
};

const RANKING_BLOCKING_AUDIT_KEYS = [
  "atwater_mismatch",
  "zero_prot_dairy",
  "extreme_clp_per_g",
  "suspect_pack_net",
  "serving_gt_net",
  "missing_base_unit",
] as const;

function buildRankingAuditSafeWhere(okKeysExpr = "ar_ok.keys"): string {
  const anomalyChecks = RANKING_BLOCKING_AUDIT_KEYS.map(
    (k) =>
      `NOT ((${SINGLE_AUDIT_CONDITIONS[k]}) AND NOT ('${k}' = ANY(COALESCE(${okKeysExpr}, ARRAY[]::text[]))))`
  ).join("\n      AND ");
  return `p.scrape_status <> 'detail_invalid'\n      AND ${anomalyChecks}`;
}

export interface RankingFilters {
  category?: string;
  supermarket?: string;
  search?: string;
  onlyWithNutrition?: boolean;
  comparable?: boolean;
  nutritionMismatch?: boolean;
  calorieDeficit?: boolean;
  hideFakeFit?: boolean;
  onlyRealDeals?: boolean;
  includeDelisted?: boolean;
  winner?: "all" | "lider" | "jumbo";
  groupByEan?: boolean;
  sort?: RankingSort;
  dir?: "asc" | "desc";
  limit?: number;
  page?: number;
}

type CategoryBand = {
  cat_p25: number | null;
  cat_p75: number | null;
  cat_min_clp: number | null;
};

const getCachedCategoryBands = unstable_cache(
  async (): Promise<Record<string, CategoryBand>> => {
    const res = await pool.query(
      `
      SELECT
        p_b.category_slug,
        PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY nf_b.clp_per_gram_protein) AS cat_p25,
        PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY nf_b.clp_per_gram_protein) AS cat_p75,
        MIN(nf_b.clp_per_gram_protein) AS cat_min_clp
      FROM products p_b
      JOIN nutrition_facts nf_b ON nf_b.product_id = p_b.id
      WHERE COALESCE(p_b.catalog_status, 'active') <> 'delisted'
        AND nf_b.clp_per_gram_protein IS NOT NULL
        AND nf_b.clp_per_gram_protein > 0
      GROUP BY p_b.category_slug
      `
    );
    const map: Record<string, CategoryBand> = {};
    for (const row of res.rows) {
      if (row.category_slug) {
        map[row.category_slug] = {
          cat_p25: row.cat_p25 !== null ? Number(row.cat_p25) : null,
          cat_p75: row.cat_p75 !== null ? Number(row.cat_p75) : null,
          cat_min_clp: row.cat_min_clp !== null ? Number(row.cat_min_clp) : null,
        };
      }
    }
    return map;
  },
  ["category-bands-v1"],
  { revalidate: 120 }
);

const getCachedHomeShellData = unstable_cache(
  async () => {
    const [categoriesRes, ocrDoneRes] = await Promise.all([
      pool.query(`
        SELECT DISTINCT ON (c.slug) c.slug, c.name
        FROM categories c
        ORDER BY c.slug, c.id ASC
      `),
      pool.query(`SELECT COUNT(*)::int AS ocr_done FROM products WHERE ocr_status = 'done'`),
    ]);
    return {
      categories: categoriesRes.rows as Array<{ slug: string; name: string }>,
      ocrDone: Number(ocrDoneRes.rows[0]?.ocr_done || 0),
    };
  },
  ["home-shell-data-v1"],
  { revalidate: 60 }
);

export async function getHomeShellData() {
  return getCachedHomeShellData();
}

async function queryNutritionRanking(filters: RankingFilters = {}) {
  const limit = Math.min(Math.max(filters.limit ?? 15, 1), 200);
  let page = Math.max(Math.floor(filters.page ?? 1), 1);

  const defaultDirMap: Record<RankingSort, "asc" | "desc"> = {
    clp_per_g: "asc",
    protein_per_100_kcal: "desc",
    discount_vs_median: "desc",
    price_per_serving: "asc",
    protein_per_serving: "desc",
    serving_size_desc: "desc",
    protein_per_100: "desc",
    price_per_100: "asc",
    savings_clp_desc: "desc",
    protein_diff_desc: "desc",
  };
  const activeSort: RankingSort = filters.sort && filters.sort in defaultDirMap ? filters.sort : "clp_per_g";
  const activeDir = (filters.dir === "asc" || filters.dir === "desc" ? filters.dir : defaultDirMap[activeSort]).toUpperCase();
  const orderByMap: Record<RankingSort, string> = {
    clp_per_g: `clp_per_gram_protein ${activeDir} NULLS LAST, protein_g_per_100 DESC NULLS LAST, price_current ASC NULLS LAST`,
    protein_per_100_kcal: `protein_per_100_kcal ${activeDir} NULLS LAST, clp_per_gram_protein ASC NULLS LAST`,
    discount_vs_median: `discount_vs_median_pct ${activeDir} NULLS LAST, clp_per_gram_protein ASC NULLS LAST`,
    price_per_serving: `price_per_serving ${activeDir} NULLS LAST, clp_per_gram_protein ASC NULLS LAST`,
    protein_per_serving: `protein_g_per_serving ${activeDir} NULLS LAST, clp_per_gram_protein ASC NULLS LAST`,
    serving_size_desc: `serving_size_value ${activeDir} NULLS LAST, clp_per_gram_protein ASC NULLS LAST`,
    protein_per_100: `protein_g_per_100 ${activeDir} NULLS LAST, clp_per_gram_protein ASC NULLS LAST`,
    price_per_100: `price_per_100 ${activeDir} NULLS LAST, clp_per_gram_protein ASC NULLS LAST`,
    savings_clp_desc: `ABS(competitor_price - price_current) ${activeDir} NULLS LAST, clp_per_gram_protein ASC NULLS LAST`,
    protein_diff_desc: `ABS(competitor_clp_per_gram_protein - clp_per_gram_protein) ${activeDir} NULLS LAST, clp_per_gram_protein ASC NULLS LAST`,
  };
  const orderBy = orderByMap[activeSort];

  const innerConditions: string[] = [buildRankingAuditSafeWhere("ar_ok.keys")];
  const innerParams: unknown[] = [];
  if (!filters.includeDelisted) {
    innerConditions.push(`COALESCE(p.catalog_status, 'active') <> 'delisted'`);
  }
  if (filters.category && filters.category !== "all") {
    innerParams.push(filters.category);
    innerConditions.push(`p.category_slug = $${innerParams.length}`);
  }
  if (filters.supermarket && filters.supermarket !== "all") {
    innerParams.push(filters.supermarket);
    innerConditions.push(`s.slug = $${innerParams.length}`);
  }
  if (filters.search && filters.search.trim()) {
    innerParams.push(`%${filters.search.trim()}%`);
    innerConditions.push(`(p.name ILIKE $${innerParams.length} OR p.brand ILIKE $${innerParams.length})`);
  }
  if (filters.hideFakeFit) {
    innerConditions.push(`COALESCE(p.is_fake_fit, FALSE) IS FALSE`);
  }
  const innerWhere = innerConditions.length > 0 ? `WHERE ${innerConditions.join(" AND ")}` : "";
  innerParams.push(PRICE_FRESHNESS_HOURS);
  const fIdx = innerParams.length;

  const outerConditions: string[] = [];
  if (filters.onlyWithNutrition) {
    outerConditions.push(`(COALESCE(protein_g_per_100, 0) > 0 OR COALESCE(protein_g_per_serving, 0) > 0)`);
  }
  if (filters.comparable) {
    outerConditions.push(`has_exact_ean_match IS TRUE`);
  }
  if (filters.nutritionMismatch) {
    outerConditions.push(`has_nutrition_mismatch IS TRUE`);
  }
  if (filters.calorieDeficit) {
    outerConditions.push(`protein_per_100_kcal >= 10`);
  }
  if (filters.onlyRealDeals) {
    outerConditions.push(`is_real_deal IS TRUE`);
  }
  if (activeSort === "protein_per_serving") {
    outerConditions.push(`protein_g_per_serving > 0`);
  }
  if (filters.winner === "lider" || filters.winner === "jumbo") {
    innerParams.push(filters.winner);
    const wIdx = innerParams.length;
    outerConditions.push(
      `(supermarket_slug = $${wIdx} AND is_eligible_offer IS TRUE AND competitor_price IS NOT NULL AND price_current < competitor_price)`
    );
  }
  const outerWhere = outerConditions.length > 0 ? `WHERE ${outerConditions.join(" AND ")}` : "";

  const baseParams = [...innerParams];
  innerParams.push(limit);
  const lIdx = innerParams.length;
  innerParams.push((page - 1) * limit);
  const oIdx = innerParams.length;

  const needsComparableCheck = Boolean(filters.comparable);
  const needsMismatchCheck = Boolean(filters.nutritionMismatch);
  const needsCompetitorJoin =
    filters.winner === "lider" ||
    filters.winner === "jumbo" ||
    activeSort === "savings_clp_desc" ||
    activeSort === "protein_diff_desc";
  const requireOwnNutrition = Boolean(filters.calorieDeficit);
  const requireRealDeal = Boolean(filters.onlyRealDeals);
  const needsEanRef = !requireOwnNutrition;

  const sql = `
    WITH audit_verified AS (
      SELECT product_id, ARRAY_AGG(issue_key) AS keys
      FROM audit_resolutions
      WHERE resolution = 'verified_ok'
      GROUP BY product_id
    ),
    ${
      needsEanRef
        ? `ean_ref AS (
      SELECT DISTINCT ON (p2.ean, nf2.base_unit)
        p2.ean,
        p2.supermarket_id AS ref_supermarket_id,
        nf2.base_unit,
        nf2.protein_g_per_100,
        s2.name AS supermarket_name
      FROM nutrition_facts nf2
      JOIN products p2 ON p2.id = nf2.product_id
      JOIN supermarkets s2 ON s2.id = p2.supermarket_id
      WHERE p2.ean IS NOT NULL
        AND nf2.protein_g_per_100 > 0
        AND nf2.base_unit IS NOT NULL
      ORDER BY p2.ean, nf2.base_unit, nf2.extracted_at DESC NULLS LAST, p2.id ASC
    ),
    `
        : ""
    }base AS (
      SELECT
        p.id,
        p.sku,
        p.ean,
        p.canonical_key,
        p.name,
        p.brand,
        p.category_slug,
        p.url,
        p.image_url,
        p.net_content_value,
        p.net_content_unit,
        p.price_current,
        p.price_normal,
        p.unit_price,
        p.in_stock,
        p.price_updated_at,
        p.stock_checked_at,
        p.last_seen_at,
        p.catalog_status,
        p.protein_quality_tier,
        p.is_fake_fit,
        p.protein_quality_flags,
        p.scrape_status,
        p.ocr_status,
        s.slug AS supermarket_slug,
        s.name AS supermarket_name,
        ps.avg_price_60d,
        ps.median_price_60d,
        ps.time_weighted_avg_60d,
        ps.min_price_60d,
        ps.max_price_60d,
        ps.observations_60d,
        ps.days_observed_60d,
        ps.discount_vs_median_pct,
        COALESCE(ps.is_real_deal, FALSE) AS is_real_deal,
        COALESCE(ps.is_inflated_discount, FALSE) AS is_inflated_discount,
        nf.protein_kcal_pct,
        COALESCE(
          nf.protein_per_100_kcal,
          CASE
            WHEN COALESCE(nf.energy_kcal_per_100, 0) > 0 AND nf.protein_g_per_100 IS NOT NULL
            THEN ROUND(LEAST(25.0, (nf.protein_g_per_100 / nf.energy_kcal_per_100) * 100.0), 2)
            ELSE NULL
          END
        ) AS protein_per_100_kcal,
        nf.kcal_for_20g_protein,
        nf.sugars_g_per_100,
        (
          p.in_stock IS TRUE
          AND COALESCE(p.catalog_status, 'active') = 'active'
          AND p.price_current > 0
          AND p.price_updated_at >= NOW() - make_interval(hours => $${fIdx})
          AND p.stock_checked_at >= NOW() - make_interval(hours => $${fIdx})
        ) AS is_eligible_offer,
        ${
          needsComparableCheck
            ? `(
          p.ean IS NOT NULL
          AND EXISTS (
            SELECT 1 FROM products p2
            WHERE p2.ean = p.ean AND p2.supermarket_id <> p.supermarket_id
          )
        )`
            : `FALSE`
        } AS has_exact_ean_match,
        ${
          needsMismatchCheck
            ? `(
          p.ean IS NOT NULL
          AND nf.product_id IS NOT NULL
          AND EXISTS (
            SELECT 1
            FROM products p4
            JOIN nutrition_facts nf4 ON nf4.product_id = p4.id
            WHERE p4.ean = p.ean
              AND p4.supermarket_id <> p.supermarket_id
              AND (
                ABS(COALESCE(nf.protein_g_per_100, 0) - COALESCE(nf4.protein_g_per_100, 0)) > 0.5
                OR ABS(COALESCE(nf.energy_kcal_per_100, 0) - COALESCE(nf4.energy_kcal_per_100, 0)) > 10
                OR (nf.base_unit IS NOT NULL AND nf4.base_unit IS NOT NULL AND nf.base_unit <> nf4.base_unit)
              )
          )
        )`
            : `FALSE`
        } AS has_nutrition_mismatch,
        ${
          needsCompetitorJoin
            ? `comp.id AS competitor_id,
        comp.price_current AS competitor_price,
        comp.supermarket_name AS competitor_supermarket,
        comp.supermarket_slug AS competitor_supermarket_slug,
        comp.url AS competitor_url,
        comp.clp_per_gram_protein AS competitor_clp_per_gram_protein,
        comp.total_protein_g_package AS competitor_total_protein_g_package,
        comp.protein_g_per_100 AS competitor_protein_g_per_100,`
            : `NULL::bigint AS competitor_id,
        NULL::numeric AS competitor_price,
        NULL::text AS competitor_supermarket,
        NULL::text AS competitor_supermarket_slug,
        NULL::text AS competitor_url,
        NULL::numeric AS competitor_clp_per_gram_protein,
        NULL::numeric AS competitor_total_protein_g_package,
        NULL::numeric AS competitor_protein_g_per_100,`
        }
        nf.serving_size_text,
        nf.serving_size_value,
        nf.serving_size_unit,
        nf.servings_per_container,
        nf.edible_net_content_value,
        nf.edible_net_content_unit,
        nf.edible_content_source,
        nf.edible_content_status,
        nf.edible_yield_ratio,
        nf.edible_yield_reason,
        nf.total_protein_g_package AS stored_total_protein_g_package,
        CASE
          WHEN nf.edible_content_status = 'doubtful' THEN NULL
          WHEN nf.edible_net_content_value > 0 AND nf.edible_net_content_unit IN ('g', 'ml')
            THEN nf.edible_net_content_value
          WHEN nf.serving_size_value > 0 AND nf.servings_per_container > 0 AND nf.serving_size_unit IN ('g', 'ml')
            THEN ROUND(nf.serving_size_value * nf.servings_per_container, 2)
          WHEN p.net_content_value > 0 AND p.net_content_unit IN ('g', 'ml')
            THEN p.net_content_value
          ELSE NULL
        END AS effective_net_content,
        CASE
          WHEN nf.edible_content_status = 'doubtful' THEN NULL
          WHEN nf.edible_net_content_value > 0 AND nf.edible_net_content_unit IN ('g', 'ml')
            THEN nf.edible_net_content_unit
          WHEN nf.serving_size_value > 0 AND nf.servings_per_container > 0 AND nf.serving_size_unit IN ('g', 'ml')
            THEN nf.serving_size_unit
          WHEN p.net_content_value > 0 AND p.net_content_unit IN ('g', 'ml')
            THEN p.net_content_unit
          ELSE NULL
        END AS base_unit,
        CASE
          WHEN nf.edible_content_status = 'doubtful' THEN NULL
          WHEN nf.edible_content_source = 'nutrition_table' AND nf.servings_per_container > 0
            THEN nf.servings_per_container
          WHEN COALESCE(NULLIF(nf.edible_net_content_value, 0), NULLIF(p.net_content_value, 0)) > 0
           AND nf.serving_size_value > 0
           AND nf.serving_size_unit = COALESCE(nf.edible_net_content_unit, p.net_content_unit)
            THEN ROUND(COALESCE(NULLIF(nf.edible_net_content_value, 0), p.net_content_value) / nf.serving_size_value, 1)
          WHEN nf.servings_per_container > 0
            THEN nf.servings_per_container
          ELSE NULL
        END AS effective_servings,
        CASE
          WHEN nf.protein_g_per_100 IS NOT NULL OR nf.protein_g_per_serving IS NOT NULL THEN NULL
          ELSE ${needsEanRef ? "nf_ref.supermarket_name" : "NULL::text"}
        END AS nutrition_ref_supermarket,
        COALESCE(
          nf.energy_kcal_per_100,
          CASE WHEN nf.base_unit IS NOT NULL AND nf.serving_size_unit = nf.base_unit AND nf.serving_size_value > 0
            THEN ROUND((nf.energy_kcal_per_serving * 100.0) / nf.serving_size_value, 2)
            ELSE NULL END
        ) AS energy_kcal_per_100,
        COALESCE(
          nf.protein_g_per_100,
          CASE WHEN nf.base_unit IS NOT NULL AND nf.serving_size_unit = nf.base_unit AND nf.serving_size_value > 0
            THEN ROUND((nf.protein_g_per_serving * 100.0) / nf.serving_size_value, 2)
            ELSE NULL END${needsEanRef ? ",\n          nf_ref.protein_g_per_100" : ""}
        ) AS protein_g_per_100,
        COALESCE(
          nf.protein_g_per_serving,
          CASE WHEN nf.base_unit IS NOT NULL AND nf.serving_size_unit = nf.base_unit AND nf.serving_size_value > 0
            THEN ROUND((nf.protein_g_per_100 * nf.serving_size_value) / 100.0, 2)
            ELSE NULL END
        ) AS protein_g_per_serving,
        CASE
          WHEN (nf.protein_g_per_100 IS NOT NULL OR nf.protein_g_per_serving IS NOT NULL)
            THEN nf.base_unit
          ELSE ${needsEanRef ? "nf_ref.base_unit" : "NULL::text"}
        END AS eff_nf_base_unit,
        nf.protein_g_per_serving AS own_protein_per_serving,
        nf.servings_per_container AS own_servings_per_container
      FROM products p
      JOIN supermarkets s ON s.id = p.supermarket_id
      ${requireOwnNutrition ? "JOIN" : "LEFT JOIN"} nutrition_facts nf ON nf.product_id = p.id
      ${requireRealDeal ? "JOIN product_price_stats ps ON ps.product_id = p.id AND ps.is_real_deal IS TRUE" : "LEFT JOIN product_price_stats ps ON ps.product_id = p.id"}
      LEFT JOIN audit_verified ar_ok ON ar_ok.product_id = p.id
      ${
        needsEanRef
          ? `LEFT JOIN ean_ref nf_ref
        ON nf.protein_g_per_100 IS NULL
       AND nf.protein_g_per_serving IS NULL
       AND p.ean IS NOT NULL
       AND nf_ref.ean = p.ean
       AND nf_ref.ref_supermarket_id <> p.supermarket_id
       AND nf_ref.base_unit = (
         CASE
           WHEN p.net_content_value > 0 AND p.net_content_unit IN ('g', 'ml') THEN p.net_content_unit
           WHEN nf.serving_size_value > 0 AND nf.servings_per_container > 0 AND nf.serving_size_unit IN ('g', 'ml') THEN nf.serving_size_unit
           ELSE NULL
         END
       )`
          : ""
      }
      ${
        needsCompetitorJoin
          ? `LEFT JOIN LATERAL (
        SELECT
          p3.id, p3.price_current, p3.url,
          s3.name AS supermarket_name, s3.slug AS supermarket_slug,
          nf3.clp_per_gram_protein, nf3.total_protein_g_package, nf3.protein_g_per_100
        FROM products p3
        JOIN supermarkets s3 ON s3.id = p3.supermarket_id
        LEFT JOIN nutrition_facts nf3 ON nf3.product_id = p3.id
        WHERE p.ean IS NOT NULL
          AND p3.ean = p.ean
          AND p3.supermarket_id <> p.supermarket_id
          AND p3.in_stock IS TRUE
          AND p3.price_current > 0
          AND p3.price_updated_at >= NOW() - make_interval(hours => $${fIdx})
          AND p3.stock_checked_at >= NOW() - make_interval(hours => $${fIdx})
        ORDER BY p3.price_current ASC, p3.price_updated_at DESC NULLS LAST, p3.id ASC
        LIMIT 1
      ) comp ON TRUE`
          : ""
      }
      ${innerWhere}
    ),
    computed AS (
      SELECT
        *,
        CASE
          WHEN edible_content_status = 'doubtful' THEN NULL
          WHEN stored_total_protein_g_package IS NOT NULL THEN stored_total_protein_g_package
          WHEN protein_g_per_100 > 0 AND eff_nf_base_unit IS NOT NULL AND base_unit IS NOT NULL AND eff_nf_base_unit = base_unit AND effective_net_content > 0
            THEN ROUND((protein_g_per_100 * effective_net_content) / 100.0, 2)
          WHEN own_protein_per_serving > 0 AND own_servings_per_container > 0
            THEN ROUND(own_protein_per_serving * own_servings_per_container, 2)
          ELSE NULL
        END AS total_protein_g_package
      FROM base
    ),
    ranked AS (
      SELECT
        *,
        CASE
          WHEN price_current > 0 AND total_protein_g_package > 0
          THEN ROUND((price_current::numeric / total_protein_g_package), 2)
          ELSE NULL
        END AS clp_per_gram_protein,
        CASE
          WHEN price_current > 0 AND effective_net_content > 0
          THEN ROUND((price_current * 100.0) / effective_net_content, 0)
          ELSE NULL
        END AS price_per_100,
        CASE
          WHEN price_current > 0 AND effective_servings > 0
          THEN ROUND(price_current / effective_servings, 0)
          ELSE NULL
        END AS price_per_serving,
        CASE
          WHEN price_current > 0 AND total_protein_g_package > 0
          THEN ROUND((price_current::numeric / total_protein_g_package) * 20.0, 0)
          ELSE NULL
        END AS cost_per_20g_protein,
        CASE
          WHEN protein_g_per_serving > 0
          THEN ROUND(20.0 / protein_g_per_serving, 1)
          ELSE NULL
        END AS servings_for_20g_protein
      FROM computed
      ${outerWhere}
    ),
    deduped AS (
      ${
        filters.groupByEan
          ? `SELECT * FROM (
               SELECT *, ROW_NUMBER() OVER (PARTITION BY COALESCE('ean:' || NULLIF(ean, ''), 'id:' || id::text) ORDER BY ${orderBy}) AS _rn
               FROM ranked
             ) _t WHERE _rn = 1`
          : `SELECT * FROM ranked`
      }
    )
  `;

  const dataSql = `
    ${sql}
    SELECT *, COUNT(*) OVER()::int AS total_count
    FROM deduped
    ORDER BY ${orderBy}
    LIMIT $${lIdx} OFFSET $${oIdx}
  `;

  const [{ rows: initialRows }, bandsMap] = await Promise.all([
    pool.query(dataSql, innerParams),
    getCachedCategoryBands(),
  ]);
  let rows = initialRows;
  let total = rows.length > 0 ? Number(rows[0].total_count) : 0;

  if (rows.length === 0 && page > 1) {
    const countRes = await pool.query(`${sql} SELECT COUNT(*)::int AS total_count FROM deduped`, baseParams);
    total = Number(countRes.rows[0]?.total_count || 0);
    if (total > 0) {
      page = Math.max(1, Math.ceil(total / limit));
      const clampedParams = [...baseParams, limit, (page - 1) * limit];
      const retryRes = await pool.query(dataSql, clampedParams);
      rows = retryRes.rows;
    } else {
      page = 1;
    }
  }

  const enrichedRows = rows.map((row: any) => {
    const band = row.category_slug ? bandsMap[row.category_slug] : undefined;
    return {
      ...row,
      cat_p25: band?.cat_p25 ?? null,
      cat_p75: band?.cat_p75 ?? null,
      cat_min_clp: band?.cat_min_clp ?? null,
    };
  });

  return {
    rows: enrichedRows,
    total,
    page,
    pageSize: limit,
    totalPages: Math.max(1, Math.ceil(total / limit)),
  };
}

const getCachedNutritionRanking = unstable_cache(
  async (serializedFilters: string) => {
    const parsed = JSON.parse(serializedFilters) as RankingFilters;
    return queryNutritionRanking(parsed);
  },
  ["nutrition-ranking-v3"],
  { revalidate: 30, tags: ["ranking"] }
);

export async function getNutritionRanking(filters: RankingFilters = {}) {
  if (filters.search && filters.search.trim()) {
    return queryNutritionRanking(filters);
  }
  const normalized: RankingFilters = {
    category: filters.category || "all",
    supermarket: filters.supermarket || "all",
    onlyWithNutrition: Boolean(filters.onlyWithNutrition),
    comparable: Boolean(filters.comparable),
    nutritionMismatch: Boolean(filters.nutritionMismatch),
    calorieDeficit: Boolean(filters.calorieDeficit),
    hideFakeFit: Boolean(filters.hideFakeFit),
    onlyRealDeals: Boolean(filters.onlyRealDeals),
    includeDelisted: Boolean(filters.includeDelisted),
    winner: filters.winner || "all",
    groupByEan: Boolean(filters.groupByEan),
    sort: filters.sort || "clp_per_g",
    dir: filters.dir,
    limit: filters.limit ?? 15,
    page: filters.page ?? 1,
  };
  return getCachedNutritionRanking(JSON.stringify(normalized));
}

export async function getWorkerDashboard() {
  const [workersRes, countsRes, categoriesRes, supermarketsRes] = await Promise.all([
    pool.query(`SELECT * FROM worker_status ORDER BY worker_name ASC`),
    pool.query(`
      SELECT
        COUNT(*)::int AS total_products,
        COUNT(*) FILTER (WHERE scrape_status = 'pending_details')::int AS pending_details,
        COUNT(*) FILTER (WHERE scrape_status = 'fetching_details')::int AS fetching_details,
        COUNT(*) FILTER (WHERE scrape_status = 'details_ok')::int AS details_ok,
        COUNT(*) FILTER (WHERE scrape_status = 'details_ok' AND ocr_status = 'pending')::int AS pending_ocr,
        COUNT(*) FILTER (WHERE ocr_status = 'processing')::int AS processing_ocr,
        COUNT(*) FILTER (WHERE ocr_status = 'done')::int AS ocr_done,
        COUNT(*) FILTER (WHERE ocr_status = 'no_table_found')::int AS no_table_found
      FROM products
    `),
    pool.query(`
      SELECT c.*, s.slug AS supermarket_slug, s.name AS supermarket_name
      FROM categories c
      JOIN supermarkets s ON s.id = c.supermarket_id
      ORDER BY c.id ASC
    `),
    pool.query(`SELECT id, slug, name FROM supermarkets ORDER BY name ASC`),
  ]);

  return {
    workers: workersRes.rows,
    counts: countsRes.rows[0] ?? {
      total_products: 0,
      pending_details: 0,
      fetching_details: 0,
      details_ok: 0,
      pending_ocr: 0,
      processing_ocr: 0,
      ocr_done: 0,
      no_table_found: 0,
    },
    categories: categoriesRes.rows,
    supermarkets: supermarketsRes.rows,
  };
}

const getProductDetailCached = cache(async (id: number) => {
  const prodRes = await pool.query(
    `
    WITH base AS (
      SELECT p.*, s.slug AS supermarket_slug, s.name AS supermarket_name,
             nf.source AS nutrition_source,
             nf.serving_size_text, nf.serving_size_value, nf.serving_size_unit, nf.servings_per_container,
             nf.edible_net_content_value, nf.edible_net_content_unit,
             nf.edible_content_source, nf.edible_content_status,
             nf.edible_yield_ratio, nf.edible_yield_reason,
             CASE
               WHEN nf.edible_content_status = 'doubtful' THEN NULL
               WHEN nf.edible_net_content_value > 0 AND nf.edible_net_content_unit IN ('g', 'ml')
                 THEN nf.edible_net_content_value
               WHEN nf.serving_size_value > 0 AND nf.servings_per_container > 0
                 THEN ROUND(nf.serving_size_value * nf.servings_per_container, 2)
               ELSE NULLIF(p.net_content_value, 0)
             END AS effective_net_content,
             COALESCE(nf.edible_net_content_unit, p.net_content_unit, nf.serving_size_unit, 'g') AS base_unit,
             CASE
               WHEN nf.edible_content_status = 'doubtful' THEN NULL
               WHEN nf.edible_content_source = 'nutrition_table' AND nf.servings_per_container > 0
                 THEN nf.servings_per_container
               WHEN COALESCE(NULLIF(nf.edible_net_content_value, 0), NULLIF(p.net_content_value, 0)) > 0
                AND nf.serving_size_value > 0
                 THEN ROUND(COALESCE(NULLIF(nf.edible_net_content_value, 0), p.net_content_value) / nf.serving_size_value, 1)
               ELSE NULLIF(nf.servings_per_container, 0)
             END AS effective_servings,
             COALESCE(nf.energy_kcal_per_100, ROUND((nf.energy_kcal_per_serving * 100.0) / NULLIF(nf.serving_size_value, 0), 2)) AS energy_kcal_per_100,
             COALESCE(nf.protein_g_per_100, ROUND((nf.protein_g_per_serving * 100.0) / NULLIF(nf.serving_size_value, 0), 2)) AS protein_g_per_100,
             COALESCE(nf.total_fat_g_per_100, ROUND((nf.total_fat_g_per_serving * 100.0) / NULLIF(nf.serving_size_value, 0), 2)) AS total_fat_g_per_100,
             COALESCE(nf.saturated_fat_g_per_100, ROUND((nf.saturated_fat_g_per_serving * 100.0) / NULLIF(nf.serving_size_value, 0), 2)) AS saturated_fat_g_per_100,
             COALESCE(nf.carbs_g_per_100, ROUND((nf.carbs_g_per_serving * 100.0) / NULLIF(nf.serving_size_value, 0), 2)) AS carbs_g_per_100,
             COALESCE(nf.sugars_g_per_100, ROUND((nf.sugars_g_per_serving * 100.0) / NULLIF(nf.serving_size_value, 0), 2)) AS sugars_g_per_100,
             COALESCE(nf.sodium_mg_per_100, ROUND((nf.sodium_mg_per_serving * 100.0) / NULLIF(nf.serving_size_value, 0), 2)) AS sodium_mg_per_100,
             COALESCE(nf.energy_kcal_per_serving, ROUND((nf.energy_kcal_per_100 * nf.serving_size_value) / 100.0, 2)) AS energy_kcal_per_serving,
             COALESCE(nf.protein_g_per_serving, ROUND((nf.protein_g_per_100 * nf.serving_size_value) / 100.0, 2)) AS protein_g_per_serving,
             COALESCE(nf.total_fat_g_per_serving, ROUND((nf.total_fat_g_per_100 * nf.serving_size_value) / 100.0, 2)) AS total_fat_g_per_serving,
             COALESCE(nf.saturated_fat_g_per_serving, ROUND((nf.saturated_fat_g_per_100 * nf.serving_size_value) / 100.0, 2)) AS saturated_fat_g_per_serving,
             COALESCE(nf.carbs_g_per_serving, ROUND((nf.carbs_g_per_100 * nf.serving_size_value) / 100.0, 2)) AS carbs_g_per_serving,
             COALESCE(nf.sugars_g_per_serving, ROUND((nf.sugars_g_per_100 * nf.serving_size_value) / 100.0, 2)) AS sugars_g_per_serving,
             COALESCE(nf.sodium_mg_per_serving, ROUND((nf.sodium_mg_per_100 * nf.serving_size_value) / 100.0, 2)) AS sodium_mg_per_serving,
             nf.total_protein_g_package, nf.clp_per_gram_protein,
             nf.protein_kcal_pct, nf.protein_per_100_kcal, nf.kcal_for_20g_protein
      FROM products p
      JOIN supermarkets s ON s.id = p.supermarket_id
      LEFT JOIN nutrition_facts nf ON nf.product_id = p.id
      WHERE p.id = $1
    )
    SELECT
      *,
      CASE
        WHEN price_current > 0 AND effective_net_content > 0
        THEN ROUND((price_current * 100.0) / effective_net_content, 0)
        ELSE NULL
      END AS price_per_100,
      CASE
        WHEN price_current > 0 AND effective_servings > 0
        THEN ROUND(price_current / effective_servings, 0)
        ELSE NULL
      END AS price_per_serving,
      CASE
        WHEN clp_per_gram_protein > 0
        THEN ROUND(clp_per_gram_protein * 20.0, 0)
        ELSE NULL
      END AS cost_per_20g_protein,
      CASE
        WHEN protein_g_per_serving > 0
        THEN ROUND(20.0 / protein_g_per_serving, 1)
        ELSE NULL
      END AS servings_for_20g_protein
    FROM base
    `,
    [id]
  );
  const product = prodRes.rows[0];
  if (!product) return null;

  const [imagesRes, historyRes, statsRes, specRes, alertsRes, benchmarks, exactRes, candidateRes] = await Promise.all([
    pool.query(
      `SELECT id, product_id, position, source_url, local_path, download_status, is_nutrition_table, ocr_confidence
       FROM product_images WHERE product_id = $1 ORDER BY position ASC`,
      [id]
    ),
    pool.query(
      `SELECT id, price_current, price_normal, in_stock, recorded_at
       FROM price_history WHERE product_id = $1 AND recorded_at >= NOW() - INTERVAL '90 days' ORDER BY recorded_at DESC LIMIT 120`,
      [id]
    ),
    pool.query(`SELECT * FROM product_price_stats WHERE product_id = $1`, [id]),
    pool.query(
      `SELECT * FROM product_spec_history WHERE product_id = $1 ORDER BY recorded_at DESC LIMIT 20`,
      [id]
    ),
    pool.query(
      `SELECT * FROM product_alerts WHERE product_id = $1 ORDER BY created_at DESC LIMIT 15`,
      [id]
    ),
    getProteinBenchmarks(),
    product.ean
      ? pool.query(
          `
          WITH comp_base AS (
            SELECT
              p.*, s.slug AS supermarket_slug, s.name AS supermarket_name,
              nf.source AS nutrition_source,
              nf.serving_size_text, nf.serving_size_value, nf.serving_size_unit, nf.base_unit AS nf_base_unit, nf.servings_per_container,
              nf.edible_net_content_value, nf.edible_net_content_unit,
              nf.edible_content_source, nf.edible_content_status,
              nf.edible_yield_ratio, nf.edible_yield_reason,
              CASE
                WHEN nf.edible_content_status = 'doubtful' THEN NULL
                WHEN nf.edible_net_content_value > 0 AND nf.edible_net_content_unit IN ('g', 'ml')
                  THEN nf.edible_net_content_value
                WHEN nf.serving_size_value > 0 AND nf.servings_per_container > 0 AND nf.serving_size_unit IN ('g', 'ml')
                  THEN ROUND(nf.serving_size_value * nf.servings_per_container, 2)
                WHEN p.net_content_value > 0 AND p.net_content_unit IN ('g', 'ml') THEN p.net_content_value
                ELSE NULL
              END AS effective_net_content,
              CASE
                WHEN nf.edible_content_status = 'doubtful' THEN NULL
                WHEN nf.edible_net_content_value > 0 AND nf.edible_net_content_unit IN ('g', 'ml')
                  THEN nf.edible_net_content_unit
                WHEN nf.serving_size_value > 0 AND nf.servings_per_container > 0 AND nf.serving_size_unit IN ('g', 'ml')
                  THEN nf.serving_size_unit
                WHEN p.net_content_value > 0 AND p.net_content_unit IN ('g', 'ml') THEN p.net_content_unit
                ELSE NULL
              END AS base_unit,
              CASE
                WHEN nf.edible_content_status = 'doubtful' THEN NULL
                WHEN nf.edible_content_source = 'nutrition_table' AND nf.servings_per_container > 0
                  THEN nf.servings_per_container
                WHEN COALESCE(NULLIF(nf.edible_net_content_value, 0), NULLIF(p.net_content_value, 0)) > 0
                 AND nf.serving_size_value > 0
                 AND nf.serving_size_unit = COALESCE(nf.edible_net_content_unit, p.net_content_unit)
                  THEN ROUND(COALESCE(NULLIF(nf.edible_net_content_value, 0), p.net_content_value) / nf.serving_size_value, 1)
                WHEN nf.servings_per_container > 0 THEN nf.servings_per_container
                ELSE NULL
              END AS effective_servings,
              nf.energy_kcal_per_100, nf.protein_g_per_100, nf.total_fat_g_per_100,
              nf.saturated_fat_g_per_100, nf.carbs_g_per_100, nf.sugars_g_per_100, nf.sodium_mg_per_100,
              nf.energy_kcal_per_serving, nf.protein_g_per_serving, nf.total_fat_g_per_serving,
              nf.saturated_fat_g_per_serving, nf.carbs_g_per_serving, nf.sugars_g_per_serving, nf.sodium_mg_per_serving,
              nf.total_protein_g_package, nf.clp_per_gram_protein,
              nf.protein_g_per_100 AS comp_protein_g_per_100,
              nf.energy_kcal_per_100 AS comp_energy_kcal_per_100,
              nf.base_unit AS comp_base_unit,
              (
                p.in_stock IS TRUE
                AND p.price_current > 0
                AND p.price_updated_at >= NOW() - make_interval(hours => $3)
                AND p.stock_checked_at >= NOW() - make_interval(hours => $3)
              ) AS is_eligible_offer
            FROM products p
            JOIN supermarkets s ON s.id = p.supermarket_id
            LEFT JOIN nutrition_facts nf ON nf.product_id = p.id
            WHERE p.ean = $1 AND p.supermarket_id <> $2
          )
          SELECT
            *,
            CASE
              WHEN price_current > 0 AND effective_net_content > 0
              THEN ROUND((price_current * 100.0) / effective_net_content, 0)
              ELSE NULL
            END AS price_per_100,
            CASE
              WHEN price_current > 0 AND effective_servings > 0
              THEN ROUND(price_current / effective_servings, 0)
              ELSE NULL
            END AS price_per_serving,
            CASE
              WHEN clp_per_gram_protein > 0
              THEN ROUND(clp_per_gram_protein * 20.0, 0)
              ELSE NULL
            END AS cost_per_20g_protein,
            CASE
              WHEN protein_g_per_serving > 0
              THEN ROUND(20.0 / protein_g_per_serving, 1)
              ELSE NULL
            END AS servings_for_20g_protein
          FROM comp_base
          ORDER BY is_eligible_offer DESC, price_current ASC NULLS LAST, price_updated_at DESC NULLS LAST, id ASC
          `,
          [product.ean, product.supermarket_id, PRICE_FRESHNESS_HOURS]
        )
      : Promise.resolve({ rows: [] }),
    product.canonical_key
      ? pool.query(
          `
          SELECT
            p.id, p.name, p.url, p.price_current, p.in_stock, s.name AS supermarket_name,
            nf.clp_per_gram_protein
          FROM products p
          JOIN supermarkets s ON s.id = p.supermarket_id
          LEFT JOIN nutrition_facts nf ON nf.product_id = p.id
          WHERE p.canonical_key = $1
            AND p.supermarket_id <> $2
            AND (p.ean IS NULL OR $3::text IS NULL)
          ORDER BY p.price_current ASC NULLS LAST, p.id ASC
          `,
          [product.canonical_key, product.supermarket_id, product.ean]
        )
      : Promise.resolve({ rows: [] }),
  ]);

  return {
    product,
    images: imagesRes.rows,
    priceHistory: historyRes.rows,
    priceStats60d: statsRes.rows[0] ?? null,
    specHistory: specRes.rows,
    productAlerts: alertsRes.rows,
    benchmarks,
    exactComparisons: exactRes.rows,
    candidateComparisons: candidateRes.rows,
    comparisons: exactRes.rows,
  };
});

export async function getProductDetail(id: number) {
  return getProductDetailCached(id);
}

export async function addCategoryJob(formData: FormData) {
  const supermarketSlug = String(formData.get("supermarket") || "lider").trim();
  const query = String(formData.get("query") || "").trim();
  const name = String(formData.get("name") || query).trim();
  if (!query) return;

  const slug = query.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  const targets = supermarketSlug === "all" ? ["lider", "jumbo"] : [supermarketSlug];

  for (const targetSlug of targets) {
    const supRes = await pool.query(`SELECT id, base_url FROM supermarkets WHERE slug = $1`, [targetSlug]);
    const sup = supRes.rows[0];
    if (!sup) continue;

    const startUrl =
      targetSlug === "jumbo"
        ? `${sup.base_url}/busqueda?ft=${encodeURIComponent(query)}`
        : `${sup.base_url}/search?q=${encodeURIComponent(query)}`;

    await pool.query(
      `
      INSERT INTO categories (supermarket_id, slug, name, search_query, start_url, is_active)
      VALUES ($1, $2, $3, $4, $5, TRUE)
      ON CONFLICT (supermarket_id, slug) DO UPDATE SET
        is_active = TRUE,
        last_discovered_at = NULL
      `,
      [sup.id, slug, name, query, startUrl]
    );
  }
  invalidateTag("ranking");
  revalidatePath("/");
}

export async function requeueProductDetail(productId: number) {
  await pool.query(
    `
    UPDATE products
    SET scrape_status = 'pending_details',
        detail_attempts = 0,
        detail_retry_at = NULL,
        last_error = NULL,
        updated_at = NOW()
    WHERE id = $1 AND url IS NOT NULL
    `,
    [productId]
  );
  invalidateTag("ranking");
  invalidateTag("audit");
  revalidatePath(`/products/${productId}`);
  revalidatePath("/products/[id]", "page");
  revalidatePath("/");
  revalidatePath("/proceso");
  revalidatePath("/auditoria");
}

export async function retryProductImages(productId: number) {
  const client = await pool.connect();
  try {
    await client.query("BEGIN");
    const res = await client.query(
      `SELECT ocr_status FROM products WHERE id = $1 FOR UPDATE`,
      [productId]
    );
    if (res.rows[0]?.ocr_status === "images_unavailable") {
      await client.query(
        `UPDATE product_images SET download_status = 'pending' WHERE product_id = $1 AND download_status = 'failed'`,
        [productId]
      );
      await client.query(
        `UPDATE products SET ocr_status = 'pending', updated_at = NOW() WHERE id = $1`,
        [productId]
      );
    }
    await client.query("COMMIT");
  } catch (err) {
    await client.query("ROLLBACK");
    throw err;
  } finally {
    client.release();
  }
  invalidateTag("audit");
  revalidatePath(`/products/${productId}`);
  revalidatePath("/products/[id]", "page");
  revalidatePath("/");
  revalidatePath("/proceso");
  revalidatePath("/auditoria");
}

export async function requeueOcr(productId: number) {
  await pool.query(
    `UPDATE products SET ocr_status = 'pending', updated_at = NOW() WHERE id = $1`,
    [productId]
  );
  invalidateTag("ranking");
  invalidateTag("audit");
  revalidatePath(`/products/${productId}`);
  revalidatePath("/products/[id]", "page");
  revalidatePath("/");
  revalidatePath("/proceso");
  revalidatePath("/auditoria");
}

type PipelineSnapshotCacheEntry = {
  expiresAt: number;
  promise: Promise<any>;
};

const pipelineSnapshotCache = new Map<number, PipelineSnapshotCacheEntry>();
const PIPELINE_CACHE_TTL_MS = 2000;

async function fetchLivePipelineSnapshot(limit: number) {
  const [
    workersRes,
    funnelRes,
    imgStatsRes,
    activeProductsRes,
    downloadingNowRes,
    pendingDetailsRes,
    pendingImagesRes,
    pendingOcrRes,
    recentCompletedRes,
    eventsRes,
  ] = await Promise.all([
    pool.query(`
      SELECT ws.*, p.name AS current_product_name, p.sku AS current_product_sku
      FROM worker_status ws
      LEFT JOIN products p ON p.id = ws.current_product_id
      ORDER BY ws.worker_name ASC
    `),
    pool.query(`
      SELECT
        COUNT(*)::int AS total_products,
        COUNT(*) FILTER (WHERE scrape_status = 'pending_details')::int AS pending_details,
        COUNT(*) FILTER (WHERE scrape_status = 'fetching_details')::int AS fetching_details,
        COUNT(*) FILTER (WHERE scrape_status = 'details_ok')::int AS details_ok,
        COUNT(*) FILTER (WHERE scrape_status NOT IN ('pending_details', 'fetching_details', 'details_ok'))::int AS scrape_errors,
        COUNT(*) FILTER (WHERE scrape_status = 'details_ok' AND ocr_status = 'pending')::int AS pending_ocr,
        COUNT(*) FILTER (WHERE ocr_status = 'processing')::int AS processing_ocr,
        COUNT(*) FILTER (WHERE ocr_status = 'done')::int AS ocr_done,
        COUNT(*) FILTER (WHERE ocr_status = 'no_table_found')::int AS no_table_found
      FROM products
    `),
    pool.query(`
      SELECT
        COUNT(*)::int AS total_images,
        COUNT(*) FILTER (WHERE download_status = 'pending')::int AS pending_images,
        COUNT(*) FILTER (WHERE download_status = 'downloading')::int AS downloading_images,
        COUNT(*) FILTER (WHERE download_status = 'downloaded')::int AS downloaded_images,
        COUNT(*) FILTER (WHERE download_status = 'failed')::int AS failed_images
      FROM product_images
    `),
    pool.query(`
      SELECT id, sku, name, brand, category_slug, image_url, scrape_status, ocr_status, updated_at
      FROM products
      WHERE scrape_status = 'fetching_details' OR ocr_status = 'processing'
      ORDER BY updated_at DESC
      LIMIT 20
    `),
    pool.query(`
      SELECT
        p.id, p.sku, p.name, p.brand, p.image_url,
        COUNT(*) FILTER (WHERE pi.download_status = 'downloading')::int AS downloading_count,
        COUNT(*) FILTER (WHERE pi.download_status = 'downloaded')::int AS downloaded_count,
        COUNT(*)::int AS total_images,
        MIN(pi.position) FILTER (WHERE pi.download_status = 'downloading')::int AS active_position
      FROM (
        SELECT DISTINCT product_id
        FROM product_images
        WHERE download_status = 'downloading'
        LIMIT 12
      ) act
      JOIN products p ON p.id = act.product_id
      JOIN product_images pi ON pi.product_id = p.id
      GROUP BY p.id
      ORDER BY p.id ASC
    `),
    pool.query(
      `
      SELECT id, sku, name, brand, category_slug, image_url, price_current, created_at
      FROM products
      WHERE scrape_status = 'pending_details'
      ORDER BY id ASC
      LIMIT $1
      `,
      [limit]
    ),
    pool.query(
      `
      SELECT
        p.id, p.sku, p.name, p.brand, p.category_slug, p.image_url,
        COUNT(*) FILTER (WHERE pi.download_status = 'pending')::int AS pending_count,
        COUNT(*) FILTER (WHERE pi.download_status = 'downloading')::int AS downloading_count,
        COUNT(*) FILTER (WHERE pi.download_status = 'downloaded')::int AS downloaded_count,
        COUNT(*) FILTER (WHERE pi.download_status = 'failed')::int AS failed_count,
        COUNT(*)::int AS total_images
      FROM (
        SELECT DISTINCT product_id
        FROM product_images
        WHERE download_status IN ('pending', 'downloading')
        LIMIT $1
      ) act
      JOIN products p ON p.id = act.product_id
      JOIN product_images pi ON pi.product_id = p.id
      GROUP BY p.id
      ORDER BY p.id ASC
      `,
      [limit]
    ),
    pool.query(
      `
      SELECT
        p.id, p.sku, p.name, p.brand, p.category_slug, p.image_url, p.updated_at,
        COUNT(pi.id) FILTER (WHERE pi.download_status = 'downloaded')::int AS downloaded_images,
        COUNT(pi.id)::int AS total_images
      FROM (
        SELECT id, sku, name, brand, category_slug, image_url, updated_at
        FROM products
        WHERE scrape_status = 'details_ok' AND ocr_status = 'pending'
        ORDER BY id ASC
        LIMIT $1
      ) p
      LEFT JOIN product_images pi ON pi.product_id = p.id
      GROUP BY p.id, p.sku, p.name, p.brand, p.category_slug, p.image_url, p.updated_at
      ORDER BY p.id ASC
      `,
      [limit]
    ),
    pool.query(
      `
      SELECT
        p.id, p.sku, p.name, p.brand, p.ocr_status, p.updated_at,
        nf.protein_g_per_100, nf.clp_per_gram_protein
      FROM products p
      LEFT JOIN nutrition_facts nf ON nf.product_id = p.id
      WHERE p.ocr_status IN ('done', 'no_table_found', 'no_protein_found', 'images_unavailable')
      ORDER BY p.updated_at DESC
      LIMIT 15
      `
    ),
    pool.query(`
      SELECT id, lane, event_type, product_id, sku, product_name, message, created_at
      FROM pipeline_events
      ORDER BY id DESC
      LIMIT 40
    `),
  ]);

  const scrapingNow = activeProductsRes.rows.filter((r: any) => r.scrape_status === "fetching_details").slice(0, 10);
  const ocrNow = activeProductsRes.rows.filter((r: any) => r.ocr_status === "processing").slice(0, 10);

  return {
    serverTime: new Date().toISOString(),
    timezone: "America/Santiago",
    workers: workersRes.rows,
    funnel: {
      ...(funnelRes.rows[0] ?? {}),
      ...(imgStatsRes.rows[0] ?? {}),
    },
    activeItems: {
      scrapingNow,
      downloadingNow: downloadingNowRes.rows,
      ocrNow,
    },
    queues: {
      pendingDetails: pendingDetailsRes.rows,
      pendingImages: pendingImagesRes.rows,
      pendingOcr: pendingOcrRes.rows,
      recentCompleted: recentCompletedRes.rows,
    },
    recentEvents: eventsRes.rows,
  };
}

export async function getLivePipelineSnapshot(limitPerQueue = 25) {
  const limit = Math.min(Math.max(limitPerQueue, 5), 100);
  const now = Date.now();
  const cached = pipelineSnapshotCache.get(limit);
  if (cached && cached.expiresAt > now) {
    return cached.promise;
  }
  const promise = fetchLivePipelineSnapshot(limit).catch((err) => {
    pipelineSnapshotCache.delete(limit);
    throw err;
  });
  pipelineSnapshotCache.set(limit, { expiresAt: now + PIPELINE_CACHE_TTL_MS, promise });
  return promise;
}

export interface AuditCategoryCounts {
  total: number;
  lider: number;
  jumbo: number;
}

export interface QualityAuditSummary {
  totalDetailsOk: number;
  totalDetailInvalid: number;
  totalEanPairs: number;
  totalResolved: number;
  counts: Record<AuditIssueCategory, AuditCategoryCounts>;
}

const PAIR_AUDIT_CONDITIONS: Record<
  "net_content_diff" | "nutrition_diff" | "one_sided_nutrition" | "extreme_price_ratio",
  string
> = {
  net_content_diff: `p1.net_content_value IS NOT NULL AND p2.net_content_value IS NOT NULL AND ABS(p1.net_content_value - p2.net_content_value) > GREATEST(5, LEAST(p1.net_content_value, p2.net_content_value) * 0.10)`,
  nutrition_diff: `nf1.product_id IS NOT NULL AND nf2.product_id IS NOT NULL AND (ABS(COALESCE(nf1.protein_g_per_100,0) - COALESCE(nf2.protein_g_per_100,0)) > 0.5 OR ABS(COALESCE(nf1.energy_kcal_per_100,0) - COALESCE(nf2.energy_kcal_per_100,0)) > 5)`,
  one_sided_nutrition: `(nf1.product_id IS NULL) <> (nf2.product_id IS NULL)`,
  extreme_price_ratio: `p1.price_current > 0 AND p2.price_current > 0 AND GREATEST(p1.price_current, p2.price_current)::numeric / LEAST(p1.price_current, p2.price_current)::numeric >= 2.2`,
};

function triageClauseFromArray(triage: AuditTriageFilter, keysExpr: string, issueKey: string): string {
  if (triage === "all") return "TRUE";
  const hasKey = `'${issueKey}' = ANY(COALESCE(${keysExpr}, ARRAY[]::text[]))`;
  return triage === "resolved" ? hasKey : `NOT (${hasKey})`;
}

export async function resolveAuditItem(
  productId: number,
  issueKey: AuditIssueCategory,
  resolution: AuditResolutionType,
  note?: string
) {
  await pool.query(
    `
    INSERT INTO audit_resolutions (product_id, issue_key, resolution, note, resolved_at)
    VALUES ($1, $2, $3, $4, NOW())
    ON CONFLICT (product_id, issue_key)
    DO UPDATE SET resolution = EXCLUDED.resolution, note = EXCLUDED.note, resolved_at = NOW()
    `,
    [productId, issueKey, resolution, note ?? null]
  );
  invalidateTag("audit");
  invalidateTag("ranking");
  revalidatePath("/auditoria");
  revalidatePath("/");
  revalidatePath(`/products/${productId}`);
}

export async function reopenAuditItem(productId: number, issueKey: AuditIssueCategory) {
  await pool.query(
    `DELETE FROM audit_resolutions WHERE product_id = $1 AND issue_key = $2`,
    [productId, issueKey]
  );
  invalidateTag("audit");
  invalidateTag("ranking");
  revalidatePath("/auditoria");
  revalidatePath("/");
  revalidatePath(`/products/${productId}`);
}

export async function bulkRequeueAuditCategory(
  issueKey: "detail_invalid" | "images_unavailable" | "atwater_mismatch" | "missing_nutrition_reocr",
  supermarket: "all" | "lider" | "jumbo" = "all",
  batchLimit = 50
) {
  const safeBatch = Math.min(Math.max(batchLimit, 1), 200);
  const params: unknown[] = [];
  let superFilter = "";
  if (supermarket === "lider" || supermarket === "jumbo") {
    params.push(supermarket);
    superFilter = `AND s.slug = $${params.length}`;
  }

  if (issueKey === "detail_invalid") {
    params.push(safeBatch);
    await pool.query(
      `
      WITH target AS (
        SELECT p.id
        FROM products p
        JOIN supermarkets s ON s.id = p.supermarket_id
        WHERE p.scrape_status = 'detail_invalid'
          AND p.url IS NOT NULL
          ${superFilter}
          AND NOT EXISTS (SELECT 1 FROM audit_resolutions ar WHERE ar.product_id = p.id AND ar.issue_key = 'detail_invalid')
        ORDER BY p.id ASC
        LIMIT $${params.length}
      )
      UPDATE products p
      SET scrape_status = 'pending_details',
          detail_attempts = 0,
          detail_retry_at = NULL,
          last_error = NULL,
          updated_at = NOW()
      FROM target t
      WHERE p.id = t.id
      `,
      params
    );
  } else if (issueKey === "images_unavailable") {
    const client = await pool.connect();
    try {
      await client.query("BEGIN");
      const targetRes = await client.query(
        `
        SELECT p.id
        FROM products p
        JOIN supermarkets s ON s.id = p.supermarket_id
        WHERE p.scrape_status = 'details_ok'
          AND p.ocr_status = 'images_unavailable'
          ${superFilter}
          AND NOT EXISTS (SELECT 1 FROM audit_resolutions ar WHERE ar.product_id = p.id AND ar.issue_key = 'images_unavailable')
        LIMIT ${safeBatch}
        `,
        params
      );
      const ids = targetRes.rows.map((r: any) => Number(r.id));
      if (ids.length > 0) {
        await client.query(
          `UPDATE product_images SET download_status = 'pending' WHERE product_id = ANY($1::bigint[]) AND download_status = 'failed'`,
          [ids]
        );
        await client.query(
          `UPDATE products SET ocr_status = 'pending', updated_at = NOW() WHERE id = ANY($1::bigint[])`,
          [ids]
        );
      }
      await client.query("COMMIT");
    } catch (err) {
      await client.query("ROLLBACK");
      throw err;
    } finally {
      client.release();
    }
  } else if (issueKey === "atwater_mismatch" || issueKey === "missing_nutrition_reocr") {
    const cond = SINGLE_AUDIT_CONDITIONS[issueKey];
    params.push(safeBatch);
    await pool.query(
      `
      WITH img_counts AS (
        SELECT product_id, COUNT(*) FILTER (WHERE download_status = 'downloaded')::int AS dl_imgs
        FROM product_images
        GROUP BY product_id
      ),
      target AS (
        SELECT p.id
        FROM products p
        JOIN supermarkets s ON s.id = p.supermarket_id
        LEFT JOIN nutrition_facts nf ON nf.product_id = p.id
        LEFT JOIN img_counts ic ON ic.product_id = p.id
        WHERE (${cond})
          ${superFilter}
          AND NOT EXISTS (SELECT 1 FROM audit_resolutions ar WHERE ar.product_id = p.id AND ar.issue_key = '${issueKey}')
        ORDER BY p.id ASC
        LIMIT $${params.length}
      )
      UPDATE products p
      SET ocr_status = 'pending', updated_at = NOW()
      FROM target t
      WHERE p.id = t.id
      `,
      params
    );
  }

  invalidateTag("audit");
  invalidateTag("ranking");
  revalidatePath("/auditoria");
  revalidatePath("/proceso");
  revalidatePath("/");
}

const getCachedQualityAuditSummary = unstable_cache(
  async (triage: AuditTriageFilter): Promise<QualityAuditSummary> => {
    const singleKeys = Object.keys(SINGLE_AUDIT_CONDITIONS) as Array<keyof typeof SINGLE_AUDIT_CONDITIONS>;
    const singleSelectCols = singleKeys
      .map(
        (k) =>
          `COUNT(*) FILTER (WHERE (${SINGLE_AUDIT_CONDITIONS[k]}) AND (${triageClauseFromArray(triage, "ar.keys", k)}))::int AS ${k}`
      )
      .join(",\n        ");

    const pairKeys = Object.keys(PAIR_AUDIT_CONDITIONS) as Array<keyof typeof PAIR_AUDIT_CONDITIONS>;
    const pairSelectCols = pairKeys
      .map(
        (k) =>
          `COUNT(*) FILTER (WHERE (${PAIR_AUDIT_CONDITIONS[k]}) AND (${triageClauseFromArray(triage, "ar.keys", k)}))::int AS ${k}`
      )
      .join(",\n        ");

    const [singleRes, pairRes, resolvedRes] = await Promise.all([
      pool.query(`
        WITH img_counts AS (
          SELECT product_id, COUNT(*)::int AS dl_imgs
          FROM product_images
          WHERE download_status = 'downloaded'
          GROUP BY product_id
        ),
        resolutions AS (
          SELECT product_id, ARRAY_AGG(issue_key) AS keys
          FROM audit_resolutions
          GROUP BY product_id
        )
        SELECT
          s.slug,
          COUNT(*) FILTER (WHERE p.scrape_status = 'details_ok')::int AS total_details_ok,
          COUNT(*) FILTER (WHERE p.scrape_status = 'detail_invalid')::int AS total_detail_invalid,
          ${singleSelectCols}
        FROM products p
        JOIN supermarkets s ON s.id = p.supermarket_id
        LEFT JOIN nutrition_facts nf ON nf.product_id = p.id
        LEFT JOIN img_counts ic ON ic.product_id = p.id
        LEFT JOIN resolutions ar ON ar.product_id = p.id
        WHERE p.scrape_status IN ('details_ok', 'detail_invalid')
        GROUP BY s.slug
      `),
      pool.query(`
        WITH resolutions AS (
          SELECT product_id, ARRAY_AGG(issue_key) AS keys
          FROM audit_resolutions
          GROUP BY product_id
        )
        SELECT
          COUNT(*)::int AS total_ean_pairs,
          ${pairSelectCols}
        FROM products p1
        JOIN supermarkets s1 ON s1.id = p1.supermarket_id AND s1.slug = 'lider'
        JOIN products p2 ON p2.ean = p1.ean AND p2.id <> p1.id
        JOIN supermarkets s2 ON s2.id = p2.supermarket_id AND s2.slug = 'jumbo'
        LEFT JOIN nutrition_facts nf1 ON nf1.product_id = p1.id
        LEFT JOIN nutrition_facts nf2 ON nf2.product_id = p2.id
        LEFT JOIN resolutions ar ON ar.product_id = p1.id
        WHERE p1.ean IS NOT NULL
      `),
      pool.query(`SELECT COUNT(*)::int AS cnt FROM audit_resolutions`),
    ]);

    const bySlug: Record<string, any> = {};
    let totalDetailsOk = 0;
    let totalDetailInvalid = 0;
    for (const row of singleRes.rows) {
      bySlug[row.slug] = row;
      totalDetailsOk += Number(row.total_details_ok || 0);
      totalDetailInvalid += Number(row.total_detail_invalid || 0);
    }
    const pairRow = pairRes.rows[0] || {};
    const singleCount = (col: string): AuditCategoryCounts => {
      const lider = Number(bySlug.lider?.[col] || 0);
      const jumbo = Number(bySlug.jumbo?.[col] || 0);
      return { total: lider + jumbo, lider, jumbo };
    };
    const pairCount = (col: string): AuditCategoryCounts => {
      const t = Number(pairRow[col] || 0);
      return { total: t, lider: t, jumbo: t };
    };

    return {
      totalDetailsOk,
      totalDetailInvalid,
      totalEanPairs: Number(pairRow.total_ean_pairs || 0),
      totalResolved: Number(resolvedRes.rows[0]?.cnt || 0),
      counts: {
        atwater_mismatch: singleCount("atwater_mismatch"),
        zero_prot_dairy: singleCount("zero_prot_dairy"),
        extreme_clp_per_g: singleCount("extreme_clp_per_g"),
        suspect_pack_net: singleCount("suspect_pack_net"),
        edible_doubtful: singleCount("edible_doubtful"),
        edible_adjusted: singleCount("edible_adjusted"),
        missing_base_unit: singleCount("missing_base_unit"),
        net_content_diff: pairCount("net_content_diff"),
        nutrition_diff: pairCount("nutrition_diff"),
        extreme_price_ratio: pairCount("extreme_price_ratio"),
        serving_gt_net: singleCount("serving_gt_net"),
        detail_invalid: singleCount("detail_invalid"),
        images_unavailable: singleCount("images_unavailable"),
        missing_nutrition_reocr: singleCount("missing_nutrition_reocr"),
        one_sided_nutrition: pairCount("one_sided_nutrition"),
        missing_price: singleCount("missing_price"),
        missing_nutrition_no_photo: singleCount("missing_nutrition_no_photo"),
        missing_net_content: singleCount("missing_net_content"),
        missing_ean: singleCount("missing_ean"),
        missing_serving_size: singleCount("missing_serving_size"),
      },
    };
  },
  ["quality-audit-summary-v2"],
  { revalidate: 60, tags: ["audit"] }
);

export async function getQualityAuditSummary(
  triage: AuditTriageFilter = "open"
): Promise<QualityAuditSummary> {
  return getCachedQualityAuditSummary(triage);
}

export async function getQualityAuditItems(
  issue: AuditIssueCategory,
  supermarket: "all" | "lider" | "jumbo" = "all",
  limit = 15,
  page = 1,
  triage: AuditTriageFilter = "open"
) {
  const safeLimit = Math.min(Math.max(limit, 1), 150);
  let safePage = Math.max(Math.floor(page), 1);

  // Pair-based categories
  if (
    issue === "net_content_diff" ||
    issue === "nutrition_diff" ||
    issue === "one_sided_nutrition" ||
    issue === "extreme_price_ratio"
  ) {
    const triageSql =
      triage === "open"
        ? "AND ar.product_id IS NULL"
        : triage === "resolved"
        ? "AND ar.product_id IS NOT NULL"
        : "";
    const pairFromWhere = `
      FROM products p1
      JOIN supermarkets s1 ON s1.id = p1.supermarket_id AND s1.slug = 'lider'
      JOIN products p2 ON p2.ean = p1.ean AND p2.id <> p1.id
      JOIN supermarkets s2 ON s2.id = p2.supermarket_id AND s2.slug = 'jumbo'
      LEFT JOIN nutrition_facts nf1 ON nf1.product_id = p1.id
      LEFT JOIN nutrition_facts nf2 ON nf2.product_id = p2.id
      LEFT JOIN audit_resolutions ar ON ar.product_id = p1.id AND ar.issue_key = '${issue}'
      WHERE p1.ean IS NOT NULL
        AND (${PAIR_AUDIT_CONDITIONS[issue]})
        ${triageSql}
    `;
    const pairSelectSql = `
      SELECT
        p1.id,
        p1.ean,
        p1.name,
        p1.url,
        'lider' AS supermarket_slug,
        'Líder vs Jumbo' AS supermarket_name,
        p1.scrape_status,
        p1.ocr_status,
        p1.price_current,
        p1.net_content_value,
        p1.net_content_unit,
        nf1.protein_g_per_100,
        nf1.energy_kcal_per_100,
        nf1.serving_size_value,
        nf1.clp_per_gram_protein,
        p2.id AS other_id,
        p2.name AS other_name,
        p2.url AS other_url,
        p2.scrape_status AS other_scrape_status,
        p2.ocr_status AS other_ocr_status,
        p2.price_current AS other_price,
        p2.net_content_value AS other_net_content_value,
        p2.net_content_unit AS other_net_content_unit,
        nf2.protein_g_per_100 AS other_protein_g_per_100,
        nf2.energy_kcal_per_100 AS other_energy_kcal_per_100,
        nf2.serving_size_value AS other_serving_size_value,
        nf2.clp_per_gram_protein AS other_clp_per_gram_protein,
        ar.resolution AS audit_resolution,
        ar.note AS audit_note,
        ar.resolved_at AS audit_resolved_at,
        COUNT(*) OVER()::int AS total_count
      ${pairFromWhere}
      ORDER BY p1.id ASC
      LIMIT $1 OFFSET $2
    `;

    let { rows } = await pool.query(pairSelectSql, [safeLimit, (safePage - 1) * safeLimit]);
    let total = rows.length > 0 ? Number(rows[0].total_count) : 0;

    if (rows.length === 0 && safePage > 1) {
      const countRes = await pool.query(`SELECT COUNT(*)::int AS total_count ${pairFromWhere}`);
      total = Number(countRes.rows[0]?.total_count || 0);
      if (total > 0) {
        safePage = Math.max(1, Math.ceil(total / safeLimit));
        const retryRes = await pool.query(pairSelectSql, [safeLimit, (safePage - 1) * safeLimit]);
        rows = retryRes.rows;
      } else {
        safePage = 1;
      }
    }

    return {
      isPair: true as const,
      rows,
      total,
      page: safePage,
      pageSize: safeLimit,
      totalPages: Math.max(1, Math.ceil(total / safeLimit)),
    };
  }

  const baseParams: unknown[] = [];
  let superFilter = "";
  if (supermarket === "lider" || supermarket === "jumbo") {
    baseParams.push(supermarket);
    superFilter = `AND s.slug = $${baseParams.length}`;
  }
  const triageSql =
    triage === "open"
      ? "AND ar.product_id IS NULL"
      : triage === "resolved"
      ? "AND ar.product_id IS NOT NULL"
      : "";

  const needsImageCountsForFilter =
    issue === "missing_nutrition_reocr" || issue === "missing_nutrition_no_photo";
  const imgCountsCte = needsImageCountsForFilter
    ? `
    WITH img_counts AS (
      SELECT product_id, COUNT(*)::int AS dl_imgs
      FROM product_images
      WHERE download_status = 'downloaded'
      GROUP BY product_id
    )
  `
    : "";
  const singleFromWhere = `
    FROM products p
    JOIN supermarkets s ON s.id = p.supermarket_id
    LEFT JOIN nutrition_facts nf ON nf.product_id = p.id
    ${needsImageCountsForFilter ? "LEFT JOIN img_counts ic ON ic.product_id = p.id" : ""}
    LEFT JOIN audit_resolutions ar ON ar.product_id = p.id AND ar.issue_key = '${issue}'
    WHERE (${SINGLE_AUDIT_CONDITIONS[issue]})
      ${superFilter}
      ${triageSql}
  `;
  const limitIdx = baseParams.length + 1;
  const offsetIdx = baseParams.length + 2;
  const singleSelectSql = needsImageCountsForFilter
    ? `
    ${imgCountsCte}
    SELECT
      p.id,
      p.ean,
      p.name,
      p.url,
      p.last_error,
      s.slug AS supermarket_slug,
      s.name AS supermarket_name,
      p.scrape_status,
      p.ocr_status,
      p.price_current,
      p.net_content_value,
      p.net_content_unit,
      COALESCE(ic.dl_imgs, 0)::int AS downloaded_images,
      nf.source AS nutrition_source,
      nf.protein_g_per_100,
      nf.carbs_g_per_100,
      nf.total_fat_g_per_100,
      nf.energy_kcal_per_100,
      nf.serving_size_value,
      nf.serving_size_unit,
      nf.servings_per_container,
      nf.base_unit,
      nf.clp_per_gram_protein,
      nf.edible_net_content_value,
      nf.edible_net_content_unit,
      nf.edible_content_source,
      nf.edible_content_status,
      nf.edible_yield_ratio,
      nf.edible_yield_reason,
      ROUND((4*COALESCE(nf.protein_g_per_100,0)+4*COALESCE(nf.carbs_g_per_100,0)+9*COALESCE(nf.total_fat_g_per_100,0))::numeric, 1) AS atwater_kcal,
      ar.resolution AS audit_resolution,
      ar.note AS audit_note,
      ar.resolved_at AS audit_resolved_at,
      COUNT(*) OVER()::int AS total_count
    ${singleFromWhere}
    ORDER BY p.id ASC
    LIMIT $${limitIdx} OFFSET $${offsetIdx}
  `
    : `
    WITH paged AS (
      SELECT
        p.id,
        p.ean,
        p.name,
        p.url,
        p.last_error,
        s.slug AS supermarket_slug,
        s.name AS supermarket_name,
        p.scrape_status,
        p.ocr_status,
        p.price_current,
        p.net_content_value,
        p.net_content_unit,
        nf.source AS nutrition_source,
        nf.protein_g_per_100,
        nf.carbs_g_per_100,
        nf.total_fat_g_per_100,
        nf.energy_kcal_per_100,
        nf.serving_size_value,
        nf.serving_size_unit,
        nf.servings_per_container,
        nf.base_unit,
        nf.clp_per_gram_protein,
        nf.edible_net_content_value,
        nf.edible_net_content_unit,
        nf.edible_content_source,
        nf.edible_content_status,
        nf.edible_yield_ratio,
        nf.edible_yield_reason,
        ROUND((4*COALESCE(nf.protein_g_per_100,0)+4*COALESCE(nf.carbs_g_per_100,0)+9*COALESCE(nf.total_fat_g_per_100,0))::numeric, 1) AS atwater_kcal,
        ar.resolution AS audit_resolution,
        ar.note AS audit_note,
        ar.resolved_at AS audit_resolved_at,
        COUNT(*) OVER()::int AS total_count
      ${singleFromWhere}
      ORDER BY p.id ASC
      LIMIT $${limitIdx} OFFSET $${offsetIdx}
    )
    SELECT
      paged.*,
      COALESCE(
        (SELECT COUNT(*)::int FROM product_images pi WHERE pi.product_id = paged.id AND pi.download_status = 'downloaded'),
        0
      )::int AS downloaded_images
    FROM paged
    ORDER BY paged.id ASC
  `;

  let { rows } = await pool.query(singleSelectSql, [...baseParams, safeLimit, (safePage - 1) * safeLimit]);
  let total = rows.length > 0 ? Number(rows[0].total_count) : 0;

  if (rows.length === 0 && safePage > 1) {
    const countRes = await pool.query(`${imgCountsCte} SELECT COUNT(*)::int AS total_count ${singleFromWhere}`, baseParams);
    total = Number(countRes.rows[0]?.total_count || 0);
    if (total > 0) {
      safePage = Math.max(1, Math.ceil(total / safeLimit));
      const retryRes = await pool.query(singleSelectSql, [...baseParams, safeLimit, (safePage - 1) * safeLimit]);
      rows = retryRes.rows;
    } else {
      safePage = 1;
    }
  }

  return {
    isPair: false as const,
    rows,
    total,
    page: safePage,
    pageSize: safeLimit,
    totalPages: Math.max(1, Math.ceil(total / safeLimit)),
  };
}

const getCachedProteinBenchmarks = unstable_cache(
  async () => {
    try {
      const res = await pool.query(`SELECT * FROM protein_benchmarks ORDER BY slug ASC`);
      return res.rows;
    } catch {
      return [
        {
          slug: "egg",
          label: "Huevos",
          unit_label: "huevo",
          protein_g_per_unit: 6,
          unit_price_clp: 240,
          clp_per_gram_protein: 40,
          source: "fallback",
        },
        {
          slug: "chicken_breast",
          label: "Pechuga de pollo",
          unit_label: "100 g de pechuga",
          protein_g_per_unit: 23,
          unit_price_clp: 650,
          clp_per_gram_protein: 28.26,
          source: "fallback",
        },
      ];
    }
  },
  ["protein-benchmarks-v1"],
  { revalidate: 300 }
);

export async function getProteinBenchmarks() {
  return getCachedProteinBenchmarks();
}

const getCachedHeroWinner = unstable_cache(
  async () => {
    const res = await pool.query(
      `
      WITH audit_verified AS (
        SELECT product_id, ARRAY_AGG(issue_key) AS keys
        FROM audit_resolutions
        WHERE resolution = 'verified_ok'
        GROUP BY product_id
      )
      SELECT
        p.id, p.name, p.brand, p.category_slug, p.image_url, p.price_current, p.net_content_value, p.net_content_unit,
        p.price_updated_at, p.last_seen_at,
        s.name AS supermarket_name, s.slug AS supermarket_slug,
        nf.clp_per_gram_protein, nf.total_protein_g_package, nf.protein_per_100_kcal, nf.base_unit,
        ps.discount_vs_median_pct, COALESCE(ps.is_real_deal, FALSE) AS is_real_deal
      FROM products p
      JOIN supermarkets s ON s.id = p.supermarket_id
      JOIN nutrition_facts nf ON nf.product_id = p.id
      LEFT JOIN product_price_stats ps ON ps.product_id = p.id
      LEFT JOIN audit_verified ar_ok ON ar_ok.product_id = p.id
      WHERE COALESCE(p.catalog_status, 'active') = 'active'
        AND p.in_stock IS TRUE
        AND COALESCE(p.is_fake_fit, FALSE) IS FALSE
        AND p.price_current > 0
        AND nf.clp_per_gram_protein IS NOT NULL
        AND nf.clp_per_gram_protein >= 15
        AND nf.total_protein_g_package > 0
        AND ${buildRankingAuditSafeWhere("ar_ok.keys")}
      ORDER BY nf.clp_per_gram_protein ASC, nf.protein_per_100_kcal DESC NULLS LAST
      LIMIT 1
      `
    );
    return res.rows[0] ?? null;
  },
  ["hero-winner-v2"],
  { revalidate: 60, tags: ["ranking"] }
);

export async function getHeroWinner() {
  return getCachedHeroWinner();
}

const getCachedUnreadAlertsCount = unstable_cache(
  async (): Promise<number> => {
    const res = await pool.query(`SELECT COUNT(*)::int AS cnt FROM product_alerts WHERE is_read IS FALSE`);
    return Number(res.rows[0]?.cnt || 0);
  },
  ["unread-alerts-count-v1"],
  { revalidate: 15 }
);

export async function getUnreadAlertsCount(): Promise<number> {
  return getCachedUnreadAlertsCount();
}

export type AlertFilterType = "all" | "deals" | "shrinkflation" | "catalog";

export async function getAlertsFeed(
  filterType: AlertFilterType = "all",
  onlyUnread = false,
  page = 1,
  limit = 25
) {
  const safeLimit = Math.min(Math.max(limit, 5), 100);
  const safePage = Math.max(Math.floor(page), 1);

  const conditions: string[] = [];
  if (filterType === "deals") {
    conditions.push(`a.alert_type IN ('real_deal', 'all_time_low_60d')`);
  } else if (filterType === "shrinkflation") {
    conditions.push(`a.alert_type IN ('shrinkflation_net', 'shrinkflation_protein')`);
  } else if (filterType === "catalog") {
    conditions.push(`a.alert_type IN ('delisted', 'resurrected')`);
  }
  if (onlyUnread) {
    conditions.push(`a.is_read IS FALSE`);
  }
  const whereSql = conditions.length > 0 ? `WHERE ${conditions.join(" AND ")}` : "";

  const res = await pool.query(
    `
    SELECT
      a.id, a.product_id, a.alert_type, a.severity, a.title, a.details, a.is_read, a.created_at,
      p.name AS product_name, p.brand, p.image_url, p.price_current, p.catalog_status,
      s.name AS supermarket_name,
      nf.clp_per_gram_protein,
      COUNT(*) OVER()::int AS total_count
    FROM product_alerts a
    JOIN products p ON p.id = a.product_id
    JOIN supermarkets s ON s.id = p.supermarket_id
    LEFT JOIN nutrition_facts nf ON nf.product_id = p.id
    ${whereSql}
    ORDER BY a.created_at DESC, a.id DESC
    LIMIT $1 OFFSET $2
    `,
    [safeLimit, (safePage - 1) * safeLimit]
  );

  const total = res.rows.length > 0 ? Number(res.rows[0].total_count) : 0;
  return {
    rows: res.rows,
    total,
    page: safePage,
    pageSize: safeLimit,
    totalPages: Math.max(1, Math.ceil(total / safeLimit)),
  };
}

export async function markAlertRead(alertId: number) {
  await pool.query(`UPDATE product_alerts SET is_read = TRUE WHERE id = $1`, [alertId]);
  revalidatePath("/alertas");
  revalidatePath("/");
}

export async function markAllAlertsRead() {
  await pool.query(`UPDATE product_alerts SET is_read = TRUE WHERE is_read IS FALSE`);
  revalidatePath("/alertas");
  revalidatePath("/");
}
