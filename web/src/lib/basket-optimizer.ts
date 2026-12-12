import {
  type BasketRequest,
  type BasketResponse,
  type CartItem,
  INGREDIENT_LABELS,
  MEAL_OCCASIONS,
  type MealOccasion,
  type MealTemplate,
  type PlannedDay,
  type PlannedMeal,
  type PlannedMealIngredient,
  type ProductCandidate,
} from "./basket-types";

const HYPERTENSION_DAILY_SODIUM_LIMIT_MG = 2000;
const ECONOMIC_DEPRIORITIZED_KEYS = new Set([
  "mariscos",
  "salmon",
  "proteina_polvo",
  "frutos_rojos",
  "aceite_oliva",
]);

/** Fallback package weight (g) when a product has no net_content_value (e.g. egg packs). */
export function inferPackageGrams(
  name: string,
  ingredientKey: string,
  edibleNet: number | null,
  netVal: number | null,
  servingVal: number | null,
  servingsPerContainer: number | null,
): number {
  if (edibleNet && edibleNet >= 20) return edibleNet;
  if (netVal && netVal >= 20) return netVal;
  if (servingVal && servingsPerContainer && servingVal * servingsPerContainer >= 20) {
    return Math.round(servingVal * servingsPerContainer);
  }
  if (ingredientKey === "huevo") {
    const m = name.match(/(\d+)\s*(?:un|unidades|huevos)\b/i);
    const units = m ? Number(m[1]) : 12;
    return Math.max(1, units) * 55;
  }
  return 500;
}

function pricePer100g(c: ProductCandidate): number {
  const grams = Math.max(20, c.package_grams);
  return (c.price_current / grams) * 100;
}

function rankCandidatesForKey(
  list: ProductCandidate[],
  mode: "health" | "value",
): ProductCandidate[] {
  return [...list].sort((a, b) => {
    if (mode === "health") {
      const scoreA = a.health_score + (a.is_real_deal ? 3 : 0);
      const scoreB = b.health_score + (b.is_real_deal ? 3 : 0);
      if (Math.abs(scoreB - scoreA) > 1.0) return scoreB - scoreA;
      return pricePer100g(a) - pricePer100g(b);
    }
    // Value mode: among genuinely healthy items (health_score >= 55), aggressively minimize real cost
    const healthyA = a.health_score >= 55 ? 1 : 0;
    const healthyB = b.health_score >= 55 ? 1 : 0;
    if (healthyA !== healthyB) return healthyB - healthyA;

    const dealFactorA = a.is_real_deal ? 0.92 : 1.0;
    const dealFactorB = b.is_real_deal ? 0.92 : 1.0;
    const costMetricA = pricePer100g(a) * Math.pow(Math.max(800, a.price_current) / 2500, 0.45) * dealFactorA;
    const costMetricB = pricePer100g(b) * Math.pow(Math.max(800, b.price_current) / 2500, 0.45) * dealFactorB;
    if (Math.abs(costMetricA - costMetricB) > 1) return costMetricA - costMetricB;
    return b.health_score - a.health_score;
  });
}

function buildKeyPools(
  candidates: ProductCandidate[],
  mode: "health" | "value",
): Map<string, ProductCandidate[]> {
  const byKey = new Map<string, ProductCandidate[]>();
  for (const c of candidates) {
    const arr = byKey.get(c.ingredient_key);
    if (arr) arr.push(c);
    else byKey.set(c.ingredient_key, [c]);
  }
  const ranked = new Map<string, ProductCandidate[]>();
  for (const [key, list] of byKey.entries()) {
    ranked.set(key, rankCandidatesForKey(list, mode));
  }
  return ranked;
}

function chooseBestSkuForSlot(
  allowedKeys: string[],
  pools: Map<string, ProductCandidate[]>,
  preferSet: Set<string>,
  mode: "health" | "value",
  reuseCounts: Map<number, number>,
  maxSodiumForSlotMg?: number,
  grams?: number,
): ProductCandidate | null {
  let best: ProductCandidate | null = null;
  let bestMetric = -Infinity;

  // In value/economic mode, prefer everyday affordable connectors over luxury ones (unless user explicitly prefers them)
  const effectiveKeys =
    mode === "value"
      ? (() => {
          const nonLuxury = allowedKeys.filter(
            (k) =>
              (!ECONOMIC_DEPRIORITIZED_KEYS.has(k) || preferSet.has(k)) &&
              (pools.get(k)?.length ?? 0) > 0,
          );
          return nonLuxury.length > 0 ? nonLuxury : allowedKeys;
        })()
      : allowedKeys;

  for (const key of effectiveKeys) {
    const list = pools.get(key);
    if (!list || list.length === 0) continue;
    const preferBonus = preferSet.has(key) ? 14 : 0;

    // Inspect top 4 candidates for this connector
    for (const cand of list.slice(0, 4)) {
      if (
        maxSodiumForSlotMg !== undefined &&
        grams !== undefined &&
        (cand.sodium_mg_per_100 * grams) / 100 > maxSodiumForSlotMg
      ) {
        continue;
      }
      const alreadyUsedBonus = reuseCounts.has(cand.product_id)
        ? mode === "value"
          ? 18
          : 6
        : 0;
      const dealBonus = cand.is_real_deal ? 4 : 0;
      let metric: number;
      if (mode === "health") {
        metric = cand.health_score + preferBonus + dealBonus + alreadyUsedBonus - pricePer100g(cand) * 0.004;
      } else {
        const healthyGate = cand.health_score >= 55 ? 0 : -400;
        const p = Math.max(60, pricePer100g(cand));
        const packPen = Math.pow(Math.max(800, cand.price_current) / 2500, 0.45);
        const effCost = p * packPen * (cand.is_real_deal ? 0.92 : 1.0);
        // Higher metric = cheaper healthy item + reuse bonus + slight preference nudge
        metric = healthyGate + (100_000 / Math.max(50, effCost)) + preferBonus * 3 + alreadyUsedBonus * 4;
      }
      if (metric > bestMetric) {
        bestMetric = metric;
        best = cand;
      }
    }
  }
  return best;
}

function instantiateMeal(
  template: MealTemplate,
  pools: Map<string, ProductCandidate[]>,
  preferSet: Set<string>,
  mode: "health" | "value",
  reuseCounts: Map<number, number>,
  isHypertension: boolean,
): PlannedMeal | null {
  const chosenRoleKeys = new Map<string, string>();
  const excludedByRole = new Map<string, Set<string>>();

  const ingredients: Array<{
    slot: MealTemplate["slots"][number];
    cand: ProductCandidate;
    grams: number;
  }> = [];

  for (const slot of template.slots) {
    const excludedKeys = excludedByRole.get(slot.role) ?? new Set<string>();
    const allowedKeys = slot.ingredient_keys.filter((k) => !excludedKeys.has(k));
    if (allowedKeys.length === 0) {
      if (slot.required) return null;
      continue;
    }

    let cand = chooseBestSkuForSlot(allowedKeys, pools, preferSet, mode, reuseCounts);
    if (!cand) {
      if (slot.required) return null;
      continue;
    }

    // Apply compatibility rules triggered by this slot
    chosenRoleKeys.set(slot.role, cand.ingredient_key);
    for (const rule of template.compatibility_rules || []) {
      if (
        rule.if_slot_in &&
        rule.if_slot_in.role === slot.role &&
        rule.if_slot_in.keys.includes(cand.ingredient_key) &&
        rule.excludes
      ) {
        const set = excludedByRole.get(rule.excludes.role) ?? new Set<string>();
        for (const exKey of rule.excludes.keys) set.add(exKey);
        excludedByRole.set(rule.excludes.role, set);
      }
    }

    ingredients.push({ slot, cand, grams: slot.grams_default });
  }

  // Enforce per-meal sodium cap for hypertension by swapping highest-sodium slot to lowest-sodium alternative
  if (isHypertension) {
    const mealSodium = () =>
      ingredients.reduce((sum, it) => sum + (it.cand.sodium_mg_per_100 * it.grams) / 100, 0);

    for (let attempt = 0; attempt < 3 && mealSodium() > template.sodium_cap_mg; attempt++) {
      // Find ingredient contributing most sodium
      let worstIdx = -1;
      let worstSod = -1;
      ingredients.forEach((it, idx) => {
        const s = (it.cand.sodium_mg_per_100 * it.grams) / 100;
        if (s > worstSod) {
          worstSod = s;
          worstIdx = idx;
        }
      });
      if (worstIdx < 0) break;
      const target = ingredients[worstIdx];
      // Look for lower-sodium candidate in the same slot
      let lowerCand: ProductCandidate | null = null;
      for (const k of target.slot.ingredient_keys) {
        for (const alt of pools.get(k) ?? []) {
          if (
            alt.sodium_mg_per_100 < target.cand.sodium_mg_per_100 &&
            (!lowerCand || alt.sodium_mg_per_100 < lowerCand.sodium_mg_per_100)
          ) {
            lowerCand = alt;
          }
        }
      }
      if (lowerCand) {
        target.cand = lowerCand;
      } else if (target.grams > target.slot.grams_min) {
        target.grams = target.slot.grams_min;
      } else {
        break;
      }
    }
  }

  // Update reuse counts
  for (const it of ingredients) {
    reuseCounts.set(it.cand.product_id, (reuseCounts.get(it.cand.product_id) ?? 0) + 1);
  }

  return buildPlannedMealObject(template, ingredients);
}

function buildPlannedMealObject(
  template: MealTemplate,
  items: Array<{ slot: MealTemplate["slots"][number]; cand: ProductCandidate; grams: number }>,
): PlannedMeal {
  let kcal = 0;
  let protein = 0;
  let carbs = 0;
  let fat = 0;
  let sodium = 0;

  const mapped: PlannedMealIngredient[] = items.map(({ slot, cand, grams }) => {
    const f = grams / 100;
    const ikcal = Math.round(cand.energy_kcal_per_100 * f);
    const iprot = round1(cand.protein_g_per_100 * f);
    const isod = round1(cand.sodium_mg_per_100 * f);
    kcal += cand.energy_kcal_per_100 * f;
    protein += cand.protein_g_per_100 * f;
    carbs += cand.carbs_g_per_100 * f;
    fat += cand.total_fat_g_per_100 * f;
    sodium += cand.sodium_mg_per_100 * f;

    return {
      role: slot.role,
      ingredient_key: cand.ingredient_key,
      ingredient_label: INGREDIENT_LABELS[cand.ingredient_key] ?? cand.ingredient_key,
      product_id: cand.product_id,
      product_name: cand.name,
      supermarket_slug: cand.supermarket_slug,
      grams: Math.round(grams),
      kcal: ikcal,
      protein_g: iprot,
      sodium_mg: isod,
    };
  });

  return {
    occasion: template.occasion,
    template_slug: template.slug,
    template_name: template.name,
    prep_time_min: template.prep_time_min,
    ingredients: mapped,
    totals: {
      kcal: Math.round(kcal),
      protein_g: round1(protein),
      carbs_g: round1(carbs),
      fat_g: round1(fat),
      sodium_mg: round1(sodium),
      sodium_cap_mg: template.sodium_cap_mg,
    },
  };
}

function round1(n: number): number {
  return Math.round(n * 10) / 10;
}

interface InternalPlanResult {
  days: PlannedDay[];
  cart: CartItem[];
  checkoutTotal: number;
  proratedTotal: number;
  dailyAvg: BasketResponse["nutrition_daily_avg"];
}

function buildPlanPass(
  request: BasketRequest,
  candidates: ProductCandidate[],
  validTemplatesByOccasion: Record<MealOccasion, MealTemplate[]>,
  mode: "health" | "value",
  compactFactor: boolean,
): InternalPlanResult | null {
  const pools = buildKeyPools(candidates, mode);
  const preferSet = new Set(request.prefer_ingredients);
  const isHypertension = request.conditions.includes("hypertension");
  const candidateById = new Map(candidates.map((c) => [c.product_id, c]));
  const templateBySlug = new Map<string, MealTemplate>();
  for (const occ of MEAL_OCCASIONS) {
    for (const tpl of validTemplatesByOccasion[occ]) {
      templateBySlug.set(tpl.slug, tpl);
    }
  }

  // Score templates per occasion
  const scoredByOccasion: Record<MealOccasion, MealTemplate[]> = {
    desayuno: [],
    colacion: [],
    almuerzo: [],
    once_cena: [],
  };

  for (const occ of MEAL_OCCASIONS) {
    const scored = validTemplatesByOccasion[occ].map((tpl) => {
      let score = 0;
      let estMealCost = 0;
      let count = 0;
      for (const slot of tpl.slots) {
        const best = chooseBestSkuForSlot(
          slot.ingredient_keys,
          pools,
          preferSet,
          mode,
          new Map(),
        );
        if (best) {
          score += best.health_score + (preferSet.has(best.ingredient_key) ? 18 : 0);
          estMealCost += (pricePer100g(best) * slot.grams_default) / 100;
          count += 1;
        }
      }
      if (mode === "value") {
        // Minimize estimated CLP per meal + avoid luxury templates unless preferred
        const hasLuxuryRequired = tpl.slots.some(
          (s) =>
            s.required &&
            s.ingredient_keys.every((k) => ECONOMIC_DEPRIORITIZED_KEYS.has(k) && !preferSet.has(k)),
        );
        const prefHits = tpl.slots.some((s) => s.ingredient_keys.some((k) => preferSet.has(k))) ? 250 : 0;
        return { tpl, score: -estMealCost + prefHits - (hasLuxuryRequired ? 5000 : 0) };
      }
      return { tpl, score: count > 0 ? score / count : 0 };
    });
    scored.sort((a, b) => b.score - a.score);
    scoredByOccasion[occ] = scored.map((s) => s.tpl);
  }

  // Determine rotation pool size per occasion
  const poolSize: Record<MealOccasion, number> =
    compactFactor
      ? { desayuno: 1, colacion: 1, almuerzo: 2, once_cena: 1 }
      : request.variety_level === "economico"
        ? { desayuno: 2, colacion: 2, almuerzo: 3, once_cena: 2 }
        : { desayuno: 4, colacion: 3, almuerzo: 5, once_cena: 4 };

  const reuseCounts = new Map<number, number>();
  const plannedDays: PlannedDay[] = [];

  for (let d = 1; d <= request.days; d++) {
    const dayMeals: PlannedMeal[] = [];
    const dayRawItems: Array<{
      template: MealTemplate;
      items: Array<{ slot: MealTemplate["slots"][number]; cand: ProductCandidate; grams: number }>;
    }> = [];

    for (const occ of MEAL_OCCASIONS) {
      const available = scoredByOccasion[occ];
      if (available.length === 0) continue;

      const overrideSlug = request.template_overrides?.[`${d}:${occ}`];
      const overrideTpl = overrideSlug ? templateBySlug.get(overrideSlug) : undefined;
      const cap = Math.min(poolSize[occ], available.length);
      const selectedTpl =
        overrideTpl && overrideTpl.occasion === occ
          ? overrideTpl
          : available[(d - 1) % cap];

      const meal = instantiateMeal(
        selectedTpl,
        pools,
        preferSet,
        mode,
        reuseCounts,
        isHypertension,
      );
      if (meal) {
        dayMeals.push(meal);
        dayRawItems.push({
          template: selectedTpl,
          items: meal.ingredients.map((ing) => ({
            slot: selectedTpl.slots.find((s) => s.role === ing.role) ?? selectedTpl.slots[0],
            cand: candidateById.get(ing.product_id)!,
            grams: ing.grams,
          })),
        });
      }
    }

    if (dayMeals.length === 0) return null;

    // Portion scaling pass to nudge daily kcal toward [calories_min, calories_max] and protein toward protein_min_g
    const targetMidKcal = (request.daily_targets.calories_min + request.daily_targets.calories_max) / 2;
    for (let iter = 0; iter < 3; iter++) {
      let curKcal = 0;
      let curProt = 0;
      let curSod = 0;
      for (const m of dayRawItems) {
        for (const it of m.items) {
          curKcal += (it.cand.energy_kcal_per_100 * it.grams) / 100;
          curProt += (it.cand.protein_g_per_100 * it.grams) / 100;
          curSod += (it.cand.sodium_mg_per_100 * it.grams) / 100;
        }
      }

      const needsMoreKcal = curKcal < request.daily_targets.calories_min;
      const needsLessKcal = curKcal > request.daily_targets.calories_max;
      const needsMoreProt = curProt < request.daily_targets.protein_min_g;

      if (!needsMoreKcal && !needsLessKcal && !needsMoreProt) break;

      const factor = needsLessKcal
        ? Math.max(0.75, targetMidKcal / Math.max(1, curKcal))
        : needsMoreKcal
          ? Math.min(1.3, targetMidKcal / Math.max(1, curKcal))
          : 1.0;

      for (const m of dayRawItems) {
        for (const it of m.items) {
          let nextGrams = it.grams;
          if (needsMoreProt && !needsLessKcal && it.cand.protein_g_per_100 >= 10) {
            nextGrams = Math.min(it.slot.grams_max, Math.round(it.grams * 1.18));
          } else if (factor !== 1.0) {
            nextGrams = Math.max(
              it.slot.grams_min,
              Math.min(it.slot.grams_max, Math.round(it.grams * factor)),
            );
          }

          if (isHypertension && nextGrams > it.grams) {
            const addedSod = (it.cand.sodium_mg_per_100 * (nextGrams - it.grams)) / 100;
            if (curSod + addedSod > HYPERTENSION_DAILY_SODIUM_LIMIT_MG) {
              continue;
            }
            curSod += addedSod;
          }
          it.grams = nextGrams;
        }
      }
    }

    // Recompute final meals and day totals
    const finalMeals = dayRawItems.map((m) => buildPlannedMealObject(m.template, m.items));
    let dKcal = 0,
      dProt = 0,
      dCarbs = 0,
      dFat = 0,
      dSat = 0,
      dSug = 0,
      dFib = 0,
      dSod = 0;

    for (const m of dayRawItems) {
      for (const it of m.items) {
        const f = it.grams / 100;
        dKcal += it.cand.energy_kcal_per_100 * f;
        dProt += it.cand.protein_g_per_100 * f;
        dCarbs += it.cand.carbs_g_per_100 * f;
        dFat += it.cand.total_fat_g_per_100 * f;
        dSat += it.cand.saturated_fat_g_per_100 * f;
        dSug += it.cand.sugars_g_per_100 * f;
        dFib += it.cand.fiber_g_per_100 * f;
        dSod += it.cand.sodium_mg_per_100 * f;
      }
    }

    plannedDays.push({
      day: d,
      meals: finalMeals,
      totals: {
        kcal: Math.round(dKcal),
        protein_g: round1(dProt),
        carbs_g: round1(dCarbs),
        fat_g: round1(dFat),
        saturated_fat_g: round1(dSat),
        sugars_g: round1(dSug),
        fiber_g: round1(dFib),
        sodium_mg: round1(dSod),
      },
    });
  }

  // Consolidate shopping cart across all days
  const usedGramsByProduct = new Map<number, number>();
  for (const day of plannedDays) {
    for (const meal of day.meals) {
      for (const ing of meal.ingredients) {
        usedGramsByProduct.set(
          ing.product_id,
          (usedGramsByProduct.get(ing.product_id) ?? 0) + ing.grams,
        );
      }
    }
  }

  const cart: CartItem[] = [];
  let checkoutTotal = 0;
  let proratedTotal = 0;

  for (const [pid, usedGrams] of usedGramsByProduct.entries()) {
    const c = candidateById.get(pid);
    if (!c) continue;
    const pkgGrams = Math.max(20, c.package_grams);
    const packages = Math.max(1, Math.ceil(usedGrams / pkgGrams));
    const totalBoughtGrams = packages * pkgGrams;
    const leftoverGrams = Math.max(0, Math.round(totalBoughtGrams - usedGrams));
    const leftoverPct = Math.round((leftoverGrams / totalBoughtGrams) * 100);
    const subtotal = packages * c.price_current;
    const prorated = Math.round((usedGrams / totalBoughtGrams) * subtotal);

    checkoutTotal += subtotal;
    proratedTotal += prorated;

    cart.push({
      product_id: c.product_id,
      name: c.name,
      brand: c.brand,
      supermarket_slug: c.supermarket_slug,
      supermarket_name: c.supermarket_name,
      ingredient_key: c.ingredient_key,
      ingredient_label: INGREDIENT_LABELS[c.ingredient_key] ?? c.ingredient_key,
      url: c.url,
      image_url: c.image_url,
      local_image_path: c.local_image_path,
      unit_price_clp: c.price_current,
      packages,
      checkout_subtotal_clp: subtotal,
      package_grams: Math.round(pkgGrams),
      used_grams: Math.round(usedGrams),
      leftover_grams: leftoverGrams,
      leftover_pct: leftoverPct,
      prorated_clp: prorated,
      health_score: c.health_score,
      is_real_deal: c.is_real_deal,
      discount_vs_median_pct: c.discount_vs_median_pct,
      sodium_mg_per_100: c.sodium_mg_per_100,
      protein_g_per_100: c.protein_g_per_100,
    });
  }

  cart.sort((a, b) => b.checkout_subtotal_clp - a.checkout_subtotal_clp);

  const n = Math.max(1, plannedDays.length);
  const dailyAvg: BasketResponse["nutrition_daily_avg"] = {
    kcal: Math.round(plannedDays.reduce((s, d) => s + d.totals.kcal, 0) / n),
    protein_g: round1(plannedDays.reduce((s, d) => s + d.totals.protein_g, 0) / n),
    carbs_g: round1(plannedDays.reduce((s, d) => s + d.totals.carbs_g, 0) / n),
    fat_g: round1(plannedDays.reduce((s, d) => s + d.totals.fat_g, 0) / n),
    saturated_fat_g: round1(plannedDays.reduce((s, d) => s + d.totals.saturated_fat_g, 0) / n),
    sugars_g: round1(plannedDays.reduce((s, d) => s + d.totals.sugars_g, 0) / n),
    fiber_g: round1(plannedDays.reduce((s, d) => s + d.totals.fiber_g, 0) / n),
    sodium_mg: round1(plannedDays.reduce((s, d) => s + d.totals.sodium_mg, 0) / n),
    sodium_limit_mg: isHypertension ? HYPERTENSION_DAILY_SODIUM_LIMIT_MG : null,
  };

  return { days: plannedDays, cart, checkoutTotal, proratedTotal, dailyAvg };
}

export function optimizeBasket(
  request: BasketRequest,
  allCandidates: ProductCandidate[],
  allTemplates: MealTemplate[],
): BasketResponse {
  const isHypertension = request.conditions.includes("hypertension");
  const storeSet = new Set(request.supermarkets.map((s) => s.toLowerCase()));
  const exclAllergens = new Set(request.exclude_allergens.map((a) => a.toLowerCase()));
  const exclIngredients = new Set(request.exclude_ingredients.map((i) => i.toLowerCase()));

  // Hard clinical + user safety filter (defense-in-depth alongside SQL filter)
  const filtered = allCandidates.filter((c) => {
    if (storeSet.size > 0 && !storeSet.has(c.supermarket_slug.toLowerCase())) return false;
    if (isHypertension && !c.hypertension_safe) return false;
    if (exclIngredients.has(c.ingredient_key.toLowerCase())) return false;
    for (const al of c.allergens) {
      if (exclAllergens.has(al.toLowerCase())) return false;
    }
    return c.price_current > 0 && c.energy_kcal_per_100 >= 0;
  });

  const availableKeys = new Set(filtered.map((c) => c.ingredient_key));

  // Filter templates whose required slots have >= 1 live candidate
  const validByOccasion: Record<MealOccasion, MealTemplate[]> = {
    desayuno: [],
    colacion: [],
    almuerzo: [],
    once_cena: [],
  };
  for (const tpl of allTemplates) {
    const ok = tpl.slots.every(
      (s) => !s.required || s.ingredient_keys.some((k) => availableKeys.has(k)),
    );
    if (ok) validByOccasion[tpl.occasion].push(tpl);
  }

  const availableSwaps: BasketResponse["available_swaps_by_occasion"] = {
    desayuno: validByOccasion.desayuno.map((t) => ({ slug: t.slug, name: t.name })),
    colacion: validByOccasion.colacion.map((t) => ({ slug: t.slug, name: t.name })),
    almuerzo: validByOccasion.almuerzo.map((t) => ({ slug: t.slug, name: t.name })),
    once_cena: validByOccasion.once_cena.map((t) => ({ slug: t.slug, name: t.name })),
  };

  // Run Pass 1: if user chose "economico", optimize for cheapest healthy from the start!
  const initialMode: "health" | "value" =
    request.variety_level === "economico" ? "value" : "health";
  const initialPass = buildPlanPass(request, filtered, validByOccasion, initialMode, false);
  const healthPass =
    initialMode === "health"
      ? initialPass
      : buildPlanPass(request, filtered, validByOccasion, "health", false);
  if (!initialPass) {
    return {
      status: "infeasible",
      status_message:
        "No encontramos suficientes productos en stock que cumplan todas las exclusiones y alergias seleccionadas. Prueba quitar alguna restricción o incluir ambos supermercados.",
      budget_summary: {
        budget_clp: request.budget_clp,
        checkout_total_clp: 0,
        prorated_period_clp: 0,
        prorated_daily_clp: 0,
        estimated_extra_needed_clp: null,
        affordable_days_estimate: 0,
        leftover_summary: "Sin productos seleccionados.",
      },
      nutrition_daily_avg: {
        kcal: 0,
        protein_g: 0,
        carbs_g: 0,
        fat_g: 0,
        saturated_fat_g: 0,
        sugars_g: 0,
        fiber_g: 0,
        sodium_mg: 0,
        sodium_limit_mg: isHypertension ? HYPERTENSION_DAILY_SODIUM_LIMIT_MG : null,
      },
      shopping_cart: [],
      meal_plan: [],
      explanations: ["No hubo plantillas con stock completo tras aplicar los filtros actuales."],
      available_swaps_by_occasion: availableSwaps,
    };
  }

  let chosen = initialPass;
  let status: BasketResponse["status"] = "ok";
  let statusMessage =
    initialMode === "value"
      ? "Canasta económica armada con las opciones saludables más baratas en stock hoy."
      : "Canasta optimizada priorizando densidad nutricional, variedad y disponibilidad real hoy.";
  let extraNeeded: number | null = null;
  let affordableDays: number | null = null;

  const budget = request.budget_clp;

  if (budget !== null && chosen.checkoutTotal > budget) {
    // Pass 2: swap to value-oriented healthy SKUs (if we started in health mode)
    if (initialMode !== "value") {
      const valuePass = buildPlanPass(request, filtered, validByOccasion, "value", false);
      if (valuePass && valuePass.checkoutTotal < chosen.checkoutTotal) {
        chosen = valuePass;
      }
    }

    // Pass 3: compact template rotation to minimize partially-used packages
    if (chosen.checkoutTotal > budget) {
      const compactPass = buildPlanPass(request, filtered, validByOccasion, "value", true);
      if (compactPass && compactPass.checkoutTotal < chosen.checkoutTotal) {
        chosen = compactPass;
      }
    }

    if (chosen.checkoutTotal <= budget) {
      if (chosen.dailyAvg.protein_g < request.daily_targets.protein_min_g * 0.92) {
        status = "tight_budget";
        extraNeeded = Math.max(0, (healthPass?.checkoutTotal ?? chosen.checkoutTotal) - budget);
        statusMessage = `Ajustamos el carrito dentro de tu presupuesto ($${chosen.checkoutTotal.toLocaleString("es-CL")}), logrando ${chosen.dailyAvg.protein_g} g de proteína/día (meta: ${request.daily_targets.protein_min_g} g). Con +$${extraNeeded.toLocaleString("es-CL")} alcanzas la versión óptima.`;
      } else {
        status = "ok";
        statusMessage = `Canasta optimizada dentro de tu presupuesto usando las alternativas saludables más económicas hoy.`;
      }
    } else {
      status = "infeasible";
      extraNeeded = chosen.checkoutTotal - budget;
      affordableDays = Math.max(
        0,
        Math.min(request.days - 1, Math.floor((budget / Math.max(1, chosen.checkoutTotal)) * request.days)),
      );
      statusMessage = `Con $${budget.toLocaleString("es-CL")} no alcanza a comprar todos los envases para ${request.days} días saludables (mínimo viable hoy: $${chosen.checkoutTotal.toLocaleString("es-CL")}, faltan $${extraNeeded.toLocaleString("es-CL")}). Con ese monto podrías cubrir aprox. ${affordableDays} día(s).`;
    }
  } else if (chosen.dailyAvg.protein_g < request.daily_targets.protein_min_g * 0.92) {
    status = "tight_budget";
    statusMessage = `Canasta saludable armada, aunque con las restricciones elegidas llega a ${chosen.dailyAvg.protein_g} g de proteína/día (meta: ${request.daily_targets.protein_min_g} g).`;
  }

  // Build transparent explanations
  const explanations: string[] = [];
  if (isHypertension) {
    explanations.push(
      `Perfil Hipertensión activo: descartamos fiambres, quesos maduros, productos con sello Alto en Sodio y etiquetas con sodio sospechoso. Promedio diario: ${chosen.dailyAvg.sodium_mg} mg / ${HYPERTENSION_DAILY_SODIUM_LIMIT_MG} mg.`,
    );
  }
  if (request.exclude_allergens.length > 0) {
    explanations.push(
      `Alérgenos excluidos: ${request.exclude_allergens.join(", ")}.`,
    );
  }
  if (request.exclude_ingredients.length > 0) {
    const names = request.exclude_ingredients.map((k) => INGREDIENT_LABELS[k] ?? k);
    explanations.push(`Ingredientes excluidos por preferencia: ${names.join(", ")}.`);
  }
  const dealsCount = chosen.cart.filter((i) => i.is_real_deal).length;
  if (dealsCount > 0) {
    explanations.push(`Aprovechamos ${dealsCount} producto(s) con Baja real respecto a su mediana de 60 días.`);
  }

  const leftoverItems = chosen.cart
    .filter((i) => i.leftover_pct >= 35)
    .slice(0, 3)
    .map((i) => `${i.ingredient_label} (~${i.leftover_pct}%)`);
  const leftoverSummary =
    leftoverItems.length > 0
      ? `Te queda saldo útil para la próxima semana en: ${leftoverItems.join(", ")}.`
      : "Los envases seleccionados se aprovechan casi por completo en este período.";

  return {
    status,
    status_message: statusMessage,
    budget_summary: {
      budget_clp: budget,
      checkout_total_clp: chosen.checkoutTotal,
      prorated_period_clp: chosen.proratedTotal,
      prorated_daily_clp: Math.round(chosen.proratedTotal / Math.max(1, request.days)),
      estimated_extra_needed_clp: extraNeeded,
      affordable_days_estimate: affordableDays,
      leftover_summary: leftoverSummary,
    },
    nutrition_daily_avg: chosen.dailyAvg,
    shopping_cart: chosen.cart,
    meal_plan: chosen.days,
    explanations,
    available_swaps_by_occasion: availableSwaps,
  };
}
