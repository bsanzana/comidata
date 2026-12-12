export interface ProteinBenchmark {
  slug: string;
  label: string;
  unit_label: string;
  protein_g_per_unit: number;
  unit_price_clp: number;
  clp_per_gram_protein: number;
  source: string;
}

export interface RealFoodEquivalence {
  units: number;
  equivalentCostClp: number;
  priceRatio: number;
  summaryText: string;
}

export function formatCLP(value: number | string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  const num = Number(value);
  if (!Number.isFinite(num)) return "—";
  return `$${Math.round(num).toLocaleString("es-CL")}`;
}

export function formatClpPerGram(value: number | string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  const num = Number(value);
  if (!Number.isFinite(num)) return "—";
  const rounded = num >= 100 ? Math.round(num) : Math.round(num * 10) / 10;
  return `$${rounded.toLocaleString("es-CL", { maximumFractionDigits: num >= 100 ? 0 : 1 })}`;
}

export function formatNumberCL(value: number | string | null | undefined, maxDecimals = 1): string {
  if (value === null || value === undefined || value === "") return "—";
  const num = Number(value);
  if (!Number.isFinite(num)) return "—";
  return num.toLocaleString("es-CL", { minimumFractionDigits: 0, maximumFractionDigits: maxDecimals });
}

export function formatPercentDrop(pct: number | string | null | undefined): string {
  if (pct === null || pct === undefined || pct === "") return "";
  const num = Math.abs(Math.round(Number(pct)));
  if (!Number.isFinite(num) || num <= 0) return "";
  return `−${num} %`;
}

export function formatFreshness(dateInput: string | Date | null | undefined): {
  label: string;
  isStale: boolean;
} {
  if (!dateInput) {
    return { label: "Sin fecha de precio", isStale: true };
  }
  const dt = dateInput instanceof Date ? dateInput : new Date(dateInput);
  if (Number.isNaN(dt.getTime())) {
    return { label: "Sin fecha de precio", isStale: true };
  }
  const diffMs = Date.now() - dt.getTime();
  const diffHours = Math.max(0, diffMs / 3_600_000);
  if (diffHours < 24) {
    return { label: "Precio de hoy", isStale: false };
  }
  const days = Math.floor(diffHours / 24);
  if (days === 1) {
    return { label: "Precio de hace 1 día", isStale: false };
  }
  return {
    label: `Precio de hace ${days} días`,
    isStale: days >= 3,
  };
}

export function getEfficiencyTone(
  proteinPer100Kcal: number | string | null | undefined
): "green" | "ink" | "red" | "muted" {
  if (proteinPer100Kcal === null || proteinPer100Kcal === undefined || proteinPer100Kcal === "") {
    return "muted";
  }
  const val = Number(proteinPer100Kcal);
  if (!Number.isFinite(val)) return "muted";
  if (val >= 10) return "green";
  if (val >= 5) return "ink";
  return "red";
}

export function computeRealFoodEquivalence(
  priceClp: number | string | null | undefined,
  proteinGrams: number | string | null | undefined,
  benchmark: ProteinBenchmark | null | undefined
): RealFoodEquivalence | null {
  const price = Number(priceClp);
  const prot = Number(proteinGrams);
  if (!Number.isFinite(price) || price <= 0 || !Number.isFinite(prot) || prot <= 0) return null;

  const protPerUnit = Number(benchmark?.protein_g_per_unit || 6);
  const unitPrice = Number(benchmark?.unit_price_clp || 240);
  if (protPerUnit <= 0 || unitPrice <= 0) return null;

  const rawUnits = prot / protPerUnit;
  const units = Math.round(rawUnits * 10) / 10;
  const equivalentCostClp = Math.round(rawUnits * unitPrice);
  const priceRatio = equivalentCostClp > 0 ? Math.round((price / equivalentCostClp) * 10) / 10 : 0;

  const slug = benchmark?.slug || "egg";
  let unitText: string;
  if (slug === "egg") {
    unitText = `${formatNumberCL(units, 1)} ${units === 1 ? "huevo" : "huevos"}`;
  } else if (slug === "chicken_breast") {
    const grams = Math.round(rawUnits * 100);
    unitText = `${grams.toLocaleString("es-CL")} g de pechuga`;
  } else {
    unitText = `${formatNumberCL(units, 1)} ${benchmark?.unit_label || "un."}`;
  }

  return {
    units,
    equivalentCostClp,
    priceRatio,
    summaryText: `Equivale a ${unitText} (${formatCLP(equivalentCostClp)})`,
  };
}

export function getPriceBand(
  clpPerGram: number | string | null | undefined,
  p25: number | string | null | undefined,
  p75: number | string | null | undefined
): { label: string; tone: "green" | "neutral" | "red" } | null {
  const val = Number(clpPerGram);
  const low = Number(p25);
  const high = Number(p75);
  if (!Number.isFinite(val) || val <= 0 || !Number.isFinite(low) || !Number.isFinite(high) || high <= low) {
    return null;
  }
  if (val <= low) return { label: "Buen precio", tone: "green" };
  if (val >= high) return { label: "Caro", tone: "red" };
  return { label: "Normal", tone: "neutral" };
}
