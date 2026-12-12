"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import AppIcon from "@/components/AppIcon";
import SupermarketIcon from "@/components/SupermarketIcon";
import {
  type BasketOptionsResponse,
  type BasketRequest,
  type BasketResponse,
  type ClinicalCondition,
  type MealOccasion,
  OCCASION_LABELS,
  type VarietyLevel,
} from "@/lib/basket-types";

interface BasketPlannerClientProps {
  initialOptions: BasketOptionsResponse;
}

const CALORIE_PRESETS = [
  { label: "Liviano (~1.700 kcal)", min: 1550, max: 1850, protein: 100 },
  { label: "Equilibrado (~2.000 kcal)", min: 1800, max: 2150, protein: 115 },
  { label: "Alto en proteína (130 g+)", min: 1950, max: 2350, protein: 130 },
] as const;

function formatCLP(amount: number): string {
  return `$${Math.round(amount).toLocaleString("es-CL")}`;
}

function getProductImageSrc(localPath: string | null, remoteUrl: string | null): string | null {
  if (localPath) {
    const clean = localPath.replace(/^\/app\/data\/images\/?/, "").replace(/^\/+/, "");
    return `/api/images/${clean}`;
  }
  return remoteUrl;
}

export default function BasketPlannerClient({ initialOptions }: BasketPlannerClientProps) {
  // Input state
  const [hypertension, setHypertension] = useState(true);
  const [caloriesMin, setCaloriesMin] = useState(1800);
  const [caloriesMax, setCaloriesMax] = useState(2150);
  const [proteinMin, setProteinMin] = useState(115);

  const [noBudgetLimit, setNoBudgetLimit] = useState(false);
  const [budgetClp, setBudgetClp] = useState("55000");
  const [days, setDays] = useState<number>(7);
  const [supermarkets, setSupermarkets] = useState<string[]>(["lider", "jumbo"]);
  const [variety, setVariety] = useState<VarietyLevel>("economico");

  const [excludeAllergens, setExcludeAllergens] = useState<string[]>([]);
  const [preferIngredients, setPreferIngredients] = useState<string[]>([]);
  const [excludeIngredients, setExcludeIngredients] = useState<string[]>([]);
  const [showPreferences, setShowPreferences] = useState(false);

  const [templateOverrides, setTemplateOverrides] = useState<Record<string, string>>({});

  // Result state
  const [hasGenerated, setHasGenerated] = useState(false);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [result, setResult] = useState<BasketResponse | null>(null);
  const [activeTab, setActiveTab] = useState<"cart" | "menu">("cart");
  const [selectedDay, setSelectedDay] = useState(1);
  const abortRef = useRef<AbortController | null>(null);

  const toggleAllergen = (key: string) => {
    setTemplateOverrides({});
    setExcludeAllergens((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key],
    );
  };

  // Tri-state ingredient chip: neutral -> prefer -> exclude -> neutral
  const cycleIngredientPreference = (key: string) => {
    setTemplateOverrides({});
    if (preferIngredients.includes(key)) {
      setPreferIngredients((p) => p.filter((k) => k !== key));
      setExcludeIngredients((e) => [...e, key]);
    } else if (excludeIngredients.includes(key)) {
      setExcludeIngredients((e) => e.filter((k) => k !== key));
    } else {
      setPreferIngredients((p) => [...p, key]);
    }
  };

  const runOptimize = useCallback(
    async (overridesArg?: Record<string, string>) => {
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      setLoading(true);
      setErrorMsg(null);
      setHasGenerated(true);
      const activeOverrides = overridesArg ?? templateOverrides;

      const conditions: ClinicalCondition[] = hypertension ? ["hypertension"] : [];
      const parsedBudget = Number(budgetClp.replace(/\D/g, ""));
      const payload: BasketRequest = {
        budget_clp: noBudgetLimit
          ? null
          : Number.isFinite(parsedBudget) && parsedBudget > 0
            ? parsedBudget
            : 50000,
        days,
        supermarkets,
        daily_targets: {
          calories_min: caloriesMin,
          calories_max: caloriesMax,
          protein_min_g: proteinMin,
        },
        conditions,
        exclude_allergens: excludeAllergens,
        exclude_ingredients: excludeIngredients,
        prefer_ingredients: preferIngredients,
        variety_level: variety,
        template_overrides: activeOverrides,
      };

      try {
        const res = await fetch("/api/basket/optimize", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
          signal: controller.signal,
        });
        if (!res.ok) {
          const body = await res.json().catch(() => ({}));
          throw new Error(body.error || "Error al calcular la canasta.");
        }
        const data = (await res.json()) as BasketResponse;
        setResult(data);
        setSelectedDay((prev) => (prev > data.meal_plan.length ? 1 : prev));
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return;
        setErrorMsg(err instanceof Error ? err.message : "Error inesperado.");
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    },
    [
      hypertension,
      budgetClp,
      noBudgetLimit,
      days,
      supermarkets,
      caloriesMin,
      caloriesMax,
      proteinMin,
      excludeAllergens,
      excludeIngredients,
      preferIngredients,
      variety,
      templateOverrides,
    ],
  );

  // Auto-recalculate live (debounced 250ms) whenever any form control changes after first generation
  useEffect(() => {
    if (!hasGenerated) return;
    const timer = setTimeout(() => {
      void runOptimize();
    }, 250);
    return () => clearTimeout(timer);
  }, [hasGenerated, runOptimize]);

  const handleSwapMeal = (dayNum: number, occasion: MealOccasion, newSlug: string) => {
    const nextOverrides = { ...templateOverrides, [`${dayNum}:${occasion}`]: newSlug };
    setTemplateOverrides(nextOverrides);
  };

  const activeDayPlan = result?.meal_plan.find((d) => d.day === selectedDay) ?? result?.meal_plan[0];

  const sodiumPct =
    result && result.nutrition_daily_avg.sodium_limit_mg
      ? Math.min(
          100,
          Math.round(
            (result.nutrition_daily_avg.sodium_mg / result.nutrition_daily_avg.sodium_limit_mg) * 100,
          ),
        )
      : 0;

  return (
    <div className="space-y-6 pb-16 sm:pb-8">
      {/* Hero */}
      <section className="elevation-l1 rounded-[28px] border border-[#E8E2D8] bg-[#FFF8E7] p-5 sm:p-7">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <div className="space-y-1.5">
            <div className="inline-flex items-center gap-1.5 rounded-full bg-[#FFF1C2] px-3 py-1 text-[12px] font-semibold text-[#7A5200]">
              <AppIcon name="nutrition" className="text-[16px]" />
              <span>Piloto nutricional · {initialOptions.templates_count} plantillas chilenas</span>
            </div>
            <h1 className="text-[24px] font-bold leading-[30px] text-[#1F1C17]">
              Canasta saludable y menú semanal
            </h1>
            <p className="max-w-2xl text-[15px] leading-[22px] text-[#6E675D]">
              Arma tu compra real con productos en stock hoy en Líder y Jumbo, cuidando tu presupuesto,
              tus calorías y los topes de sodio sin recetas absurdas.
            </p>
          </div>
        </div>
      </section>

      {/* Configuration form — 3 compact blocks */}
      <section className="elevation-l1 rounded-[20px] border border-[#E8E2D8] bg-[#FFFFFF] p-5 sm:p-6">
        <div className="grid gap-6 lg:grid-cols-2">
          {/* Block 1: Salud y metas */}
          <div className="space-y-4">
            <h2 className="text-[18px] font-bold text-[#1F1C17]">1. Salud y metas diarias</h2>

            {/* Clinical conditions */}
            <div className="space-y-2">
              <p className="text-[13px] font-semibold text-[#6E675D]">Condición de salud</p>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => setHypertension((v) => !v)}
                  className={`inline-flex min-h-[40px] items-center rounded-full px-4 py-2 text-[13px] font-semibold ${
                    hypertension
                      ? "clay-yellow text-[#1F1C17]"
                      : "bg-[#F5F1EA] text-[#6E675D] hover:bg-[#FFF1C2] hover:text-[#1F1C17]"
                  }`}
                >
                  <span>Hipertensión (&lt; 2.000 mg sodio/día)</span>
                </button>
                <span className="inline-flex min-h-[40px] items-center rounded-full bg-[#F5F1EA] px-3.5 py-2 text-[12px] font-medium text-[#6E675D] opacity-65">
                  Diabetes tipo 2 · Próximamente
                </span>
              </div>
            </div>

            {/* Calorie & protein presets */}
            <div className="space-y-2">
              <p className="text-[13px] font-semibold text-[#6E675D]">Meta diaria rápida</p>
              <div className="flex flex-wrap gap-2">
                {CALORIE_PRESETS.map((p) => {
                  const active = caloriesMin === p.min && caloriesMax === p.max && proteinMin === p.protein;
                  return (
                    <button
                      key={p.label}
                      type="button"
                      onClick={() => {
                        setCaloriesMin(p.min);
                        setCaloriesMax(p.max);
                        setProteinMin(p.protein);
                      }}
                      className={`rounded-full px-3.5 py-2 text-[13px] font-semibold ${
                        active
                          ? "clay-yellow text-[#1F1C17]"
                          : "bg-[#F5F1EA] text-[#6E675D] hover:bg-[#FFF1C2] hover:text-[#1F1C17]"
                      }`}
                    >
                      {p.label}
                    </button>
                  );
                })}
              </div>
              <div className="grid grid-cols-3 gap-2 pt-1">
                <label className="space-y-1 text-[12px] font-medium text-[#6E675D]">
                  <span>Kcal mín.</span>
                  <input
                    type="number"
                    min={1000}
                    max={4000}
                    step={50}
                    value={caloriesMin}
                    onChange={(e) => setCaloriesMin(Number(e.target.value))}
                    className="tabular-nums w-full rounded-[12px] border border-[#E8E2D8] bg-[#F5F1EA] px-3 py-2 text-[14px] font-semibold text-[#1F1C17]"
                  />
                </label>
                <label className="space-y-1 text-[12px] font-medium text-[#6E675D]">
                  <span>Kcal máx.</span>
                  <input
                    type="number"
                    min={1100}
                    max={4500}
                    step={50}
                    value={caloriesMax}
                    onChange={(e) => setCaloriesMax(Number(e.target.value))}
                    className="tabular-nums w-full rounded-[12px] border border-[#E8E2D8] bg-[#F5F1EA] px-3 py-2 text-[14px] font-semibold text-[#1F1C17]"
                  />
                </label>
                <label className="space-y-1 text-[12px] font-medium text-[#6E675D]">
                  <span>Proteína mín. (g)</span>
                  <input
                    type="number"
                    min={40}
                    max={250}
                    step={5}
                    value={proteinMin}
                    onChange={(e) => setProteinMin(Number(e.target.value))}
                    className="tabular-nums w-full rounded-[12px] border border-[#E8E2D8] bg-[#F5F1EA] px-3 py-2 text-[14px] font-semibold text-[#1F1C17]"
                  />
                </label>
              </div>
            </div>

            {/* Allergens */}
            <div className="space-y-2">
              <p className="text-[13px] font-semibold text-[#6E675D]">Alergias e intolerancias</p>
              <div className="flex flex-wrap gap-1.5">
                {initialOptions.allergens.map((a) => {
                  const selected = excludeAllergens.includes(a.key);
                  return (
                    <button
                      key={a.key}
                      type="button"
                      onClick={() => toggleAllergen(a.key)}
                      className={`rounded-full px-3 py-1.5 text-[12px] font-semibold transition-colors ${
                        selected
                          ? "clay-yellow text-[#1F1C17]"
                          : "bg-[#F5F1EA] text-[#6E675D] hover:bg-[#FFF1C2] hover:text-[#1F1C17]"
                      }`}
                    >
                      {a.label}
                    </button>
                  );
                })}
              </div>
            </div>
          </div>

          {/* Block 2: Bolsillo y horizonte */}
          <div className="space-y-4">
            <h2 className="text-[18px] font-bold text-[#1F1C17]">2. Bolsillo y horizonte</h2>

            {/* Budget */}
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <p className="text-[13px] font-semibold text-[#6E675D]">Presupuesto total (CLP)</p>
                <button
                  type="button"
                  onClick={() => setNoBudgetLimit((v) => !v)}
                  className={`rounded-full px-3 py-1 text-[12px] font-semibold ${
                    noBudgetLimit
                      ? "clay-yellow text-[#1F1C17]"
                      : "bg-[#F5F1EA] text-[#6E675D] hover:text-[#1F1C17]"
                  }`}
                >
                  {noBudgetLimit ? "Sin tope activo" : "Probar sin tope"}
                </button>
              </div>
              <input
                type="number"
                disabled={noBudgetLimit}
                min={5000}
                step={5000}
                value={budgetClp}
                onChange={(e) => setBudgetClp(e.target.value)}
                placeholder="Ej. 55000"
                className="tabular-nums w-full rounded-[12px] border border-[#E8E2D8] bg-[#F5F1EA] px-4 py-2.5 text-[16px] font-bold text-[#1F1C17] disabled:opacity-45"
              />
            </div>

            {/* Days */}
            <div className="space-y-2">
              <p className="text-[13px] font-semibold text-[#6E675D]">Período de alimentación</p>
              <div className="flex flex-wrap gap-2">
                {[3, 7, 14].map((d) => (
                  <button
                    key={d}
                    type="button"
                    onClick={() => setDays(d)}
                    className={`rounded-full px-4 py-2 text-[13px] font-semibold ${
                      days === d
                        ? "clay-yellow text-[#1F1C17]"
                        : "bg-[#F5F1EA] text-[#6E675D] hover:bg-[#FFF1C2] hover:text-[#1F1C17]"
                    }`}
                  >
                    {d} días
                  </button>
                ))}
              </div>
            </div>

            {/* Supermarkets & Variety */}
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-2">
                <p className="text-[13px] font-semibold text-[#6E675D]">Supermercado</p>
                <div className="flex flex-wrap gap-1.5">
                  {[
                    { label: "Ambos", stores: ["lider", "jumbo"] },
                    { label: "Solo Líder", stores: ["lider"] },
                    { label: "Solo Jumbo", stores: ["jumbo"] },
                  ].map((opt) => {
                    const active =
                      supermarkets.length === opt.stores.length &&
                      opt.stores.every((s) => supermarkets.includes(s));
                    return (
                      <button
                        key={opt.label}
                        type="button"
                        onClick={() => setSupermarkets(opt.stores)}
                        className={`rounded-full px-3 py-1.5 text-[12px] font-semibold ${
                          active
                            ? "clay-yellow text-[#1F1C17]"
                            : "bg-[#F5F1EA] text-[#6E675D] hover:text-[#1F1C17]"
                        }`}
                      >
                        {opt.label}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="space-y-2">
                <p className="text-[13px] font-semibold text-[#6E675D]">Estilo de menú</p>
                <div className="flex flex-wrap gap-1.5">
                  {(
                    [
                      { value: "economico", label: "Económico" },
                      { value: "variado", label: "Variado" },
                    ] as const
                  ).map((opt) => (
                    <button
                      key={opt.value}
                      type="button"
                      onClick={() => setVariety(opt.value)}
                      className={`rounded-full px-3.5 py-1.5 text-[12px] font-semibold ${
                        variety === opt.value
                          ? "clay-yellow text-[#1F1C17]"
                          : "bg-[#F5F1EA] text-[#6E675D] hover:text-[#1F1C17]"
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* Block 3: Optional Ingredient Preferences (tri-state chips) */}
        <div className="mt-5 border-t border-[#E8E2D8] pt-4">
          <button
            type="button"
            onClick={() => setShowPreferences((v) => !v)}
            className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-[#7A5200]"
          >
            <AppIcon name="info" className="text-[17px]" />
            <span>
              3. Gustos y descartes opcionales ({preferIngredients.length} favoritos ·{" "}
              {excludeIngredients.length} excluidos)
            </span>
          </button>

          {showPreferences && (
            <div className="mt-3 space-y-2">
              <p className="text-[12px] text-[#6E675D]">
                Toca un ingrediente una vez para marcarlo como favorito (amarillo), dos veces para
                excluirlo (rojo) y tres veces para volver a normal.
              </p>
              <div className="flex flex-wrap gap-1.5">
                {initialOptions.ingredients.map((ing) => {
                  const isPref = preferIngredients.includes(ing.key);
                  const isExcl = excludeIngredients.includes(ing.key);
                  return (
                    <button
                      key={ing.key}
                      type="button"
                      onClick={() => cycleIngredientPreference(ing.key)}
                      className={`rounded-full px-3 py-1.5 text-[12px] font-semibold transition-colors ${
                        isPref
                          ? "clay-yellow text-[#1F1C17]"
                          : isExcl
                            ? "bg-[#FDECEA] text-[#B42318] line-through"
                            : "bg-[#F5F1EA] text-[#6E675D] hover:text-[#1F1C17]"
                      }`}
                    >
                      {ing.label}
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </div>

        {/* Primary CTA */}
        <div className="mt-6 flex flex-wrap items-center justify-between gap-3">
          <button
            type="button"
            disabled={loading}
            onClick={() => {
              setTemplateOverrides({});
              void runOptimize({});
            }}
            className="clay-yellow inline-flex min-h-[48px] items-center gap-2 rounded-full px-6 py-3 text-[15px] font-bold text-[#1F1C17] disabled:opacity-50"
          >
            <AppIcon name={loading ? "refresh" : "shopping_cart"} className="text-[20px]" />
            <span>{loading ? "Optimizando canasta..." : "Armar mi canasta saludable"}</span>
          </button>

          {errorMsg && (
            <p className="rounded-full bg-[#FDECEA] px-4 py-2 text-[13px] font-semibold text-[#B42318]">
              {errorMsg}
            </p>
          )}
        </div>
      </section>

      {/* Results Section */}
      {result && (
        <div className={`space-y-6 transition-opacity ${loading ? "opacity-65" : "opacity-100"}`}>
          {/* Honest status banner */}
          <div
            className={`flex items-start gap-3 rounded-[20px] border p-4 text-[14px] font-medium ${
              result.status === "ok"
                ? "border-[#22C55E]/30 bg-[#E6F7EC] text-[#146C35]"
                : result.status === "tight_budget"
                  ? "border-[#E09600]/30 bg-[#FFF1C2] text-[#7A5200]"
                  : "border-[#B42318]/25 bg-[#FDECEA] text-[#B42318]"
            }`}
          >
            <AppIcon
              name={result.status === "ok" ? "task_alt" : "warning"}
              className="mt-0.5 shrink-0 text-[20px]"
            />
            <div className="space-y-1">
              <p className="font-semibold">{result.status_message}</p>
              <p className="text-[13px] opacity-90">{result.budget_summary.leftover_summary}</p>
            </div>
          </div>

          {/* 4 KPI Summary Cards */}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-[20px] border border-[#E8E2D8] bg-[#FFF8E7] p-4">
              <p className="text-[12px] font-medium text-[#6E675D]">Total en caja hoy</p>
              <p className="tabular-nums mt-1 text-[28px] font-extrabold leading-tight text-[#1F1C17]">
                {formatCLP(result.budget_summary.checkout_total_clp)}
              </p>
              <p className="tabular-nums mt-1 text-[12px] font-medium text-[#7A5200]">
                Consumo real: {formatCLP(result.budget_summary.prorated_daily_clp)} / día
              </p>
            </div>

            <div className="rounded-[20px] border border-[#E8E2D8] bg-[#FFFFFF] p-4">
              <p className="text-[12px] font-medium text-[#6E675D]">Calorías promedio / día</p>
              <p className="tabular-nums mt-1 text-[28px] font-extrabold leading-tight text-[#1F1C17]">
                {result.nutrition_daily_avg.kcal.toLocaleString("es-CL")}{" "}
                <span className="text-[14px] font-semibold text-[#6E675D]">kcal</span>
              </p>
              <p className="tabular-nums mt-1 text-[12px] text-[#6E675D]">
                Fibra: {result.nutrition_daily_avg.fiber_g} g · Azúcar: {result.nutrition_daily_avg.sugars_g} g
              </p>
            </div>

            <div className="rounded-[20px] border border-[#E8E2D8] bg-[#FFFFFF] p-4">
              <p className="text-[12px] font-medium text-[#6E675D]">Proteína promedio / día</p>
              <p className="tabular-nums mt-1 text-[28px] font-extrabold leading-tight text-[#1F1C17]">
                {result.nutrition_daily_avg.protein_g}{" "}
                <span className="text-[14px] font-semibold text-[#6E675D]">g</span>
              </p>
              <p className="tabular-nums mt-1 text-[12px] text-[#146C35]">
                Meta: {proteinMin} g / día
              </p>
            </div>

            <div className="rounded-[20px] border border-[#E8E2D8] bg-[#FFFFFF] p-4">
              <p className="text-[12px] font-medium text-[#6E675D]">Sodio promedio / día</p>
              <p className="tabular-nums mt-1 text-[28px] font-extrabold leading-tight text-[#1F1C17]">
                {Math.round(result.nutrition_daily_avg.sodium_mg).toLocaleString("es-CL")}{" "}
                <span className="text-[14px] font-semibold text-[#6E675D]">mg</span>
              </p>
              {result.nutrition_daily_avg.sodium_limit_mg && (
                <div className="mt-2 space-y-1">
                  <div className="h-2 w-full overflow-hidden rounded-full bg-[#F5F1EA]">
                    <div
                      className={`h-full rounded-full ${
                        sodiumPct <= 85 ? "bg-[#22C55E]" : sodiumPct <= 100 ? "bg-[#FFB800]" : "bg-[#B42318]"
                      }`}
                      style={{ width: `${sodiumPct}%` }}
                    />
                  </div>
                  <p className="tabular-nums text-[11px] font-medium text-[#6E675D]">
                    {sodiumPct}% del tope OMS ({result.nutrition_daily_avg.sodium_limit_mg.toLocaleString("es-CL")} mg)
                  </p>
                </div>
              )}
            </div>
          </div>

          {/* Transparency strip */}
          {result.explanations.length > 0 && (
            <div className="rounded-[16px] border border-[#E8E2D8] bg-[#F5F1EA] px-4 py-3">
              <ul className="space-y-1 text-[13px] text-[#6E675D]">
                {result.explanations.map((exp, idx) => (
                  <li key={idx} className="flex items-start gap-2">
                    <AppIcon name="verified" className="mt-0.5 shrink-0 text-[16px] text-[#146C35]" />
                    <span>{exp}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* Tabs: Cart vs Menu */}
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setActiveTab("cart")}
              className={`inline-flex min-h-[42px] items-center gap-2 rounded-full px-5 py-2 text-[14px] font-bold ${
                activeTab === "cart"
                  ? "clay-yellow text-[#1F1C17]"
                  : "bg-[#F5F1EA] text-[#6E675D] hover:text-[#1F1C17]"
              }`}
            >
              <AppIcon name="shopping_cart" className="text-[18px]" />
              <span>Carrito de compras ({result.shopping_cart.length})</span>
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("menu")}
              className={`inline-flex min-h-[42px] items-center gap-2 rounded-full px-5 py-2 text-[14px] font-bold ${
                activeTab === "menu"
                  ? "clay-yellow text-[#1F1C17]"
                  : "bg-[#F5F1EA] text-[#6E675D] hover:text-[#1F1C17]"
              }`}
            >
              <AppIcon name="nutrition" className="text-[18px]" />
              <span>Menú y recetas ({result.meal_plan.length} días)</span>
            </button>
          </div>

          {/* Tab 1: Shopping Cart */}
          {activeTab === "cart" && (
            <div className="space-y-2.5">
              {result.shopping_cart.map((item) => {
                const imgSrc = getProductImageSrc(item.local_image_path, item.image_url);
                return (
                  <div
                    key={item.product_id}
                    className="flex flex-col gap-3 rounded-[20px] border border-[#E8E2D8] bg-[#FFFFFF] p-4 sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div className="flex items-center gap-3.5">
                      <div className="h-16 w-16 shrink-0 overflow-hidden rounded-[12px] border border-[#E8E2D8] bg-[#F5F1EA]">
                        {imgSrc ? (
                          // eslint-disable-next-line @next/next/no-img-element
                          <img
                            src={imgSrc}
                            alt={item.name}
                            className="h-full w-full object-contain p-1"
                          />
                        ) : (
                          <div className="flex h-full w-full items-center justify-center text-[#6E675D]">
                            <AppIcon name="image_not_supported" className="text-[20px]" />
                          </div>
                        )}
                      </div>

                      <div className="min-w-0 space-y-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="inline-flex items-center gap-1 rounded-full bg-[#F5F1EA] px-2.5 py-0.5 text-[11px] font-semibold text-[#1F1C17]">
                            <SupermarketIcon nameOrSlug={item.supermarket_slug} size={14} />
                            <span>{item.supermarket_name}</span>
                          </span>
                          <span className="rounded-full bg-[#FFF1C2] px-2.5 py-0.5 text-[11px] font-semibold text-[#7A5200]">
                            {item.ingredient_label}
                          </span>
                          {item.is_real_deal && (
                            <span className="inline-flex items-center gap-1 rounded-full bg-[#E6F7EC] px-2.5 py-0.5 text-[11px] font-semibold text-[#146C35]">
                              <AppIcon name="trending_down" className="text-[13px]" />
                              <span>
                                Baja real
                                {item.discount_vs_median_pct
                                  ? ` −${Math.round(item.discount_vs_median_pct)} %`
                                  : ""}
                              </span>
                            </span>
                          )}
                        </div>

                        <Link
                          href={`/products/${item.product_id}`}
                          className="block text-[15px] font-semibold leading-snug text-[#1F1C17] hover:underline"
                        >
                          {item.name}
                        </Link>

                        <p className="tabular-nums text-[12px] text-[#6E675D]">
                          Usas {item.used_grams} g de {item.packages * item.package_grams} g · Sodio{" "}
                          {Math.round(item.sodium_mg_per_100)} mg/100g · Prot {item.protein_g_per_100} g/100g
                          {item.leftover_pct >= 20 ? ` · Sobra ~${item.leftover_pct}%` : ""}
                        </p>
                      </div>
                    </div>

                    <div className="flex items-center justify-between gap-4 border-t border-[#E8E2D8] pt-3 sm:flex-col sm:items-end sm:border-0 sm:pt-0">
                      <div className="text-left sm:text-right">
                        <p className="tabular-nums text-[18px] font-extrabold text-[#1F1C17]">
                          {formatCLP(item.checkout_subtotal_clp)}
                        </p>
                        <p className="tabular-nums text-[12px] font-medium text-[#6E675D]">
                          ×{item.packages} envase(s) · {formatCLP(item.unit_price_clp)} c/u
                        </p>
                      </div>
                      {item.url && (
                        <a
                          href={item.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 rounded-full bg-[#F5F1EA] px-3 py-1.5 text-[12px] font-semibold text-[#1F1C17] hover:bg-[#FFF1C2]"
                        >
                          <span>Ver tienda</span>
                          <AppIcon name="open_in_new" className="text-[14px]" />
                        </a>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {/* Tab 2: Day-by-Day Menu & Recipes */}
          {activeTab === "menu" && activeDayPlan && (
            <div className="space-y-4">
              {/* Day selector */}
              <div className="no-scrollbar flex gap-2 overflow-x-auto pb-1">
                {result.meal_plan.map((d) => (
                  <button
                    key={d.day}
                    type="button"
                    onClick={() => setSelectedDay(d.day)}
                    className={`shrink-0 rounded-full px-4 py-2 text-[13px] font-semibold ${
                      selectedDay === d.day
                        ? "clay-yellow text-[#1F1C17]"
                        : "bg-[#F5F1EA] text-[#6E675D] hover:text-[#1F1C17]"
                    }`}
                  >
                    Día {d.day}
                  </button>
                ))}
              </div>

              {/* Day nutrition strip */}
              <div className="flex flex-wrap items-center gap-3 rounded-[16px] border border-[#E8E2D8] bg-[#FFF8E7] px-4 py-3 text-[13px] font-semibold text-[#1F1C17] tabular-nums">
                <span>Día {activeDayPlan.day}:</span>
                <span>{activeDayPlan.totals.kcal} kcal</span>
                <span>· {activeDayPlan.totals.protein_g} g proteína</span>
                <span>· {activeDayPlan.totals.carbs_g} g carbos</span>
                <span className="text-[#146C35]">
                  · {Math.round(activeDayPlan.totals.sodium_mg)} mg sodio
                </span>
              </div>

              {/* 4 Meal Cards */}
              <div className="grid gap-4 md:grid-cols-2">
                {activeDayPlan.meals.map((meal) => {
                  const swapOptions = result.available_swaps_by_occasion[meal.occasion] ?? [];
                  return (
                    <div
                      key={`${activeDayPlan.day}-${meal.occasion}`}
                      className="flex flex-col justify-between rounded-[20px] border border-[#E8E2D8] bg-[#FFFFFF] p-4"
                    >
                      <div className="space-y-3">
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <span className="inline-flex items-center gap-1 rounded-full bg-[#FFF1C2] px-2.5 py-0.5 text-[11px] font-semibold text-[#7A5200]">
                              {OCCASION_LABELS[meal.occasion]}
                            </span>
                            <h3 className="mt-1 text-[16px] font-bold text-[#1F1C17]">
                              {meal.template_name}
                            </h3>
                          </div>
                          <span className="tabular-nums inline-flex shrink-0 items-center gap-1 text-[12px] font-medium text-[#6E675D]">
                            <AppIcon name="schedule" className="text-[14px]" />
                            {meal.prep_time_min} min
                          </span>
                        </div>

                        <ul className="space-y-2">
                          {meal.ingredients.map((ing, i) => (
                            <li
                              key={`${ing.product_id}-${i}`}
                              className="flex items-center justify-between gap-2 rounded-[12px] bg-[#F5F1EA] px-3 py-2 text-[13px]"
                            >
                              <div className="min-w-0">
                                <p className="truncate font-semibold text-[#1F1C17]">
                                  {ing.grams} g · {ing.ingredient_label}
                                </p>
                                <p className="truncate text-[11px] text-[#6E675D]">
                                  {ing.product_name}
                                </p>
                              </div>
                              <div className="tabular-nums shrink-0 text-right text-[11px] font-semibold text-[#6E675D]">
                                <p className="text-[#1F1C17]">{ing.kcal} kcal</p>
                                <p>
                                  {ing.protein_g} g prot · {Math.round(ing.sodium_mg)} mg Na
                                </p>
                              </div>
                            </li>
                          ))}
                        </ul>
                      </div>

                      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-[#E8E2D8] pt-3">
                        <p className="tabular-nums text-[12px] font-semibold text-[#6E675D]">
                          Total: {meal.totals.kcal} kcal · {meal.totals.protein_g} g prot ·{" "}
                          {Math.round(meal.totals.sodium_mg)} mg Na
                        </p>

                        {swapOptions.length > 1 && (
                          <label className="inline-flex items-center gap-1.5 text-[12px] font-semibold text-[#7A5200]">
                            <span>Cambiar:</span>
                            <select
                              aria-label={`Cambiar ${OCCASION_LABELS[meal.occasion]} del día ${activeDayPlan.day}`}
                              value={meal.template_slug}
                              disabled={loading}
                              onChange={(e) =>
                                handleSwapMeal(activeDayPlan.day, meal.occasion, e.target.value)
                              }
                              className="max-w-[175px] rounded-full border border-[#E8E2D8] bg-[#FFF8E7] px-2.5 py-1 text-[12px] font-semibold text-[#1F1C17]"
                            >
                              {swapOptions.map((opt) => (
                                <option key={opt.slug} value={opt.slug}>
                                  {opt.name}
                                </option>
                              ))}
                            </select>
                          </label>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
