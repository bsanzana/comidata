import { pool } from "./db";
import { inferPackageGrams } from "./basket-optimizer";
import {
  ALLERGEN_LABELS,
  type BasketOptionsResponse,
  type BasketRequest,
  INGREDIENT_LABELS,
  type MealTemplate,
  type ProductCandidate,
} from "./basket-types";

export async function fetchBasketOptions(): Promise<BasketOptionsResponse> {
  const [ingRes, tplRes] = await Promise.all([
    pool.query<{
      ingredient_key: string;
      count_all: string;
      count_ht: string;
    }>(`
      SELECT
        pcp.ingredient_key,
        COUNT(*)::text AS count_all,
        COUNT(*) FILTER (WHERE (pcp.diet_flags ->> 'hypertension_safe') = 'true')::text AS count_ht
      FROM product_culinary_profile pcp
      JOIN products p ON p.id = pcp.product_id
      JOIN nutrition_facts nf ON nf.product_id = p.id
      WHERE p.catalog_status = 'active'
        AND p.in_stock IS TRUE
        AND p.price_current > 0
        AND pcp.ingredient_key IS NOT NULL
        AND pcp.ingredient_key NOT IN ('fiambre_embutido', 'queso_maduro')
      GROUP BY pcp.ingredient_key
      HAVING COUNT(*) > 0
      ORDER BY COUNT(*) DESC
    `),
    pool.query<{ cnt: string }>(`SELECT COUNT(*)::text AS cnt FROM meal_templates WHERE is_active IS TRUE`),
  ]);

  return {
    ingredients: ingRes.rows.map((r) => ({
      key: r.ingredient_key,
      label: INGREDIENT_LABELS[r.ingredient_key] ?? r.ingredient_key,
      count_all: Number(r.count_all),
      count_hypertension: Number(r.count_ht),
    })),
    allergens: Object.entries(ALLERGEN_LABELS).map(([key, label]) => ({ key, label })),
    templates_count: Number(tplRes.rows[0]?.cnt ?? 0),
  };
}

export async function fetchCandidatesAndTemplates(
  request: BasketRequest,
): Promise<{ candidates: ProductCandidate[]; templates: MealTemplate[] }> {
  const isHypertension = request.conditions.includes("hypertension");
  const stores = request.supermarkets.length > 0 ? request.supermarkets : ["lider", "jumbo"];

  const params: unknown[] = [stores];
  const whereClauses: string[] = [
    `p.catalog_status = 'active'`,
    `p.in_stock IS TRUE`,
    `p.price_current > 0`,
    `COALESCE(p.is_fake_fit, FALSE) IS FALSE`,
    `pcp.ingredient_key IS NOT NULL`,
    `s.slug = ANY($1::text[])`,
    `nf.energy_kcal_per_100 IS NOT NULL`,
    `nf.sodium_mg_per_100 IS NOT NULL`,
  ];

  if (isHypertension) {
    whereClauses.push(`(pcp.diet_flags ->> 'hypertension_safe') = 'true'`);
  }
  if (request.exclude_allergens.length > 0) {
    params.push(request.exclude_allergens);
    whereClauses.push(`NOT (pcp.allergens && $${params.length}::text[])`);
  }
  if (request.exclude_ingredients.length > 0) {
    params.push(request.exclude_ingredients);
    whereClauses.push(`NOT (pcp.ingredient_key = ANY($${params.length}::text[]))`);
  }

  const [candRes, tplRes] = await Promise.all([
    pool.query(
      `
      SELECT
        p.id AS product_id,
        s.slug AS supermarket_slug,
        s.name AS supermarket_name,
        p.name,
        p.brand,
        p.category_slug,
        p.url,
        p.image_url,
        (
          SELECT pi.local_path
          FROM product_images pi
          WHERE pi.product_id = p.id AND pi.download_status = 'downloaded' AND pi.local_path IS NOT NULL
          ORDER BY pi.position ASC
          LIMIT 1
        ) AS local_image_path,
        p.price_current,
        p.net_content_value,
        nf.edible_net_content_value,
        nf.serving_size_value,
        nf.servings_per_container,
        pcp.ingredient_key,
        pcp.flavor_profile,
        pcp.allergens,
        COALESCE(pcp.health_score, 50) AS health_score,
        COALESCE((pcp.diet_flags ->> 'hypertension_safe')::boolean, FALSE) AS hypertension_safe,
        COALESCE(ps.is_real_deal, FALSE) AS is_real_deal,
        ps.discount_vs_median_pct,
        COALESCE(nf.energy_kcal_per_100, 0) AS energy_kcal_per_100,
        COALESCE(nf.protein_g_per_100, 0) AS protein_g_per_100,
        COALESCE(nf.carbs_g_per_100, 0) AS carbs_g_per_100,
        COALESCE(nf.total_fat_g_per_100, 0) AS total_fat_g_per_100,
        COALESCE(nf.saturated_fat_g_per_100, 0) AS saturated_fat_g_per_100,
        COALESCE(nf.sugars_g_per_100, 0) AS sugars_g_per_100,
        COALESCE(nf.fiber_g_per_100, 0) AS fiber_g_per_100,
        COALESCE(nf.sodium_mg_per_100, 0) AS sodium_mg_per_100
      FROM product_culinary_profile pcp
      JOIN products p ON p.id = pcp.product_id
      JOIN supermarkets s ON s.id = p.supermarket_id
      JOIN nutrition_facts nf ON nf.product_id = p.id
      LEFT JOIN product_price_stats ps ON ps.product_id = p.id
      WHERE ${whereClauses.join(" AND ")}
      ORDER BY pcp.health_score DESC NULLS LAST, p.price_current ASC
      `,
      params,
    ),
    pool.query(`
      SELECT slug, name, occasion, base_type, prep_time_min, tags, slots, compatibility_rules, sodium_cap_mg
      FROM meal_templates
      WHERE is_active IS TRUE
      ORDER BY occasion, slug
    `),
  ]);

  const candidates: ProductCandidate[] = candRes.rows.map((r) => ({
    product_id: Number(r.product_id),
    supermarket_slug: String(r.supermarket_slug),
    supermarket_name: String(r.supermarket_name),
    name: String(r.name),
    brand: r.brand ? String(r.brand) : null,
    category_slug: r.category_slug ? String(r.category_slug) : null,
    url: r.url ? String(r.url) : null,
    image_url: r.image_url ? String(r.image_url) : null,
    local_image_path: r.local_image_path ? String(r.local_image_path) : null,
    price_current: Number(r.price_current),
    package_grams: inferPackageGrams(
      String(r.name),
      String(r.ingredient_key),
      r.edible_net_content_value != null ? Number(r.edible_net_content_value) : null,
      r.net_content_value != null ? Number(r.net_content_value) : null,
      r.serving_size_value != null ? Number(r.serving_size_value) : null,
      r.servings_per_container != null ? Number(r.servings_per_container) : null,
    ),
    ingredient_key: String(r.ingredient_key),
    flavor_profile: r.flavor_profile ? String(r.flavor_profile) : null,
    allergens: Array.isArray(r.allergens) ? r.allergens.map(String) : [],
    health_score: Number(r.health_score),
    hypertension_safe: Boolean(r.hypertension_safe),
    is_real_deal: Boolean(r.is_real_deal),
    discount_vs_median_pct: r.discount_vs_median_pct != null ? Number(r.discount_vs_median_pct) : null,
    energy_kcal_per_100: Number(r.energy_kcal_per_100),
    protein_g_per_100: Number(r.protein_g_per_100),
    carbs_g_per_100: Number(r.carbs_g_per_100),
    total_fat_g_per_100: Number(r.total_fat_g_per_100),
    saturated_fat_g_per_100: Number(r.saturated_fat_g_per_100),
    sugars_g_per_100: Number(r.sugars_g_per_100),
    fiber_g_per_100: Number(r.fiber_g_per_100),
    sodium_mg_per_100: Number(r.sodium_mg_per_100),
  }));

  const templates: MealTemplate[] = tplRes.rows.map((r) => ({
    slug: String(r.slug),
    name: String(r.name),
    occasion: r.occasion,
    base_type: String(r.base_type),
    prep_time_min: Number(r.prep_time_min),
    tags: Array.isArray(r.tags) ? r.tags.map(String) : [],
    slots: Array.isArray(r.slots) ? r.slots : [],
    compatibility_rules: Array.isArray(r.compatibility_rules) ? r.compatibility_rules : [],
    sodium_cap_mg: Number(r.sodium_cap_mg),
  }));

  return { candidates, templates };
}
