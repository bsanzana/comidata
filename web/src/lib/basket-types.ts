export type MealOccasion = "desayuno" | "colacion" | "almuerzo" | "once_cena";
export type VarietyLevel = "economico" | "variado";
export type ClinicalCondition = "hypertension";

export const MEAL_OCCASIONS: readonly MealOccasion[] = [
  "desayuno",
  "colacion",
  "almuerzo",
  "once_cena",
] as const;

export const OCCASION_LABELS: Record<MealOccasion, string> = {
  desayuno: "Desayuno",
  colacion: "Colación",
  almuerzo: "Almuerzo",
  once_cena: "Once / Cena",
};

export const ALLERGEN_LABELS: Record<string, string> = {
  lactosa: "Sin lactosa",
  gluten: "Sin gluten",
  huevo: "Sin huevo",
  pescado: "Sin pescado",
  mariscos: "Sin mariscos",
  soya: "Sin soya",
  mani: "Sin maní",
  frutos_secos: "Sin frutos secos",
};

export const INGREDIENT_LABELS: Record<string, string> = {
  pechuga_pollo: "Pechuga de pollo",
  pollo_otro: "Pollo (trutro/otros)",
  pavo_magro: "Pavo magro",
  vacuno_magro: "Vacuno magro",
  cerdo_magro: "Cerdo magro",
  pescado_blanco: "Pescado blanco",
  salmon: "Salmón",
  atun_agua: "Atún al agua",
  atun_aceite: "Atún en aceite",
  jurel: "Jurel",
  mariscos: "Mariscos",
  huevo: "Huevos",
  lentejas: "Lentejas",
  garbanzos: "Garbanzos",
  porotos: "Porotos",
  arvejas_secas: "Arvejas partidas",
  tofu: "Tofu",
  soya_texturizada: "Soya texturizada",
  edamame: "Edamame",
  leche_descremada: "Leche descremada",
  leche_semidescremada: "Leche semidescremada",
  leche_entera: "Leche entera",
  bebida_vegetal_sin_azucar: "Bebida vegetal sin azúcar",
  yogur_griego_natural: "Yogur griego natural",
  yogur_proteico_natural: "Yogur proteico natural",
  yogur_natural: "Yogur natural",
  ricotta: "Ricotta",
  quesillo: "Quesillo",
  queso_fresco: "Queso fresco",
  avena: "Avena",
  pan_integral: "Pan integral",
  pan_pita: "Pan pita",
  pan_molde: "Pan de molde",
  tortilla_wrap: "Tortillas / wraps",
  arroz_integral: "Arroz integral",
  arroz: "Arroz",
  fideos: "Fideos / pasta",
  quinoa: "Quinoa",
  papa: "Papas",
  brocoli: "Brócoli",
  espinaca: "Espinaca",
  porotos_verdes: "Porotos verdes",
  ensalada_mixta: "Ensaladas verdes",
  verdura_congelada: "Verduras congeladas",
  tomate: "Tomate",
  palta: "Palta",
  fruta_fresca: "Fruta fresca",
  frutos_rojos: "Berries / frutos rojos",
  semillas: "Semillas (chía/zapallo)",
  frutos_secos_naturales: "Frutos secos naturales",
  mantequilla_mani: "Mantequilla de maní",
  aceite_oliva: "Aceite de oliva",
  proteina_polvo: "Proteína en polvo",
};

export interface BasketRequest {
  budget_clp: number | null;
  days: number;
  supermarkets: string[];
  daily_targets: {
    calories_min: number;
    calories_max: number;
    protein_min_g: number;
  };
  conditions: ClinicalCondition[];
  exclude_allergens: string[];
  exclude_ingredients: string[];
  prefer_ingredients: string[];
  variety_level: VarietyLevel;
  template_overrides?: Record<string, string>;
}

export interface ProductCandidate {
  product_id: number;
  supermarket_slug: string;
  supermarket_name: string;
  name: string;
  brand: string | null;
  category_slug: string | null;
  url: string | null;
  image_url: string | null;
  local_image_path: string | null;
  price_current: number;
  package_grams: number;
  ingredient_key: string;
  flavor_profile: string | null;
  allergens: string[];
  health_score: number;
  hypertension_safe: boolean;
  is_real_deal: boolean;
  discount_vs_median_pct: number | null;
  energy_kcal_per_100: number;
  protein_g_per_100: number;
  carbs_g_per_100: number;
  total_fat_g_per_100: number;
  saturated_fat_g_per_100: number;
  sugars_g_per_100: number;
  fiber_g_per_100: number;
  sodium_mg_per_100: number;
}

export interface MealTemplateSlot {
  role: string;
  ingredient_keys: string[];
  grams_default: number;
  grams_min: number;
  grams_max: number;
  required: boolean;
}

export interface CompatibilityRule {
  if_slot_in?: { role: string; keys: string[] };
  excludes?: { role: string; keys: string[] };
  note?: string;
}

export interface MealTemplate {
  slug: string;
  name: string;
  occasion: MealOccasion;
  base_type: string;
  prep_time_min: number;
  tags: string[];
  slots: MealTemplateSlot[];
  compatibility_rules: CompatibilityRule[];
  sodium_cap_mg: number;
}

export interface PlannedMealIngredient {
  role: string;
  ingredient_key: string;
  ingredient_label: string;
  product_id: number;
  product_name: string;
  supermarket_slug: string;
  grams: number;
  kcal: number;
  protein_g: number;
  sodium_mg: number;
}

export interface PlannedMeal {
  occasion: MealOccasion;
  template_slug: string;
  template_name: string;
  prep_time_min: number;
  ingredients: PlannedMealIngredient[];
  totals: {
    kcal: number;
    protein_g: number;
    carbs_g: number;
    fat_g: number;
    sodium_mg: number;
    sodium_cap_mg: number;
  };
}

export interface PlannedDay {
  day: number;
  meals: PlannedMeal[];
  totals: {
    kcal: number;
    protein_g: number;
    carbs_g: number;
    fat_g: number;
    saturated_fat_g: number;
    sugars_g: number;
    fiber_g: number;
    sodium_mg: number;
  };
}

export interface CartItem {
  product_id: number;
  name: string;
  brand: string | null;
  supermarket_slug: string;
  supermarket_name: string;
  ingredient_key: string;
  ingredient_label: string;
  url: string | null;
  image_url: string | null;
  local_image_path: string | null;
  unit_price_clp: number;
  packages: number;
  checkout_subtotal_clp: number;
  package_grams: number;
  used_grams: number;
  leftover_grams: number;
  leftover_pct: number;
  prorated_clp: number;
  health_score: number;
  is_real_deal: boolean;
  discount_vs_median_pct: number | null;
  sodium_mg_per_100: number;
  protein_g_per_100: number;
}

export interface BasketResponse {
  status: "ok" | "tight_budget" | "infeasible";
  status_message: string;
  budget_summary: {
    budget_clp: number | null;
    checkout_total_clp: number;
    prorated_period_clp: number;
    prorated_daily_clp: number;
    estimated_extra_needed_clp: number | null;
    affordable_days_estimate: number | null;
    leftover_summary: string;
  };
  nutrition_daily_avg: {
    kcal: number;
    protein_g: number;
    carbs_g: number;
    fat_g: number;
    saturated_fat_g: number;
    sugars_g: number;
    fiber_g: number;
    sodium_mg: number;
    sodium_limit_mg: number | null;
  };
  shopping_cart: CartItem[];
  meal_plan: PlannedDay[];
  explanations: string[];
  available_swaps_by_occasion: Record<MealOccasion, Array<{ slug: string; name: string }>>;
}

export interface BasketOptionsResponse {
  ingredients: Array<{
    key: string;
    label: string;
    count_all: number;
    count_hypertension: number;
  }>;
  allergens: Array<{ key: string; label: string }>;
  templates_count: number;
}
