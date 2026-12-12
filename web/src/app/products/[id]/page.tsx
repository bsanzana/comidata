import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import AppIcon from "@/components/AppIcon";
import Fluent3DIcon, { getCategoryFluentIcon } from "@/components/Fluent3DIcon";
import SupermarketIcon, { SupermarketBadge } from "@/components/SupermarketIcon";
import { ActionSubmitButton } from "@/components/ActionSubmitButton";
import PriceHistoryChart from "@/components/PriceHistoryChart";
import {
  getProductDetail,
  requeueOcr,
  requeueProductDetail,
  retryProductImages,
} from "@/app/actions";
import {
  computeRealFoodEquivalence,
  formatCLP,
  formatClpPerGram,
  formatFreshness,
  formatNumberCL,
  formatPercentDrop,
  getEfficiencyTone,
  type ProteinBenchmark,
} from "@/lib/protein-format";

export const dynamic = "force-dynamic";

export async function generateMetadata({
  params,
}: {
  params: Promise<{ id: string }>;
}): Promise<Metadata> {
  const { id } = await params;
  const productId = Number(id);
  if (!Number.isFinite(productId)) {
    return { title: "Producto no encontrado" };
  }
  const data = await getProductDetail(productId);
  if (!data?.product) {
    return { title: "Producto no encontrado" };
  }
  const p = data.product;
  const clpPerG =
    p.clp_per_gram_protein !== null ? `${formatClpPerGram(p.clp_per_gram_protein)}/g prot` : null;
  const priceText = p.price_current ? formatCLP(p.price_current) : null;
  const parts = [p.name, p.supermarket_name, priceText, clpPerG].filter(Boolean);
  const description = `Análisis nutricional y económico de ${p.name}${
    p.brand ? ` (${p.brand})` : ""
  } en ${p.supermarket_name || "supermercados de Chile"}: ${
    clpPerG ? `costo real ${clpPerG}, ` : ""
  }eficiencia calórica, historial de precios 60 días y calidad proteica.`;

  return {
    title: parts.slice(0, 3).join(" · "),
    description,
    openGraph: {
      title: `${p.name} — Comidata`,
      description,
      images: p.image_url ? [{ url: p.image_url, alt: p.name }] : undefined,
    },
  };
}

const NUTRIENT_ROWS = [
  { key: "energy_kcal", label: "Energía", unit: "kcal", tol: 10 },
  { key: "protein_g", label: "Proteínas", unit: "g", tol: 0.5, highlight: true },
  { key: "total_fat_g", label: "Grasas totales", unit: "g", tol: 0.5 },
  { key: "saturated_fat_g", label: "Grasas saturadas", unit: "g", tol: 0.5 },
  { key: "carbs_g", label: "Carbohidratos", unit: "g", tol: 1.0 },
  { key: "sugars_g", label: "Azúcares", unit: "g", tol: 1.0 },
  { key: "sodium_mg", label: "Sodio", unit: "mg", tol: 15 },
] as const;

export default async function ProductDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  const productId = Number(id);
  if (!Number.isFinite(productId)) notFound();

  const data = await getProductDetail(productId);
  if (!data) notFound();

  const {
    product,
    images,
    priceHistory,
    priceStats60d,
    specHistory,
    productAlerts,
    benchmarks,
    exactComparisons,
    candidateComparisons,
  } = data;

  const allStores = [product, ...exactComparisons].sort((a: any, b: any) =>
    String(a.supermarket_name || "").localeCompare(String(b.supermarket_name || ""))
  );

  const validPrices = allStores
    .map((s: any) => Number(s.price_current))
    .filter((v: number) => Number.isFinite(v) && v > 0);
  const minPrice = validPrices.length > 1 ? Math.min(...validPrices) : null;

  const benchList = (benchmarks || []) as ProteinBenchmark[];
  const eggBench = benchList.find((b) => b.slug === "egg") ?? {
    slug: "egg",
    label: "Huevos",
    unit_label: "huevo",
    protein_g_per_unit: 6,
    unit_price_clp: 240,
    clp_per_gram_protein: 40,
    source: "fallback",
  };
  const chickenBench = benchList.find((b) => b.slug === "chicken_breast") ?? {
    slug: "chicken_breast",
    label: "Pechuga de pollo",
    unit_label: "100 g de pechuga",
    protein_g_per_unit: 23,
    unit_price_clp: 650,
    clp_per_gram_protein: 28.26,
    source: "fallback",
  };

  const eggEquiv = computeRealFoodEquivalence(
    product.price_current,
    product.total_protein_g_package,
    eggBench
  );
  const chickenEquiv = computeRealFoodEquivalence(
    product.price_current,
    product.total_protein_g_package,
    chickenBench
  );
  const effTone = getEfficiencyTone(product.protein_per_100_kcal);
  const freshness = formatFreshness(product.price_updated_at || product.last_seen_at);
  const qualityFlags: Array<{ code: string; severity: string; label: string; detail?: string }> =
    Array.isArray(product.protein_quality_flags) ? product.protein_quality_flags : [];

  return (
    <div className="space-y-6">
      {/* Top breadcrumb */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Link
          href="/"
          prefetch={false}
          className="inline-flex items-center gap-1 text-sm font-semibold text-[#7A5200] hover:underline"
        >
          <AppIcon name="arrow_back" className="text-[18px]" />
          <span>Volver a comparar</span>
        </Link>
        <div className="flex items-center gap-2">
          {product.catalog_status === "delisted" ? (
            <span className="rounded-full bg-[#FDECEA] px-3 py-1 text-xs font-semibold text-[#B42318]">
              No disponible en supermercado
            </span>
          ) : product.catalog_status === "missing_from_listing" ? (
            <span className="rounded-full bg-[#FFF1C2] px-3 py-1 text-xs font-semibold text-[#7A5200]">
              No visto en último barrido
            </span>
          ) : (
            <span className="rounded-full bg-[#E6F7EC] px-3 py-1 text-xs font-semibold text-[#146C35]">
              Activo en catálogo
            </span>
          )}
          {product.ean && (
            <span className="tabular-nums rounded-full bg-[#F5F1EA] px-3 py-1 text-xs font-medium text-[#6E675D]">
              EAN {product.ean}
            </span>
          )}
        </div>
      </div>

      {/* Product Header Card */}
      <section className="elevation-l1 rounded-[24px] border border-[#E8E2D8] bg-[#FFF8E7] p-4 sm:rounded-[28px] sm:p-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between sm:gap-5">
          <div className="flex items-start gap-3 sm:gap-4">
            {product.image_url ? (
              <img
                src={product.image_url}
                alt={product.name}
                width={96}
                height={96}
                loading="eager"
                fetchPriority="high"
                decoding="async"
                className="h-20 w-20 shrink-0 rounded-[12px] border border-[#E8E2D8] bg-[#FFFFFF] object-contain p-1.5 sm:h-24 sm:w-24 sm:p-2"
              />
            ) : (
              <div className="flex h-20 w-20 shrink-0 items-center justify-center rounded-[12px] border border-[#E8E2D8] bg-[#FFFFFF] p-1.5 sm:h-24 sm:w-24 sm:p-2">
                <Fluent3DIcon name={getCategoryFluentIcon(product.category_slug)} size={64} priority />
              </div>
            )}
            <div className="min-w-0">
              <h1 className="text-[20px] font-bold leading-[26px] text-[#1F1C17] sm:text-[24px] sm:leading-[30px]">
                {product.name}
              </h1>
              <div className="mt-1.5 flex flex-wrap items-center gap-2 text-sm text-[#6E675D]">
                <span>{product.brand || "Sin marca"}</span>
                {product.edible_content_status === "doubtful" ? (
                  <span className="inline-flex items-center gap-1 rounded-full bg-[#FFF1C2] px-2.5 py-0.5 text-xs font-semibold text-[#7A5200]">
                    <AppIcon name="warning" className="text-[14px]" />
                    <span>Contenido comestible dudoso</span>
                  </span>
                ) : product.effective_net_content ? (
                  <>
                    <span className="tabular-nums rounded-full bg-[#FFFFFF] px-2.5 py-0.5 text-xs font-medium text-[#1F1C17]">
                      {formatNumberCL(product.effective_net_content, 0)} {product.base_unit || "g"}
                      {product.edible_content_status === "adjusted"
                        ? product.edible_content_source === "drained_weight"
                          ? " drenados"
                          : " comestibles"
                        : ""}
                    </span>
                    {product.edible_content_status === "adjusted" &&
                      product.net_content_value &&
                      Number(product.net_content_value) !== Number(product.effective_net_content) && (
                        <span className="tabular-nums rounded-full bg-[#F5F1EA] px-2.5 py-0.5 text-xs font-medium text-[#6E675D]">
                          de {formatNumberCL(product.net_content_value, 0)} {product.net_content_unit || "g"} bruto
                          {product.edible_yield_ratio
                            ? ` (${Math.round(Number(product.edible_yield_ratio) * 100)}%)`
                            : ""}
                        </span>
                      )}
                  </>
                ) : null}
                <span className="inline-flex items-center gap-1 text-xs font-medium text-[#6E675D]">
                  <AppIcon name="schedule" className="text-[15px]" />
                  <span>{freshness.label}</span>
                </span>
              </div>
            </div>
          </div>

          {product.clp_per_gram_protein !== null && (
            <div className="clay-yellow inline-flex shrink-0 items-baseline gap-1 self-start rounded-full px-5 py-2.5">
              <span className="tabular-nums text-[32px] font-extrabold leading-[36px] text-[#1F1C17]">
                {formatClpPerGram(product.clp_per_gram_protein)}
              </span>
              <span className="text-[13px] font-semibold text-[#1F1C17]">/g prot</span>
            </div>
          )}
        </div>

        {/* Edible Content Adjustment / Doubtful Banner */}
        {product.edible_content_status === "doubtful" && (
          <div className="mt-4 flex items-start gap-2.5 rounded-[12px] border border-[#F5D26B] bg-[#FFF4CC] p-3.5 text-sm text-[#614100]">
            <AppIcon name="warning" className="mt-0.5 text-[18px] text-[#9A6700]" />
            <div>
              <div className="font-semibold">
                Contenido comestible dudoso — excluido del ranking $/g proteína
              </div>
              <p className="mt-0.5 text-xs text-[#7A5200]">
                {product.edible_yield_reason ||
                  "No es posible determinar el peso comestible real con los datos declarados por el supermercado."}
              </p>
            </div>
          </div>
        )}
        {product.edible_content_status === "adjusted" && product.edible_yield_reason && (
          <div className="mt-4 flex items-start gap-2 rounded-[12px] border border-[#E8E2D8] bg-[#FFFFFF]/80 px-3.5 py-2.5 text-xs text-[#575148]">
            <AppIcon name="info" className="mt-0.5 text-[16px] text-[#7A5200]" />
            <span>
              <strong className="font-semibold text-[#1F1C17]">Cálculo por porción comestible declarada:</strong>{" "}
              {product.edible_yield_reason}.
            </span>
          </div>
        )}

        {/* Real-Food Equivalence Banner */}
        {eggEquiv && (
          <div className="mt-5 flex flex-col gap-2 rounded-[12px] bg-[#FFFFFF] p-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-start gap-2.5">
              <Fluent3DIcon name="egg" size={24} className="mt-0.5" />
              <div className="text-[15px] text-[#1F1C17]">
                Este envase cuesta{" "}
                <strong className="tabular-nums font-semibold">{formatCLP(product.price_current)}</strong>{" "}
                por{" "}
                <strong className="tabular-nums font-semibold">
                  {formatNumberCL(product.total_protein_g_package, 1)} g de proteína
                </strong>
                :{" "}
                <strong className="font-semibold">{eggEquiv.summaryText}</strong>
                {chickenEquiv ? ` o ${chickenEquiv.summaryText.replace("Equivale a ", "")}` : ""}.
              </div>
            </div>
            {eggEquiv.priceRatio > 0 && (
              <span
                className={`tabular-nums shrink-0 rounded-full px-3 py-1 text-xs font-semibold ${
                  eggEquiv.priceRatio <= 1.2
                    ? "bg-[#E6F7EC] text-[#146C35]"
                    : eggEquiv.priceRatio >= 2.2
                    ? "bg-[#FDECEA] text-[#B42318]"
                    : "bg-[#F5F1EA] text-[#1F1C17]"
                }`}
              >
                {formatNumberCL(eggEquiv.priceRatio, 1)}x vs. huevos
              </span>
            )}
          </div>
        )}
      </section>

      {/* Caloric Efficiency + Falso Fit / Quality */}
      <section className="grid gap-4 md:grid-cols-2">
        {/* Caloric Efficiency */}
        <div className="elevation-l1 rounded-[20px] border border-[#E8E2D8] bg-[#FFFFFF] p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-[18px] font-bold text-[#1F1C17]">Eficiencia calórica</h2>
            {product.protein_per_100_kcal !== null && (
              <span
                className={`rounded-full px-3 py-1 text-xs font-semibold ${
                  effTone === "green"
                    ? "bg-[#E6F7EC] text-[#146C35]"
                    : effTone === "red"
                    ? "bg-[#FDECEA] text-[#B42318]"
                    : "bg-[#F5F1EA] text-[#1F1C17]"
                }`}
              >
                {effTone === "green"
                  ? "Óptima para déficit"
                  : effTone === "red"
                  ? "Baja eficiencia"
                  : "Equilibrada"}
              </span>
            )}
          </div>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            <div className="rounded-[12px] bg-[#F5F1EA] p-3">
              <div className="text-xs font-medium text-[#6E675D]">g prot / 100 kcal</div>
              <div
                className={`tabular-nums mt-1 text-base font-bold sm:text-lg ${
                  effTone === "green"
                    ? "text-[#146C35]"
                    : effTone === "red"
                    ? "text-[#B42318]"
                    : "text-[#1F1C17]"
                }`}
              >
                {product.protein_per_100_kcal !== null
                  ? `${formatNumberCL(product.protein_per_100_kcal, 1)} g`
                  : "—"}
              </div>
            </div>
            <div className="rounded-[12px] bg-[#F5F1EA] p-3">
              <div className="text-xs font-medium text-[#6E675D]">% kcal proteína</div>
              <div className="tabular-nums mt-1 text-base font-bold text-[#1F1C17] sm:text-lg">
                {product.protein_kcal_pct !== null
                  ? `${formatNumberCL(product.protein_kcal_pct, 0)} %`
                  : "—"}
              </div>
            </div>
            <div className="col-span-2 rounded-[12px] bg-[#F5F1EA] p-3 sm:col-span-1">
              <div className="text-xs font-medium text-[#6E675D]">kcal para 20 g prot</div>
              <div className="tabular-nums mt-1 text-base font-bold text-[#1F1C17] sm:text-lg">
                {product.kcal_for_20g_protein !== null
                  ? `${formatNumberCL(product.kcal_for_20g_protein, 0)} kcal`
                  : "—"}
              </div>
            </div>
          </div>
        </div>

        {/* Protein Quality & Falso Fit */}
        <div className="elevation-l1 rounded-[20px] border border-[#E8E2D8] bg-[#FFFFFF] p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-[18px] font-bold text-[#1F1C17]">Calidad proteica</h2>
            {product.is_fake_fit ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-[#FDECEA] px-3 py-1 text-xs font-semibold text-[#B42318]">
                <AppIcon name="warning" className="text-[16px]" />
                <span>Falso Fit</span>
              </span>
            ) : product.protein_quality_tier === "high" ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-[#E6F7EC] px-3 py-1 text-xs font-semibold text-[#146C35]">
                <AppIcon name="verified" className="text-[16px]" />
                <span>Proteína completa</span>
              </span>
            ) : (
              <span className="rounded-full bg-[#F5F1EA] px-3 py-1 text-xs font-medium text-[#6E675D]">
                {product.protein_quality_tier === "medium" ? "Calidad media" : "Sin ingredientes"}
              </span>
            )}
          </div>

          {qualityFlags.length > 0 && (
            <ul className="space-y-1.5">
              {qualityFlags.map((flag, idx) => (
                <li
                  key={`${flag.code}-${idx}`}
                  className={`rounded-[12px] px-3 py-2 text-xs ${
                    flag.severity === "high"
                      ? "bg-[#FDECEA] text-[#B42318]"
                      : "bg-[#FFF1C2] text-[#7A5200]"
                  }`}
                >
                  <div className="font-semibold">
                    {product.is_fake_fit ? `Falso Fit: ${flag.label}` : flag.label}
                  </div>
                  {flag.detail && <div className="mt-0.5 opacity-90">{flag.detail}</div>}
                </li>
              ))}
            </ul>
          )}

          <div>
            <div className="text-xs font-semibold text-[#6E675D]">Ingredientes</div>
            <p className="mt-1 text-xs leading-relaxed text-[#1F1C17]">
              {product.ingredients || "El supermercado no informa lista de ingredientes en la ficha."}
            </p>
          </div>
        </div>
      </section>

      {/* Store Comparison Cards */}
      <section className={`grid gap-4 ${allStores.length > 1 ? "md:grid-cols-2" : "md:grid-cols-1"}`}>
        {allStores.map((s: any) => {
          const storeId = Number(s.id);
          const isBestPrice = minPrice !== null && Number(s.price_current) === minPrice;
          return (
            <div
              key={s.id}
              className={`elevation-l1 rounded-[20px] border p-5 space-y-4 ${
                isBestPrice
                  ? "border-[#FFB800] bg-[#FFF8E7]/50"
                  : "border-[#E8E2D8] bg-[#FFFFFF]"
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <SupermarketBadge nameOrSlug={s.supermarket_name} size={14} />
                  <span className="tabular-nums text-xs text-[#6E675D]">SKU {s.sku}</span>
                </div>
                {isBestPrice && (
                  <span className="rounded-full bg-[#E6F7EC] px-2.5 py-0.5 text-xs font-semibold text-[#146C35]">
                    Mejor precio
                  </span>
                )}
              </div>

              <div className="flex flex-wrap items-baseline gap-3">
                <span className="tabular-nums text-3xl font-extrabold text-[#1F1C17]">
                  {formatCLP(s.price_current)}
                </span>
                {s.clp_per_gram_protein !== null && (
                  <span className="tabular-nums rounded-full bg-[#FFF1C2] px-3 py-1 text-sm font-bold text-[#1F1C17]">
                    {formatClpPerGram(s.clp_per_gram_protein)}/g prot
                  </span>
                )}
              </div>

              <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-3">
                <div className="rounded-[12px] bg-[#F5F1EA] p-2.5">
                  <div className="text-[#6E675D]">Base 100 {s.base_unit || "g"}</div>
                  <div className="tabular-nums mt-1 font-semibold text-[#1F1C17]">
                    {s.protein_g_per_100 !== null ? `${formatNumberCL(s.protein_g_per_100, 1)} g` : "—"}
                  </div>
                  <div className="tabular-nums text-[#6E675D]">
                    {s.price_per_100 !== null ? `${formatCLP(s.price_per_100)} / 100` : "—"}
                  </div>
                </div>
                <div className="rounded-[12px] bg-[#F5F1EA] p-2.5">
                  <div className="text-[#6E675D]">Por porción</div>
                  <div className="tabular-nums mt-1 font-semibold text-[#1F1C17]">
                    {s.protein_g_per_serving !== null
                      ? `${formatNumberCL(s.protein_g_per_serving, 1)} g`
                      : "—"}
                  </div>
                  <div className="tabular-nums text-[#6E675D]">
                    {s.price_per_serving !== null ? `${formatCLP(s.price_per_serving)} / porc.` : "—"}
                  </div>
                </div>
                <div className="col-span-2 rounded-[12px] bg-[#FFF1C2] p-2.5 sm:col-span-1">
                  <div className="text-[#7A5200]">Meta 20 g prot</div>
                  <div className="tabular-nums mt-1 font-semibold text-[#1F1C17]">
                    {s.cost_per_20g_protein !== null ? formatCLP(s.cost_per_20g_protein) : "—"}
                  </div>
                  <div className="tabular-nums text-[#7A5200]">
                    {s.servings_for_20g_protein !== null
                      ? `~${formatNumberCL(s.servings_for_20g_protein, 1)} porc.`
                      : "—"}
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#E8E2D8] pt-3 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  {s.url && (
                    <form
                      action={async () => {
                        "use server";
                        await requeueProductDetail(storeId);
                      }}
                    >
                      <ActionSubmitButton
                        label={s.scrape_status === "pending_details" ? "En cola" : "Actualizar ficha"}
                        pendingLabel="Encolando…"
                        className="rounded-full border border-[#E8E2D8] bg-[#F5F1EA] px-3 py-1 text-xs font-semibold text-[#1F1C17] hover:bg-[#FFF1C2]"
                      />
                    </form>
                  )}
                  <form
                    action={async () => {
                      "use server";
                      await requeueOcr(storeId);
                    }}
                  >
                    <ActionSubmitButton
                      label={s.ocr_status === "pending" ? "OCR pendiente" : "Re-analizar tabla"}
                      pendingLabel="Encolando…"
                      className="rounded-full border border-[#E8E2D8] bg-[#F5F1EA] px-3 py-1 text-xs font-semibold text-[#1F1C17] hover:bg-[#FFF1C2]"
                    />
                  </form>
                  {s.ocr_status === "images_unavailable" && (
                    <form
                      action={async () => {
                        "use server";
                        await retryProductImages(storeId);
                      }}
                    >
                      <button
                        type="submit"
                        className="rounded-full border border-[#E8E2D8] bg-[#F5F1EA] px-3 py-1 text-xs font-semibold text-[#1F1C17]"
                      >
                        Reintentar fotos
                      </button>
                    </form>
                  )}
                </div>

                {s.url && (
                  <a
                    href={s.url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1.5 font-semibold text-[#7A5200] hover:underline"
                  >
                    <SupermarketIcon nameOrSlug={s.supermarket_name} size={14} />
                    <span>Ver en {s.supermarket_name}</span>
                    <AppIcon name="open_in_new" className="text-[16px]" />
                  </a>
                )}
              </div>
            </div>
          );
        })}
      </section>

      {/* Price History (90d Chart + 60d Stats) */}
      <section className="elevation-l1 rounded-[20px] border border-[#E8E2D8] bg-[#FFFFFF] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-[18px] font-bold text-[#1F1C17]">
            Historial de precios ({product.supermarket_name})
          </h2>
          {priceStats60d?.is_real_deal && priceStats60d.discount_vs_median_pct ? (
            <span className="inline-flex items-center gap-1 rounded-full bg-[#E6F7EC] px-3 py-1 text-xs font-semibold text-[#146C35]">
              <AppIcon name="trending_down" className="text-[16px]" />
              <span>Baja real {formatPercentDrop(priceStats60d.discount_vs_median_pct)}</span>
            </span>
          ) : priceStats60d?.is_inflated_discount ? (
            <span className="inline-flex items-center gap-1 rounded-full bg-[#FDECEA] px-3 py-1 text-xs font-semibold text-[#B42318]">
              <AppIcon name="warning" className="text-[16px]" />
              <span>Descuento inflado</span>
            </span>
          ) : null}
        </div>

        <PriceHistoryChart history={priceHistory} stats={priceStats60d} />
      </section>

      {/* Shrinkflation / Spec History & Alerts */}
      {(specHistory.length > 1 || productAlerts.length > 0) && (
        <section className="grid gap-4 md:grid-cols-2">
          {specHistory.length > 1 && (
            <div className="elevation-l1 rounded-[20px] border border-[#E8E2D8] bg-[#FFFFFF] p-5 space-y-3">
              <h2 className="text-[18px] font-bold text-[#1F1C17]">
                Historial de envase y fórmula
              </h2>
              <ul className="space-y-2 text-xs">
                {specHistory.map((h: any) => (
                  <li
                    key={h.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-[12px] bg-[#F5F1EA] px-3 py-2"
                  >
                    <span className="text-[#6E675D]">
                      {new Date(h.recorded_at).toLocaleDateString("es-CL")}
                    </span>
                    <span className="tabular-nums font-semibold text-[#1F1C17]">
                      {h.net_content_value
                        ? `${formatNumberCL(h.net_content_value, 0)} ${h.net_content_unit || "g"}`
                        : "Sin peso"}{" "}
                      ·{" "}
                      {h.protein_g_per_100 !== null
                        ? `${formatNumberCL(h.protein_g_per_100, 1)} g prot/100`
                        : "Sin prot."}{" "}
                      · {formatCLP(h.price_current)}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {productAlerts.length > 0 && (
            <div className="elevation-l1 rounded-[20px] border border-[#E8E2D8] bg-[#FFFFFF] p-5 space-y-3">
              <h2 className="text-[18px] font-bold text-[#1F1C17]">Alertas recientes</h2>
              <ul className="space-y-2 text-xs">
                {productAlerts.map((a: any) => {
                  const isPositive = a.alert_type === "real_deal" || a.alert_type === "all_time_low_60d";
                  return (
                    <li
                      key={a.id}
                      className={`rounded-[12px] px-3 py-2 ${
                        isPositive
                          ? "bg-[#E6F7EC] text-[#146C35]"
                          : "bg-[#FDECEA] text-[#B42318]"
                      }`}
                    >
                      <div className="font-semibold">{a.title}</div>
                      <div className="mt-0.5 text-[11px] opacity-80">
                        {new Date(a.created_at).toLocaleString("es-CL")}
                      </div>
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </section>
      )}

      {/* Comparative Nutrition Table */}
      <section className="elevation-l1 rounded-[20px] border border-[#E8E2D8] bg-[#FFFFFF] p-5">
        <h2 className="mb-3 text-[18px] font-bold text-[#1F1C17]">
          Tabla nutricional ({allStores.map((s: any) => s.supermarket_name).join(" vs. ")})
        </h2>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[340px] text-left text-xs sm:text-sm">
            <thead className="border-b border-[#E8E2D8] text-xs font-semibold text-[#6E675D]">
              <tr>
                <th className="sticky left-0 z-10 bg-[#FFFFFF] py-2 pr-3">Nutriente</th>
                {allStores.map((s: any) => (
                  <th key={s.id} className="whitespace-nowrap px-2.5 py-2 sm:px-3">
                    <span className="inline-flex items-center gap-1.5">
                      <SupermarketIcon nameOrSlug={s.supermarket_name} size={14} />
                      <span>{s.supermarket_name} (100 {s.base_unit || "g"} / porción)</span>
                    </span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E8E2D8]">
              {NUTRIENT_ROWS.map((row) => {
                const k100 = `${row.key}_per_100`;
                const ksrv = `${row.key}_per_serving`;
                return (
                  <tr key={row.key}>
                    <td className="sticky left-0 z-10 bg-[#FFFFFF] py-2.5 pr-3 font-medium text-[#1F1C17]">{row.label}</td>
                    {allStores.map((s: any) => (
                      <td
                        key={s.id}
                        className={`tabular-nums whitespace-nowrap px-2.5 py-2.5 sm:px-3 ${
                          "highlight" in row && row.highlight
                            ? "font-bold text-[#146C35]"
                            : "text-[#1F1C17]"
                        }`}
                      >
                        {s[k100] ?? "—"} {row.unit}{" "}
                        <span className="text-xs font-normal text-[#6E675D]">
                          ({s[ksrv] ?? "—"} {row.unit})
                        </span>
                      </td>
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      {/* Product Gallery */}
      {images.length > 0 && (
        <section className="elevation-l1 rounded-[20px] border border-[#E8E2D8] bg-[#FFFFFF] p-5">
          <h2 className="mb-3 text-[18px] font-bold text-[#1F1C17]">
            Imágenes del producto
          </h2>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-4">
            {images.map((img: any) => (
              <div
                key={img.id}
                className={`rounded-[12px] border p-2 ${
                  img.is_nutrition_table
                    ? "border-[#22C55E] bg-[#E6F7EC]/40"
                    : "border-[#E8E2D8] bg-[#F5F1EA]/40"
                }`}
              >
                <img
                  src={img.local_path ? `/api/images/${img.local_path}` : img.source_url}
                  alt={`Imagen ${img.position}`}
                  loading="lazy"
                  decoding="async"
                  className="h-28 w-full rounded-[12px] bg-[#FFFFFF] object-contain p-1 sm:h-36"
                />
                <div className="mt-1.5 flex items-center justify-between text-xs text-[#6E675D]">
                  <span>Foto #{img.position}</span>
                  {img.is_nutrition_table && (
                    <span className="rounded-full bg-[#E6F7EC] px-2 py-0.5 text-[11px] font-semibold text-[#146C35]">
                      Tabla nutricional
                    </span>
                  )}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {candidateComparisons.length > 0 && (
        <section className="elevation-l1 rounded-[20px] border border-[#E8E2D8] bg-[#FFFFFF] p-5">
          <h2 className="mb-3 text-[18px] font-bold text-[#1F1C17]">
            Coincidencias sugeridas en otro supermercado
          </h2>
          <ul className="divide-y divide-[#E8E2D8] text-sm">
            {candidateComparisons.map((c: any) => (
              <li key={c.id} className="flex items-center justify-between py-2">
                <Link href={`/products/${c.id}`} prefetch={false} className="inline-flex items-center gap-1.5 font-medium text-[#1F1C17] hover:text-[#7A5200]">
                  <SupermarketIcon nameOrSlug={c.supermarket_name} size={14} />
                  <span>{c.supermarket_name}: {c.name}</span>
                </Link>
                <span className="tabular-nums font-semibold text-[#1F1C17]">
                  {formatCLP(c.price_current)}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
