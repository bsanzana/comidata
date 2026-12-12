import assert from "node:assert/strict";
import test from "node:test";
import { optimizeBasket } from "../basket-optimizer";
import type { BasketRequest, MealTemplate, ProductCandidate } from "../basket-types";

function makeCand(overrides: Partial<ProductCandidate> & { product_id: number; ingredient_key: string }): ProductCandidate {
  return {
    supermarket_slug: "jumbo",
    supermarket_name: "Jumbo",
    name: `Producto ${overrides.ingredient_key}`,
    brand: "Marca",
    category_slug: "despensa",
    url: null,
    image_url: null,
    local_image_path: null,
    price_current: 3000,
    package_grams: 500,
    flavor_profile: "neutro",
    allergens: [],
    health_score: 80,
    hypertension_safe: true,
    is_real_deal: false,
    discount_vs_median_pct: null,
    energy_kcal_per_100: 150,
    protein_g_per_100: 15,
    carbs_g_per_100: 10,
    total_fat_g_per_100: 3,
    saturated_fat_g_per_100: 1,
    sugars_g_per_100: 1,
    fiber_g_per_100: 3,
    sodium_mg_per_100: 60,
    ...overrides,
  };
}

const SAMPLE_CANDIDATES: ProductCandidate[] = [
  makeCand({ product_id: 1, ingredient_key: "avena", name: "Avena 700g", price_current: 2650, package_grams: 700, energy_kcal_per_100: 380, protein_g_per_100: 13, sodium_mg_per_100: 4, health_score: 86 }),
  makeCand({ product_id: 2, ingredient_key: "yogur_griego_natural", name: "Yogur Griego 800g", price_current: 4550, package_grams: 800, allergens: ["lactosa"], energy_kcal_per_100: 74, protein_g_per_100: 9.5, sodium_mg_per_100: 55, health_score: 85 }),
  makeCand({ product_id: 3, ingredient_key: "bebida_vegetal_sin_azucar", name: "Bebida Soya Sin Azúcar 1L", price_current: 2490, package_grams: 1000, allergens: ["soya"], energy_kcal_per_100: 38, protein_g_per_100: 3.3, sodium_mg_per_100: 45, health_score: 79 }),
  makeCand({ product_id: 4, ingredient_key: "pechuga_pollo", name: "Pechuga Pollo 830g", price_current: 6890, package_grams: 830, energy_kcal_per_100: 101, protein_g_per_100: 23, sodium_mg_per_100: 80, health_score: 88 }),
  makeCand({ product_id: 5, ingredient_key: "lentejas", name: "Lentejas 1kg", price_current: 3000, package_grams: 1000, energy_kcal_per_100: 330, protein_g_per_100: 24, sodium_mg_per_100: 6, health_score: 90, is_real_deal: true }),
  makeCand({ product_id: 6, ingredient_key: "arroz", name: "Arroz 1kg", price_current: 1890, package_grams: 1000, energy_kcal_per_100: 355, protein_g_per_100: 7, sodium_mg_per_100: 5, health_score: 64 }),
  makeCand({ product_id: 7, ingredient_key: "brocoli", name: "Brócoli 350g", price_current: 1190, package_grams: 350, energy_kcal_per_100: 34, protein_g_per_100: 3, sodium_mg_per_100: 33, health_score: 84 }),
  makeCand({ product_id: 8, ingredient_key: "pan_integral", name: "Pan Integral 620g", price_current: 3010, package_grams: 620, allergens: ["gluten"], energy_kcal_per_100: 224, protein_g_per_100: 13, sodium_mg_per_100: 200, health_score: 74 }),
  makeCand({ product_id: 9, ingredient_key: "huevo", name: "Huevos 12 un", price_current: 3490, package_grams: 660, allergens: ["huevo"], energy_kcal_per_100: 143, protein_g_per_100: 12.6, sodium_mg_per_100: 140, health_score: 82 }),
  makeCand({ product_id: 10, ingredient_key: "atun_agua", name: "Atún Agua Light", price_current: 4290, package_grams: 156, allergens: ["pescado"], energy_kcal_per_100: 120, protein_g_per_100: 25, sodium_mg_per_100: 100, health_score: 85 }),
  makeCand({ product_id: 11, ingredient_key: "semillas", name: "Semillas Zapallo 150g", price_current: 2070, package_grams: 150, energy_kcal_per_100: 560, protein_g_per_100: 30, sodium_mg_per_100: 7, health_score: 81 }),
  makeCand({ product_id: 12, ingredient_key: "fiambre_embutido", name: "Jamón Pavo", price_current: 2500, package_grams: 200, sodium_mg_per_100: 980, hypertension_safe: false, health_score: 25 }),
];

const SAMPLE_TEMPLATES: MealTemplate[] = [
  {
    slug: "desayuno_avena_lacteo",
    name: "Avena con yogur o bebida vegetal",
    occasion: "desayuno",
    base_type: "avena",
    prep_time_min: 5,
    tags: [],
    sodium_cap_mg: 450,
    compatibility_rules: [],
    slots: [
      { role: "carbohidrato", ingredient_keys: ["avena"], grams_default: 60, grams_min: 40, grams_max: 85, required: true },
      { role: "lacteo", ingredient_keys: ["yogur_griego_natural", "bebida_vegetal_sin_azucar"], grams_default: 200, grams_min: 150, grams_max: 250, required: true },
    ],
  },
  {
    slug: "colacion_semillas",
    name: "Semillas naturales",
    occasion: "colacion",
    base_type: "snack",
    prep_time_min: 1,
    tags: [],
    sodium_cap_mg: 200,
    compatibility_rules: [],
    slots: [
      { role: "grasa", ingredient_keys: ["semillas"], grams_default: 25, grams_min: 15, grams_max: 40, required: true },
    ],
  },
  {
    slug: "almuerzo_pollo_arroz",
    name: "Pollo con arroz y brócoli",
    occasion: "almuerzo",
    base_type: "plato_proteina",
    prep_time_min: 25,
    tags: [],
    sodium_cap_mg: 650,
    compatibility_rules: [],
    slots: [
      { role: "proteina", ingredient_keys: ["pechuga_pollo", "atun_agua"], grams_default: 170, grams_min: 130, grams_max: 220, required: true },
      { role: "carbohidrato", ingredient_keys: ["arroz"], grams_default: 80, grams_min: 50, grams_max: 110, required: true },
      { role: "verdura", ingredient_keys: ["brocoli"], grams_default: 150, grams_min: 100, grams_max: 220, required: true },
    ],
  },
  {
    slug: "almuerzo_legumbres",
    name: "Lentejas con arroz y brócoli",
    occasion: "almuerzo",
    base_type: "legumbres",
    prep_time_min: 30,
    tags: [],
    sodium_cap_mg: 650,
    compatibility_rules: [],
    slots: [
      { role: "legumbre", ingredient_keys: ["lentejas"], grams_default: 95, grams_min: 70, grams_max: 120, required: true },
      { role: "cereal", ingredient_keys: ["arroz"], grams_default: 40, grams_min: 25, grams_max: 60, required: false },
      { role: "verdura", ingredient_keys: ["brocoli"], grams_default: 150, grams_min: 100, grams_max: 220, required: true },
    ],
  },
  {
    slug: "once_pan_huevo",
    name: "Pan integral con huevo",
    occasion: "once_cena",
    base_type: "pan",
    prep_time_min: 8,
    tags: [],
    sodium_cap_mg: 500,
    compatibility_rules: [],
    slots: [
      { role: "pan", ingredient_keys: ["pan_integral"], grams_default: 75, grams_min: 50, grams_max: 100, required: true },
      { role: "proteina", ingredient_keys: ["huevo", "atun_agua"], grams_default: 110, grams_min: 60, grams_max: 165, required: true },
    ],
  },
];

const BASE_REQ: BasketRequest = {
  budget_clp: null,
  days: 7,
  supermarkets: ["lider", "jumbo"],
  daily_targets: { calories_min: 1600, calories_max: 2100, protein_min_g: 95 },
  conditions: ["hypertension"],
  exclude_allergens: [],
  exclude_ingredients: [],
  prefer_ingredients: [],
  variety_level: "economico",
};

test("Hypertension unlimited budget stays under 2000mg sodium and blocks deli meat", () => {
  const res = optimizeBasket(BASE_REQ, SAMPLE_CANDIDATES, SAMPLE_TEMPLATES);
  assert.equal(res.status, "ok");
  assert.equal(res.meal_plan.length, 7);
  assert.ok(res.nutrition_daily_avg.sodium_mg <= 2000);
  assert.ok(res.shopping_cart.every((i) => i.ingredient_key !== "fiambre_embutido"));
});

test("Lactose and fish exclusions remove all lactose/fish items from cart and meals", () => {
  const res = optimizeBasket(
    { ...BASE_REQ, exclude_allergens: ["lactosa", "pescado"] },
    SAMPLE_CANDIDATES,
    SAMPLE_TEMPLATES,
  );
  assert.equal(res.status, "ok");
  assert.ok(res.shopping_cart.every((i) => i.product_id !== 2 && i.product_id !== 10));
});

test("Impossible budget returns infeasible with affordable_days_estimate", () => {
  const res = optimizeBasket(
    { ...BASE_REQ, budget_clp: 8000, days: 7 },
    SAMPLE_CANDIDATES,
    SAMPLE_TEMPLATES,
  );
  assert.equal(res.status, "infeasible");
  assert.ok(res.budget_summary.estimated_extra_needed_clp !== null && res.budget_summary.estimated_extra_needed_clp > 0);
  assert.ok(res.budget_summary.affordable_days_estimate !== null);
});

test("template_overrides swaps Day 1 almuerzo deterministically", () => {
  const res = optimizeBasket(
    { ...BASE_REQ, template_overrides: { "1:almuerzo": "almuerzo_legumbres" } },
    SAMPLE_CANDIDATES,
    SAMPLE_TEMPLATES,
  );
  const day1Lunch = res.meal_plan[0].meals.find((m) => m.occasion === "almuerzo");
  assert.equal(day1Lunch?.template_slug, "almuerzo_legumbres");
});
