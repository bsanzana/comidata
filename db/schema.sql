CREATE TABLE IF NOT EXISTS supermarkets (
    id SERIAL PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    base_url TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS categories (
    id SERIAL PRIMARY KEY,
    supermarket_id INTEGER NOT NULL REFERENCES supermarkets(id) ON DELETE CASCADE,
    slug TEXT NOT NULL,
    name TEXT NOT NULL,
    search_query TEXT,
    start_url TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    last_discovered_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (supermarket_id, slug)
);

CREATE TABLE IF NOT EXISTS products (
    id BIGSERIAL PRIMARY KEY,
    supermarket_id INTEGER NOT NULL REFERENCES supermarkets(id) ON DELETE CASCADE,
    sku TEXT NOT NULL,
    ean TEXT,
    canonical_key TEXT,
    name TEXT NOT NULL,
    brand TEXT,
    category_slug TEXT,
    category_path JSONB NOT NULL DEFAULT '[]'::jsonb,
    department TEXT,
    url TEXT,
    image_url TEXT,
    images JSONB NOT NULL DEFAULT '[]'::jsonb,
    description TEXT,
    ingredients TEXT,
    specifications JSONB NOT NULL DEFAULT '{}'::jsonb,
    net_content_value NUMERIC(10, 2),
    net_content_unit TEXT,
    price_current INTEGER,
    price_normal INTEGER,
    unit_price TEXT,
    in_stock BOOLEAN,
    stock_checked_at TIMESTAMPTZ,
    scrape_status TEXT NOT NULL DEFAULT 'pending_details',
    ocr_status TEXT NOT NULL DEFAULT 'pending',
    last_error TEXT,
    detail_attempts INTEGER NOT NULL DEFAULT 0,
    detail_retry_at TIMESTAMPTZ,
    details_fetched_at TIMESTAMPTZ,
    price_updated_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (supermarket_id, sku)
);

CREATE INDEX IF NOT EXISTS idx_products_scrape_status ON products (supermarket_id, scrape_status);
CREATE INDEX IF NOT EXISTS idx_products_ocr_status ON products (ocr_status);
CREATE INDEX IF NOT EXISTS idx_products_category_slug ON products (category_slug);
CREATE INDEX IF NOT EXISTS idx_products_canonical_key ON products (canonical_key);

ALTER TABLE products ADD COLUMN IF NOT EXISTS ean TEXT;
ALTER TABLE products ADD COLUMN IF NOT EXISTS stock_checked_at TIMESTAMPTZ;
ALTER TABLE products ADD COLUMN IF NOT EXISTS detail_attempts INTEGER NOT NULL DEFAULT 0;
ALTER TABLE products ADD COLUMN IF NOT EXISTS detail_retry_at TIMESTAMPTZ;
ALTER TABLE products ADD COLUMN IF NOT EXISTS description TEXT;
ALTER TABLE products ADD COLUMN IF NOT EXISTS specifications JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE products ALTER COLUMN in_stock DROP DEFAULT;
ALTER TABLE products ALTER COLUMN in_stock DROP NOT NULL;

CREATE INDEX IF NOT EXISTS idx_products_ean ON products (ean);

CREATE TABLE IF NOT EXISTS price_history (
    id BIGSERIAL PRIMARY KEY,
    product_id BIGINT NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    price_current INTEGER NOT NULL,
    price_normal INTEGER,
    in_stock BOOLEAN,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_price_history_product_time ON price_history (product_id, recorded_at DESC);

CREATE TABLE IF NOT EXISTS product_images (
    id BIGSERIAL PRIMARY KEY,
    product_id BIGINT NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    position INTEGER NOT NULL DEFAULT 0,
    source_url TEXT NOT NULL,
    local_path TEXT,
    download_status TEXT NOT NULL DEFAULT 'pending',
    is_nutrition_table BOOLEAN NOT NULL DEFAULT FALSE,
    ocr_raw_text TEXT,
    ocr_confidence NUMERIC(4, 3),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (product_id, source_url)
);

CREATE INDEX IF NOT EXISTS idx_product_images_download_status ON product_images (download_status);

CREATE TABLE IF NOT EXISTS nutrition_facts (
    product_id BIGINT PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
    source TEXT NOT NULL,
    source_image_id BIGINT REFERENCES product_images(id) ON DELETE SET NULL,
    serving_size_text TEXT,
    serving_size_value NUMERIC(10, 2),
    serving_size_unit TEXT,
    servings_per_container NUMERIC(10, 2),
    energy_kcal_per_100 NUMERIC(10, 2),
    protein_g_per_100 NUMERIC(10, 2),
    total_fat_g_per_100 NUMERIC(10, 2),
    saturated_fat_g_per_100 NUMERIC(10, 2),
    carbs_g_per_100 NUMERIC(10, 2),
    sugars_g_per_100 NUMERIC(10, 2),
    sodium_mg_per_100 NUMERIC(10, 2),
    energy_kcal_per_serving NUMERIC(10, 2),
    protein_g_per_serving NUMERIC(10, 2),
    total_fat_g_per_serving NUMERIC(10, 2),
    saturated_fat_g_per_serving NUMERIC(10, 2),
    carbs_g_per_serving NUMERIC(10, 2),
    sugars_g_per_serving NUMERIC(10, 2),
    sodium_mg_per_serving NUMERIC(10, 2),
    total_protein_g_package NUMERIC(10, 2),
    clp_per_gram_protein NUMERIC(10, 2),
    raw_table JSONB NOT NULL DEFAULT '{}'::jsonb,
    extracted_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE nutrition_facts ADD COLUMN IF NOT EXISTS energy_kcal_per_serving NUMERIC(10, 2);
ALTER TABLE nutrition_facts ADD COLUMN IF NOT EXISTS protein_g_per_serving NUMERIC(10, 2);
ALTER TABLE nutrition_facts ADD COLUMN IF NOT EXISTS total_fat_g_per_serving NUMERIC(10, 2);
ALTER TABLE nutrition_facts ADD COLUMN IF NOT EXISTS saturated_fat_g_per_serving NUMERIC(10, 2);
ALTER TABLE nutrition_facts ADD COLUMN IF NOT EXISTS carbs_g_per_serving NUMERIC(10, 2);
ALTER TABLE nutrition_facts ADD COLUMN IF NOT EXISTS sugars_g_per_serving NUMERIC(10, 2);
ALTER TABLE nutrition_facts ADD COLUMN IF NOT EXISTS sodium_mg_per_serving NUMERIC(10, 2);
ALTER TABLE nutrition_facts ADD COLUMN IF NOT EXISTS base_unit TEXT;
ALTER TABLE nutrition_facts ADD COLUMN IF NOT EXISTS edible_net_content_value NUMERIC(10, 2);
ALTER TABLE nutrition_facts ADD COLUMN IF NOT EXISTS edible_net_content_unit TEXT;
ALTER TABLE nutrition_facts ADD COLUMN IF NOT EXISTS edible_content_source TEXT;
ALTER TABLE nutrition_facts ADD COLUMN IF NOT EXISTS edible_content_status TEXT;
ALTER TABLE nutrition_facts ADD COLUMN IF NOT EXISTS edible_yield_ratio NUMERIC(5, 3);
ALTER TABLE nutrition_facts ADD COLUMN IF NOT EXISTS edible_yield_reason TEXT;
CREATE INDEX IF NOT EXISTS idx_nutrition_edible_status ON nutrition_facts (edible_content_status)
    WHERE edible_content_status IN ('adjusted', 'doubtful');
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_nutrition_base_unit'
    ) THEN
        ALTER TABLE nutrition_facts
            ADD CONSTRAINT chk_nutrition_base_unit CHECK (base_unit IN ('g', 'ml'));
    END IF;
END $$;

UPDATE nutrition_facts
SET
    energy_kcal_per_serving = COALESCE(energy_kcal_per_serving, ROUND((energy_kcal_per_100 * serving_size_value) / 100.0, 2)),
    protein_g_per_serving = COALESCE(protein_g_per_serving, ROUND((protein_g_per_100 * serving_size_value) / 100.0, 2)),
    total_fat_g_per_serving = COALESCE(total_fat_g_per_serving, ROUND((total_fat_g_per_100 * serving_size_value) / 100.0, 2)),
    saturated_fat_g_per_serving = COALESCE(saturated_fat_g_per_serving, ROUND((saturated_fat_g_per_100 * serving_size_value) / 100.0, 2)),
    carbs_g_per_serving = COALESCE(carbs_g_per_serving, ROUND((carbs_g_per_100 * serving_size_value) / 100.0, 2)),
    sugars_g_per_serving = COALESCE(sugars_g_per_serving, ROUND((sugars_g_per_100 * serving_size_value) / 100.0, 2)),
    sodium_mg_per_serving = COALESCE(sodium_mg_per_serving, ROUND((sodium_mg_per_100 * serving_size_value) / 100.0, 2)),
    energy_kcal_per_100 = COALESCE(energy_kcal_per_100, ROUND((energy_kcal_per_serving * 100.0) / serving_size_value, 2)),
    protein_g_per_100 = COALESCE(protein_g_per_100, ROUND((protein_g_per_serving * 100.0) / serving_size_value, 2)),
    total_fat_g_per_100 = COALESCE(total_fat_g_per_100, ROUND((total_fat_g_per_serving * 100.0) / serving_size_value, 2)),
    saturated_fat_g_per_100 = COALESCE(saturated_fat_g_per_100, ROUND((saturated_fat_g_per_serving * 100.0) / serving_size_value, 2)),
    carbs_g_per_100 = COALESCE(carbs_g_per_100, ROUND((carbs_g_per_serving * 100.0) / serving_size_value, 2)),
    sugars_g_per_100 = COALESCE(sugars_g_per_100, ROUND((sugars_g_per_serving * 100.0) / serving_size_value, 2)),
    sodium_mg_per_100 = COALESCE(sodium_mg_per_100, ROUND((sodium_mg_per_serving * 100.0) / serving_size_value, 2))
WHERE base_unit IS NOT NULL
  AND serving_size_unit IS NOT NULL
  AND base_unit = serving_size_unit
  AND serving_size_value IS NOT NULL
  AND serving_size_value > 0;

WITH calc AS (
    SELECT
        nf.product_id,
        p.price_current,
        CASE
            WHEN nf.protein_g_per_100 > 0
             AND nf.base_unit IS NOT NULL
             AND p.net_content_value > 0
             AND p.net_content_unit = nf.base_unit
            THEN ROUND((nf.protein_g_per_100 * p.net_content_value) / 100.0, 2)
            WHEN nf.protein_g_per_100 > 0
             AND nf.base_unit IS NOT NULL
             AND (p.net_content_value IS NULL OR p.net_content_value <= 0)
             AND nf.serving_size_value > 0
             AND nf.servings_per_container > 0
             AND nf.serving_size_unit = nf.base_unit
            THEN ROUND((nf.protein_g_per_100 * nf.serving_size_value * nf.servings_per_container) / 100.0, 2)
            WHEN nf.protein_g_per_serving > 0
             AND nf.servings_per_container > 0
            THEN ROUND(nf.protein_g_per_serving * nf.servings_per_container, 2)
            ELSE NULL
        END AS total_prot
    FROM nutrition_facts nf
    JOIN products p ON p.id = nf.product_id
    WHERE nf.edible_content_status IS NULL
)
UPDATE nutrition_facts nf
SET
    total_protein_g_package = calc.total_prot,
    clp_per_gram_protein = CASE
        WHEN calc.total_prot IS NOT NULL AND calc.total_prot > 0 AND calc.price_current IS NOT NULL AND calc.price_current > 0
        THEN ROUND((calc.price_current::numeric / calc.total_prot), 2)
        ELSE NULL
    END
FROM calc
WHERE nf.product_id = calc.product_id;

CREATE INDEX IF NOT EXISTS idx_nutrition_clp_per_protein ON nutrition_facts (clp_per_gram_protein ASC NULLS LAST);

CREATE TABLE IF NOT EXISTS worker_status (
    worker_name TEXT PRIMARY KEY,
    state TEXT NOT NULL,
    current_task TEXT,
    last_error TEXT,
    items_processed INTEGER NOT NULL DEFAULT 0,
    cooldown_until TIMESTAMPTZ,
    current_product_id BIGINT REFERENCES products(id) ON DELETE SET NULL,
    heartbeat_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE worker_status ADD COLUMN IF NOT EXISTS cooldown_until TIMESTAMPTZ;
ALTER TABLE worker_status ADD COLUMN IF NOT EXISTS current_product_id BIGINT REFERENCES products(id) ON DELETE SET NULL;

CREATE TABLE IF NOT EXISTS pipeline_events (
    id BIGSERIAL PRIMARY KEY,
    lane TEXT NOT NULL,
    event_type TEXT NOT NULL,
    product_id BIGINT REFERENCES products(id) ON DELETE SET NULL,
    sku TEXT,
    product_name TEXT,
    message TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_pipeline_events_id_desc ON pipeline_events (id DESC);

CREATE TABLE IF NOT EXISTS audit_resolutions (
    product_id BIGINT NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    issue_key TEXT NOT NULL,
    resolution TEXT NOT NULL CHECK (resolution IN ('unfixable_source', 'verified_ok')),
    note TEXT,
    resolved_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (product_id, issue_key)
);

CREATE INDEX IF NOT EXISTS idx_audit_resolutions_issue ON audit_resolutions (issue_key, resolution);

-- ============================================================================
-- Comidata Intelligence & Catalog Lifecycle Extensions (Idempotent)
-- ============================================================================

-- 1. Catalog lifecycle, dual content hashing, and protein quality on products
ALTER TABLE products ADD COLUMN IF NOT EXISTS catalog_status TEXT NOT NULL DEFAULT 'active';
ALTER TABLE products ADD COLUMN IF NOT EXISTS last_seen_at TIMESTAMPTZ;
ALTER TABLE products ADD COLUMN IF NOT EXISTS missed_sweeps INTEGER NOT NULL DEFAULT 0;
ALTER TABLE products ADD COLUMN IF NOT EXISTS delisted_at TIMESTAMPTZ;
ALTER TABLE products ADD COLUMN IF NOT EXISTS price_hash TEXT;
ALTER TABLE products ADD COLUMN IF NOT EXISTS meta_hash TEXT;
ALTER TABLE products ADD COLUMN IF NOT EXISTS protein_quality_tier TEXT;
ALTER TABLE products ADD COLUMN IF NOT EXISTS is_fake_fit BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE products ADD COLUMN IF NOT EXISTS protein_quality_flags JSONB NOT NULL DEFAULT '[]'::jsonb;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_products_catalog_status'
    ) THEN
        ALTER TABLE products
            ADD CONSTRAINT chk_products_catalog_status
            CHECK (catalog_status IN ('active', 'missing_from_listing', 'delisted'));
    END IF;
END $$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_products_protein_quality_tier'
    ) THEN
        ALTER TABLE products
            ADD CONSTRAINT chk_products_protein_quality_tier
            CHECK (protein_quality_tier IS NULL OR protein_quality_tier IN ('high', 'medium', 'low', 'unknown'));
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_products_catalog_status
    ON products (supermarket_id, catalog_status);
CREATE INDEX IF NOT EXISTS idx_products_category_catalog
    ON products (supermarket_id, category_slug, catalog_status);
CREATE INDEX IF NOT EXISTS idx_products_fake_fit
    ON products (is_fake_fit);

-- 2. Caloric efficiency metrics on nutrition_facts
ALTER TABLE nutrition_facts ADD COLUMN IF NOT EXISTS protein_kcal_pct NUMERIC(6, 2);
ALTER TABLE nutrition_facts ADD COLUMN IF NOT EXISTS protein_per_100_kcal NUMERIC(6, 2);
ALTER TABLE nutrition_facts ADD COLUMN IF NOT EXISTS kcal_for_20g_protein NUMERIC(8, 1);

CREATE INDEX IF NOT EXISTS idx_nutrition_protein_per_100_kcal
    ON nutrition_facts (protein_per_100_kcal DESC NULLS LAST);

-- 3. Product specification / formula history (Shrinkflation / Skimpflation)
CREATE TABLE IF NOT EXISTS product_spec_history (
    id BIGSERIAL PRIMARY KEY,
    product_id BIGINT NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    net_content_value NUMERIC(10, 2),
    net_content_unit TEXT,
    protein_g_per_100 NUMERIC(10, 2),
    energy_kcal_per_100 NUMERIC(10, 2),
    price_current INTEGER,
    ingredients_hash TEXT,
    nutrition_source TEXT,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_spec_history_product_time
    ON product_spec_history (product_id, recorded_at DESC);

-- 4. Rolling 60-day price statistics (Real deals vs Inflated discounts)
CREATE TABLE IF NOT EXISTS product_price_stats (
    product_id BIGINT PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
    avg_price_60d NUMERIC(10, 2),
    median_price_60d NUMERIC(10, 2),
    time_weighted_avg_60d NUMERIC(10, 2),
    min_price_60d INTEGER,
    max_price_60d INTEGER,
    observations_60d INTEGER NOT NULL DEFAULT 0,
    days_observed_60d INTEGER NOT NULL DEFAULT 0,
    discount_vs_median_pct NUMERIC(6, 2),
    is_real_deal BOOLEAN NOT NULL DEFAULT FALSE,
    is_inflated_discount BOOLEAN NOT NULL DEFAULT FALSE,
    computed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_price_stats_real_deal
    ON product_price_stats (discount_vs_median_pct DESC NULLS LAST)
    WHERE is_real_deal IS TRUE;

-- 5. Deduplicated product alerts (real deals, shrinkflation, delisted/resurrected)
CREATE TABLE IF NOT EXISTS product_alerts (
    id BIGSERIAL PRIMARY KEY,
    product_id BIGINT NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    alert_type TEXT NOT NULL CHECK (
        alert_type IN (
            'real_deal',
            'all_time_low_60d',
            'shrinkflation_net',
            'shrinkflation_protein',
            'delisted',
            'resurrected'
        )
    ),
    severity TEXT NOT NULL DEFAULT 'info' CHECK (severity IN ('info', 'warning', 'high')),
    title TEXT NOT NULL,
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    dedup_key TEXT NOT NULL UNIQUE,
    is_read BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_product_alerts_type_time
    ON product_alerts (alert_type, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_product_alerts_unread
    ON product_alerts (is_read, created_at DESC)
    WHERE is_read IS FALSE;

-- 6. Real-food protein benchmarks (egg, chicken breast)
CREATE TABLE IF NOT EXISTS protein_benchmarks (
    slug TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    unit_label TEXT NOT NULL,
    protein_g_per_unit NUMERIC(6, 2) NOT NULL,
    unit_price_clp NUMERIC(10, 2) NOT NULL,
    clp_per_gram_protein NUMERIC(10, 2) NOT NULL,
    source TEXT NOT NULL DEFAULT 'fallback',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ============================================================================
-- Performance Indexes (Ranking, Hero, Search, Live Pipeline, Audit & Alerts)
-- ============================================================================
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE INDEX IF NOT EXISTS idx_products_catalog_price_ranking
    ON products (catalog_status, price_current, id)
    WHERE COALESCE(catalog_status, 'active') <> 'delisted';

CREATE INDEX IF NOT EXISTS idx_products_active_instock_nofake
    ON products (id)
    WHERE COALESCE(catalog_status, 'active') = 'active'
      AND in_stock IS TRUE
      AND COALESCE(is_fake_fit, FALSE) IS FALSE;

CREATE INDEX IF NOT EXISTS idx_nutrition_hero_lookup
    ON nutrition_facts (clp_per_gram_protein ASC, protein_per_100_kcal DESC NULLS LAST)
    WHERE clp_per_gram_protein >= 15 AND total_protein_g_package > 0;

CREATE INDEX IF NOT EXISTS idx_products_ean_supermarket
    ON products (ean, supermarket_id)
    WHERE ean IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_products_name_trgm
    ON products USING gin (name gin_trgm_ops);

CREATE INDEX IF NOT EXISTS idx_products_brand_trgm
    ON products USING gin (brand gin_trgm_ops);

CREATE INDEX IF NOT EXISTS idx_product_images_downloading
    ON product_images (product_id)
    WHERE download_status = 'downloading';

CREATE INDEX IF NOT EXISTS idx_product_images_pending_downloading
    ON product_images (product_id)
    WHERE download_status IN ('pending', 'downloading');

CREATE INDEX IF NOT EXISTS idx_product_images_downloaded_pid
    ON product_images (product_id)
    WHERE download_status = 'downloaded';

CREATE INDEX IF NOT EXISTS idx_product_alerts_product_time
    ON product_alerts (product_id, created_at DESC);

-- ============================================================================
-- Step 1: AI Nutrition Enrichment, LEGO Taxonomy & Meal Templates (Idempotent)
-- ============================================================================

-- 1. Extra micronutrients parsed from raw_table on nutrition_facts
ALTER TABLE nutrition_facts ADD COLUMN IF NOT EXISTS fiber_g_per_100 NUMERIC(10, 2);
ALTER TABLE nutrition_facts ADD COLUMN IF NOT EXISTS trans_fat_g_per_100 NUMERIC(10, 2);
ALTER TABLE nutrition_facts ADD COLUMN IF NOT EXISTS cholesterol_mg_per_100 NUMERIC(10, 2);

-- 2. Per-product culinary LEGO profile, clinical flags, allergens, and health score
CREATE TABLE IF NOT EXISTS product_culinary_profile (
    product_id BIGINT PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
    ingredient_key TEXT,
    flavor_profile TEXT CHECK (flavor_profile IS NULL OR flavor_profile IN ('salado', 'dulce', 'neutro')),
    meal_occasions TEXT[] NOT NULL DEFAULT '{}',
    culinary_roles TEXT[] NOT NULL DEFAULT '{}',
    allergens TEXT[] NOT NULL DEFAULT '{}',
    diet_flags JSONB NOT NULL DEFAULT '{}'::jsonb,
    health_score NUMERIC(5, 2),
    classification_source TEXT NOT NULL DEFAULT 'rules_v1',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_culinary_profile_ingredient_key
    ON product_culinary_profile (ingredient_key)
    WHERE ingredient_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_culinary_profile_health_score
    ON product_culinary_profile (health_score DESC NULLS LAST);
CREATE INDEX IF NOT EXISTS idx_culinary_profile_occasions
    ON product_culinary_profile USING gin (meal_occasions);
CREATE INDEX IF NOT EXISTS idx_culinary_profile_allergens
    ON product_culinary_profile USING gin (allergens);
CREATE INDEX IF NOT EXISTS idx_culinary_profile_hypertension_safe
    ON product_culinary_profile (ingredient_key, health_score DESC NULLS LAST)
    WHERE ingredient_key IS NOT NULL AND (diet_flags ->> 'hypertension_safe') = 'true';

-- 3. Culturally coherent Chilean meal templates with LEGO slots and compatibility rules
CREATE TABLE IF NOT EXISTS meal_templates (
    slug TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    occasion TEXT NOT NULL CHECK (occasion IN ('desayuno', 'colacion', 'almuerzo', 'once_cena')),
    base_type TEXT NOT NULL,
    culture_tag TEXT NOT NULL DEFAULT 'chile',
    prep_time_min INTEGER NOT NULL DEFAULT 15,
    tags TEXT[] NOT NULL DEFAULT '{}',
    slots JSONB NOT NULL,
    compatibility_rules JSONB NOT NULL DEFAULT '[]'::jsonb,
    sodium_cap_mg INTEGER NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_meal_templates_occasion_active
    ON meal_templates (occasion, is_active);
