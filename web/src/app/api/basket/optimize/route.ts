import { NextRequest, NextResponse } from "next/server";
import { fetchCandidatesAndTemplates } from "@/lib/basket-db";
import { optimizeBasket } from "@/lib/basket-optimizer";
import type { BasketRequest, ClinicalCondition, VarietyLevel } from "@/lib/basket-types";

export const dynamic = "force-dynamic";

function sanitizeRequest(raw: Record<string, unknown>): BasketRequest {
  const budgetRaw = raw.budget_clp;
  const budget_clp =
    budgetRaw === null || budgetRaw === undefined || budgetRaw === ""
      ? null
      : Math.max(1000, Math.round(Number(budgetRaw)));

  const days = Math.min(14, Math.max(1, Math.round(Number(raw.days ?? 7))));

  const supermarkets = Array.isArray(raw.supermarkets)
    ? raw.supermarkets.map(String).filter((s) => s === "lider" || s === "jumbo")
    : ["lider", "jumbo"];

  const dt = (raw.daily_targets as Record<string, unknown>) ?? {};
  const calories_min = Math.min(4000, Math.max(1000, Math.round(Number(dt.calories_min ?? 1700))));
  const calories_max = Math.min(4500, Math.max(calories_min + 100, Math.round(Number(dt.calories_max ?? 2100))));
  const protein_min_g = Math.min(250, Math.max(40, Math.round(Number(dt.protein_min_g ?? 100))));

  const conditions: ClinicalCondition[] = Array.isArray(raw.conditions)
    ? (raw.conditions.filter((c) => c === "hypertension") as ClinicalCondition[])
    : [];

  const exclude_allergens = Array.isArray(raw.exclude_allergens)
    ? raw.exclude_allergens.map(String)
    : [];
  const exclude_ingredients = Array.isArray(raw.exclude_ingredients)
    ? raw.exclude_ingredients.map(String)
    : [];
  const prefer_ingredients = Array.isArray(raw.prefer_ingredients)
    ? raw.prefer_ingredients.map(String)
    : [];

  const variety_level: VarietyLevel =
    raw.variety_level === "variado" ? "variado" : "economico";

  const template_overrides: Record<string, string> = {};
  if (raw.template_overrides && typeof raw.template_overrides === "object") {
    for (const [k, v] of Object.entries(raw.template_overrides as Record<string, unknown>)) {
      if (typeof v === "string" && /^\d+:(desayuno|colacion|almuerzo|once_cena)$/.test(k)) {
        template_overrides[k] = v;
      }
    }
  }

  return {
    budget_clp: Number.isFinite(budget_clp as number) ? budget_clp : null,
    days,
    supermarkets: supermarkets.length > 0 ? supermarkets : ["lider", "jumbo"],
    daily_targets: { calories_min, calories_max, protein_min_g },
    conditions,
    exclude_allergens,
    exclude_ingredients,
    prefer_ingredients,
    variety_level,
    template_overrides,
  };
}

export async function POST(req: NextRequest) {
  try {
    const body = (await req.json()) as Record<string, unknown>;
    const request = sanitizeRequest(body);
    const { candidates, templates } = await fetchCandidatesAndTemplates(request);
    const result = optimizeBasket(request, candidates, templates);
    return NextResponse.json(result);
  } catch (err) {
    console.error("[POST /api/basket/optimize] error:", err);
    return NextResponse.json(
      { error: "Error al calcular la canasta optimizada." },
      { status: 500 },
    );
  }
}
