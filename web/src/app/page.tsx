import Link from "next/link";
import { Suspense } from "react";
import {
  addCategoryJob,
  getHomeShellData,
  getNutritionRanking,
  getProteinBenchmarks,
  type RankingSort,
} from "./actions";
import TablePagination from "@/components/TablePagination";
import AppIcon from "@/components/AppIcon";
import Fluent3DIcon, { getCategoryFluentIcon } from "@/components/Fluent3DIcon";
import SupermarketIcon, { SupermarketBadge } from "@/components/SupermarketIcon";
import RankingSkeleton from "@/components/RankingSkeleton";
import { DEFAULT_PAGE_SIZE, parsePaginationParams } from "@/lib/pagination";
import {
  computeRealFoodEquivalence,
  formatCLP,
  formatClpPerGram,
  formatFreshness,
  formatNumberCL,
  formatPercentDrop,
  getEfficiencyTone,
  getPriceBand,
  type ProteinBenchmark,
} from "@/lib/protein-format";

export const dynamic = "force-dynamic";

const VALID_SORTS: RankingSort[] = [
  "clp_per_g",
  "protein_per_100_kcal",
  "discount_vs_median",
  "price_per_serving",
  "protein_per_serving",
  "serving_size_desc",
  "protein_per_100",
  "price_per_100",
  "savings_clp_desc",
  "protein_diff_desc",
];

export default async function HomePage({
  searchParams,
}: {
  searchParams: Promise<{
    category?: string;
    supermarket?: string;
    q?: string;
    nutrition?: string;
    comparable?: string;
    mismatch?: string;
    deficit?: string;
    hideFakeFit?: string;
    deals?: string;
    delisted?: string;
    winner?: string;
    group?: string;
    sort?: string;
    dir?: string;
    page?: string;
    limit?: string;
  }>;
}) {
  const sp = await searchParams;
  const category = sp.category || "all";
  const supermarket = sp.supermarket || "all";
  const search = sp.q || "";
  const onlyWithNutrition = sp.nutrition === "1";
  const onlyComparable = sp.comparable === "1";
  const onlyNutritionMismatch = sp.mismatch === "1";
  const calorieDeficit = sp.deficit === "1";
  const hideFakeFit = sp.hideFakeFit === "1";
  const onlyRealDeals = sp.deals === "1";
  const includeDelisted = sp.delisted === "1";
  const winner = sp.winner === "lider" || sp.winner === "jumbo" ? sp.winner : "all";
  const groupByEan = sp.group === "1";
  const { page: requestedPage, pageSize: requestedLimit } = parsePaginationParams(sp, DEFAULT_PAGE_SIZE);

  const sort: RankingSort = VALID_SORTS.includes(sp.sort as RankingSort)
    ? (sp.sort as RankingSort)
    : onlyRealDeals
    ? "discount_vs_median"
    : calorieDeficit
    ? "protein_per_100_kcal"
    : "clp_per_g";

  const defaultDir: Record<RankingSort, "asc" | "desc"> = {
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
  const dir: "asc" | "desc" =
    sp.dir === "asc" || sp.dir === "desc" ? sp.dir : defaultDir[sort];

  const buildHref = (overrides: Record<string, string | null | undefined>) => {
    const qs = new URLSearchParams();
    const state: Record<string, string | null> = {
      category: category !== "all" ? category : null,
      supermarket: supermarket !== "all" ? supermarket : null,
      q: search || null,
      nutrition: onlyWithNutrition ? "1" : null,
      comparable: onlyComparable ? "1" : null,
      mismatch: onlyNutritionMismatch ? "1" : null,
      deficit: calorieDeficit ? "1" : null,
      hideFakeFit: hideFakeFit ? "1" : null,
      deals: onlyRealDeals ? "1" : null,
      delisted: includeDelisted ? "1" : null,
      winner: winner !== "all" ? winner : null,
      group: groupByEan ? "1" : null,
      sort: sort !== "clp_per_g" ? sort : null,
      limit: requestedLimit !== DEFAULT_PAGE_SIZE ? String(requestedLimit) : null,
    };
    for (const [k, v] of Object.entries(overrides)) {
      state[k] = v ?? null;
    }
    for (const [k, v] of Object.entries(state)) {
      if (v) qs.set(k, v);
    }
    const queryStr = qs.toString();
    return queryStr ? `/?${queryStr}` : "/";
  };

  const shellData = await getHomeShellData();

  const uniqueCategories = shellData.categories;
  const isBestPriceMode = !calorieDeficit && !onlyRealDeals && sort === "clp_per_g";
  const isProteinPerServingMode = !calorieDeficit && !onlyRealDeals && sort === "protein_per_serving";
  const suspenseKey = JSON.stringify({
    category,
    supermarket,
    search,
    onlyWithNutrition,
    onlyComparable,
    onlyNutritionMismatch,
    calorieDeficit,
    hideFakeFit,
    onlyRealDeals,
    includeDelisted,
    winner,
    groupByEan,
    sort,
    dir,
    requestedPage,
    requestedLimit,
  });

  return (
    <div className="space-y-6">
      {/* Screen title + Search bar */}
      <section className="space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-[24px] font-bold leading-[30px] text-[#1F1C17]">
              Indicadores de Nutrición y Economía
            </h1>
            <p className="mt-1 text-sm text-[#6E675D]">
              Analiza supermercados chilenos por costo real por gramo de proteína, eficiencia calórica, reduflación y calidad proteica.
            </p>
          </div>
          <div className="tabular-nums text-xs font-medium text-[#6E675D]">
            {shellData.ocrDone.toLocaleString("es-CL")} productos con tabla nutricional
          </div>
        </div>

        <form method="GET" className="flex items-center gap-2 sm:gap-3">
          {category !== "all" && <input type="hidden" name="category" value={category} />}
          {supermarket !== "all" && <input type="hidden" name="supermarket" value={supermarket} />}
          {calorieDeficit && <input type="hidden" name="deficit" value="1" />}
          {onlyRealDeals && <input type="hidden" name="deals" value="1" />}
          {hideFakeFit && <input type="hidden" name="hideFakeFit" value="1" />}
          {includeDelisted && <input type="hidden" name="delisted" value="1" />}
          <div className="relative min-w-0 flex-1">
            <AppIcon
              name="search"
              className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-[20px] text-[#6E675D] sm:left-4"
            />
            <input
              type="text"
              name="q"
              defaultValue={search}
              placeholder="Busca leche proteica, pollo, barritas…"
              className="h-11 w-full rounded-full bg-[#F5F1EA] pl-10 pr-3 text-[14px] text-[#1F1C17] placeholder:text-[#6E675D] focus:outline-2 focus:outline-[#FFB800] sm:h-12 sm:pl-11 sm:pr-4 sm:text-[15px]"
            />
          </div>
          <button
            type="submit"
            className="clay-yellow inline-flex h-11 shrink-0 items-center gap-1.5 rounded-full px-4 text-[13px] font-semibold text-[#1F1C17] sm:h-12 sm:gap-2 sm:px-5"
          >
            <AppIcon name="search" className="text-[19px] sm:text-[20px]" />
            <span>Buscar</span>
          </button>
        </form>

        {/* Category chips */}
        <div className="no-scrollbar -mx-3.5 flex items-center gap-2 overflow-x-auto px-3.5 pb-1 sm:mx-0 sm:px-0">
          <Link
            href={buildHref({ category: null, deficit: null, deals: null, sort: "clp_per_g" })}
            prefetch={false}
            className={`inline-flex min-h-[40px] shrink-0 items-center gap-1.5 rounded-full px-4 text-[13px] font-semibold ${
              category === "all" && isBestPriceMode
                ? "clay-yellow text-[#1F1C17]"
                : "border border-[#E8E2D8] bg-[#FFFFFF] text-[#6E675D] hover:text-[#1F1C17]"
            }`}
          >
            <Fluent3DIcon name="trophy" size={18} priority />
            <span>Mejor $/g</span>
          </Link>
          {uniqueCategories.map((c) => {
            const active = category === c.slug;
            return (
              <Link
                key={c.slug}
                href={buildHref({ category: c.slug })}
                prefetch={false}
                className={`inline-flex min-h-[40px] shrink-0 items-center gap-1.5 rounded-full px-4 text-[13px] font-semibold ${
                  active
                    ? "clay-yellow text-[#1F1C17]"
                    : "border border-[#E8E2D8] bg-[#FFFFFF] text-[#6E675D] hover:text-[#1F1C17]"
                }`}
              >
                <Fluent3DIcon name={getCategoryFluentIcon(c.slug)} size={18} priority />
                <span>{c.name}</span>
              </Link>
            );
          })}
        </div>
      </section>

      {/* 4 Filter Tiles (Claymorphism Squircles) + Secondary Controls */}
      <section className="space-y-3">
        <div className="grid grid-cols-2 gap-2 sm:max-w-2xl sm:grid-cols-4 sm:gap-3">
          <Link
            href={buildHref({ deficit: null, deals: null, sort: "clp_per_g" })}
            prefetch={false}
            className="group flex flex-col items-start gap-1.5 rounded-[18px] border border-[#E8E2D8] bg-[#FFFFFF] p-2.5 elevation-l1 sm:gap-2 sm:rounded-[20px] sm:p-3"
          >
            <span
              className={`clay-yellow inline-flex h-11 w-11 items-center justify-center rounded-[16px] sm:h-14 sm:w-14 sm:rounded-[20px] ${
                isBestPriceMode ? "ring-2 ring-[#1F1C17] ring-offset-2" : ""
              }`}
            >
              <AppIcon name="bolt" filled className="text-[20px] text-[#1F1C17] sm:text-[24px]" />
            </span>
            <div className="min-w-0">
              <div className="text-[12px] font-semibold leading-tight text-[#1F1C17] sm:text-[13px]">Mejor $/g</div>
              <div className="mt-0.5 text-[11px] font-medium leading-tight text-[#6E675D] sm:text-[12px]">Más proteína/peso</div>
            </div>
          </Link>

          <Link
            href={buildHref({
              deficit: null,
              deals: null,
              sort: isProteinPerServingMode ? "clp_per_g" : "protein_per_serving",
            })}
            prefetch={false}
            className="group flex flex-col items-start gap-1.5 rounded-[18px] border border-[#E8E2D8] bg-[#FFFFFF] p-2.5 elevation-l1 sm:gap-2 sm:rounded-[20px] sm:p-3"
          >
            <span
              className={`clay-yellow inline-flex h-11 w-11 items-center justify-center rounded-[16px] sm:h-14 sm:w-14 sm:rounded-[20px] ${
                isProteinPerServingMode ? "ring-2 ring-[#1F1C17] ring-offset-2" : ""
              }`}
            >
              <AppIcon name="fitness_center" filled className="text-[20px] text-[#1F1C17] sm:text-[24px]" />
            </span>
            <div className="min-w-0">
              <div className="text-[12px] font-semibold leading-tight text-[#1F1C17] sm:text-[13px]">
                Más prot. / porción
              </div>
              <div className="mt-0.5 text-[11px] font-medium leading-tight text-[#6E675D] sm:text-[12px]">
                Porción más alta
              </div>
            </div>
          </Link>

          <Link
            href={buildHref({
              deficit: calorieDeficit ? null : "1",
              sort: calorieDeficit ? "clp_per_g" : "protein_per_100_kcal",
            })}
            prefetch={false}
            className="group flex flex-col items-start gap-1.5 rounded-[18px] border border-[#E8E2D8] bg-[#FFFFFF] p-2.5 elevation-l1 sm:gap-2 sm:rounded-[20px] sm:p-3"
          >
            <span
              className={`clay-green inline-flex h-11 w-11 items-center justify-center rounded-[16px] sm:h-14 sm:w-14 sm:rounded-[20px] ${
                calorieDeficit ? "ring-2 ring-[#1F1C17] ring-offset-2" : ""
              }`}
            >
              <AppIcon name="local_fire_department" filled className="text-[20px] text-[#1F1C17] sm:text-[24px]" />
            </span>
            <div className="min-w-0">
              <div className="text-[12px] font-semibold leading-tight text-[#1F1C17] sm:text-[13px]">Déficit</div>
              <div className="mt-0.5 text-[11px] font-medium leading-tight text-[#6E675D] sm:text-[12px]">≥ 10 g / 100 kcal</div>
            </div>
          </Link>

          <Link
            href={buildHref({
              deals: onlyRealDeals ? null : "1",
              sort: onlyRealDeals ? "clp_per_g" : "discount_vs_median",
            })}
            prefetch={false}
            className="group flex flex-col items-start gap-1.5 rounded-[18px] border border-[#E8E2D8] bg-[#FFFFFF] p-2.5 elevation-l1 sm:gap-2 sm:rounded-[20px] sm:p-3"
          >
            <span
              className={`clay-green inline-flex h-11 w-11 items-center justify-center rounded-[16px] sm:h-14 sm:w-14 sm:rounded-[20px] ${
                onlyRealDeals ? "ring-2 ring-[#1F1C17] ring-offset-2" : ""
              }`}
            >
              <AppIcon name="trending_down" filled className="text-[20px] text-[#1F1C17] sm:text-[24px]" />
            </span>
            <div className="min-w-0">
              <div className="text-[12px] font-semibold leading-tight text-[#1F1C17] sm:text-[13px]">Bajas reales</div>
              <div className="mt-0.5 text-[11px] font-medium leading-tight text-[#6E675D] sm:text-[12px]">vs. 60 días</div>
            </div>
          </Link>
        </div>

        {/* Fine-grained filter pills */}
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-[20px] border border-[#E8E2D8] bg-[#F5F1EA] p-3">
          <div className="flex flex-wrap items-center gap-2">
            <Link
              href={buildHref({ hideFakeFit: hideFakeFit ? null : "1" })}
              prefetch={false}
              className={`inline-flex min-h-[36px] items-center gap-1.5 rounded-full px-3.5 text-[13px] font-semibold ${
                hideFakeFit
                  ? "bg-[#E6F7EC] text-[#146C35] ring-1 ring-[#146C35]/30"
                  : "bg-[#FFFFFF] text-[#6E675D] hover:text-[#1F1C17]"
              }`}
            >
              <AppIcon name="verified" className="text-[18px]" />
              <span>Ocultar Falso Fit</span>
            </Link>

            <Link
              href={buildHref({ nutrition: onlyWithNutrition ? null : "1" })}
              prefetch={false}
              className={`inline-flex min-h-[36px] items-center gap-1.5 rounded-full px-3.5 text-[13px] font-semibold ${
                onlyWithNutrition
                  ? "bg-[#FFF1C2] text-[#1F1C17]"
                  : "bg-[#FFFFFF] text-[#6E675D] hover:text-[#1F1C17]"
              }`}
            >
              <span>Solo con tabla nutricional</span>
            </Link>

            <Link
              href={buildHref({ supermarket: supermarket === "lider" ? null : "lider" })}
              prefetch={false}
              className={`inline-flex min-h-[36px] items-center gap-1.5 rounded-full px-3.5 text-[13px] font-semibold ${
                supermarket === "lider"
                  ? "bg-[#FFF1C2] text-[#1F1C17]"
                  : "bg-[#FFFFFF] text-[#6E675D] hover:text-[#1F1C17]"
              }`}
            >
              <SupermarketIcon nameOrSlug="lider" size={14} />
              <span>Líder</span>
            </Link>

            <Link
              href={buildHref({ supermarket: supermarket === "jumbo" ? null : "jumbo" })}
              prefetch={false}
              className={`inline-flex min-h-[36px] items-center gap-1.5 rounded-full px-3.5 text-[13px] font-semibold ${
                supermarket === "jumbo"
                  ? "bg-[#FFF1C2] text-[#1F1C17]"
                  : "bg-[#FFFFFF] text-[#6E675D] hover:text-[#1F1C17]"
              }`}
            >
              <SupermarketIcon nameOrSlug="jumbo" size={14} />
              <span>Jumbo</span>
            </Link>

            <Link
              href={buildHref({ group: groupByEan ? null : "1" })}
              prefetch={false}
              className={`inline-flex min-h-[36px] items-center rounded-full px-3.5 text-[13px] font-semibold ${
                groupByEan
                  ? "bg-[#FFF1C2] text-[#1F1C17]"
                  : "bg-[#FFFFFF] text-[#6E675D] hover:text-[#1F1C17]"
              }`}
            >
              Agrupar por EAN
            </Link>

            <Link
              href={buildHref({ delisted: includeDelisted ? null : "1" })}
              prefetch={false}
              className={`inline-flex min-h-[36px] items-center rounded-full px-3.5 text-[13px] font-semibold ${
                includeDelisted
                  ? "bg-[#FDECEA] text-[#B42318]"
                  : "bg-[#FFFFFF] text-[#6E675D] hover:text-[#1F1C17]"
              }`}
            >
              Mostrar caídos
            </Link>
          </div>

          <form action={addCategoryJob} className="flex w-full items-center gap-2 sm:w-auto">
            <input type="hidden" name="supermarket" value="all" />
            <input
              type="text"
              name="query"
              placeholder="Encolar búsqueda…"
              required
              className="h-9 min-w-0 flex-1 rounded-full border border-[#E8E2D8] bg-[#FFFFFF] px-3 text-xs text-[#1F1C17] placeholder:text-[#6E675D] sm:w-40 sm:flex-none"
            />
            <button
              type="submit"
              className="inline-flex h-9 shrink-0 items-center rounded-full border border-[#E8E2D8] bg-[#FFFFFF] px-3 text-xs font-semibold text-[#7A5200] hover:bg-[#FFF1C2]"
            >
              + Agregar
            </button>
          </form>
        </div>
      </section>

      <Suspense key={suspenseKey} fallback={<RankingSkeleton />}>
        <RankingResults
          category={category}
          supermarket={supermarket}
          search={search}
          onlyWithNutrition={onlyWithNutrition}
          onlyComparable={onlyComparable}
          onlyNutritionMismatch={onlyNutritionMismatch}
          calorieDeficit={calorieDeficit}
          hideFakeFit={hideFakeFit}
          onlyRealDeals={onlyRealDeals}
          includeDelisted={includeDelisted}
          winner={winner}
          groupByEan={groupByEan}
          sort={sort}
          dir={dir}
          requestedPage={requestedPage}
          requestedLimit={requestedLimit}
        />
      </Suspense>
    </div>
  );
}

async function RankingResults({
  category,
  supermarket,
  search,
  onlyWithNutrition,
  onlyComparable,
  onlyNutritionMismatch,
  calorieDeficit,
  hideFakeFit,
  onlyRealDeals,
  includeDelisted,
  winner,
  groupByEan,
  sort,
  dir,
  requestedPage,
  requestedLimit,
}: {
  category: string;
  supermarket: string;
  search: string;
  onlyWithNutrition: boolean;
  onlyComparable: boolean;
  onlyNutritionMismatch: boolean;
  calorieDeficit: boolean;
  hideFakeFit: boolean;
  onlyRealDeals: boolean;
  includeDelisted: boolean;
  winner: "all" | "lider" | "jumbo";
  groupByEan: boolean;
  sort: RankingSort;
  dir: "asc" | "desc";
  requestedPage: number;
  requestedLimit: number;
}) {
  const [rankingData, benchmarks] = await Promise.all([
    getNutritionRanking({
      category,
      supermarket,
      search,
      onlyWithNutrition,
      comparable: onlyComparable,
      nutritionMismatch: onlyNutritionMismatch,
      calorieDeficit,
      hideFakeFit,
      onlyRealDeals,
      includeDelisted,
      winner,
      groupByEan,
      sort,
      dir,
      limit: requestedLimit,
      page: requestedPage,
    }),
    getProteinBenchmarks(),
  ]);

  const { rows: products, total, page, pageSize, totalPages } = rankingData;
  const eggBenchmark =
    (benchmarks as ProteinBenchmark[]).find((b) => b.slug === "egg") ??
    ({
      slug: "egg",
      label: "Huevos",
      unit_label: "huevo",
      protein_g_per_unit: 6,
      unit_price_clp: 240,
      clp_per_gram_protein: 40,
      source: "fallback",
    } as ProteinBenchmark);

  return (
    <>
      {/* Section Title */}
      <div className="flex items-baseline justify-between gap-2">
        <h2 className="text-[18px] font-bold leading-[24px] text-[#1F1C17]">
          Comparativa de hoy
        </h2>
        <span className="tabular-nums text-xs font-medium text-[#6E675D]">
          {total.toLocaleString("es-CL")} productos
        </span>
      </div>

      {/* Product Cards Grid */}
      {products.length === 0 ? (
        <section className="elevation-l1 rounded-[28px] border border-[#E8E2D8] bg-[#FFF8E7] p-8 text-center">
          <div className="mx-auto mb-3 inline-flex h-16 w-16 items-center justify-center rounded-full bg-[#FFF1C2]">
            <Fluent3DIcon name={onlyRealDeals ? "trophy" : "search"} size={40} />
          </div>
          <p className="text-[16px] font-semibold text-[#1F1C17]">
            {onlyRealDeals
              ? "Hoy no hay bajas reales en tus productos."
              : search
              ? `No encontramos «${search}».`
              : "Aún no hay productos para este filtro."}
          </p>
          <p className="mt-1 text-sm text-[#6E675D]">
            {onlyRealDeals
              ? "Te avisaremos cuando un precio baje de su promedio de 60 días."
              : "Prueba con otro nombre o ajusta los filtros activos."}
          </p>
          <div className="mt-4">
            <Link
              href="/"
              className="clay-yellow inline-flex min-h-[44px] items-center rounded-full px-5 text-[13px] font-semibold text-[#1F1C17]"
            >
              Ver todo el catálogo
            </Link>
          </div>
        </section>
      ) : (
        <section className="grid gap-3 md:grid-cols-2">
          {products.map((p: any, idx: number) => {
            const globalIdx = (page - 1) * pageSize + idx;
            const isCategoryWinner =
              p.clp_per_gram_protein !== null &&
              p.cat_min_clp !== null &&
              Number(p.clp_per_gram_protein) <= Number(p.cat_min_clp) + 0.05;
            const useClayFleje = globalIdx === 0 || isCategoryWinner;
            const priceBand = getPriceBand(p.clp_per_gram_protein, p.cat_p25, p.cat_p75);
            const effTone = getEfficiencyTone(p.protein_per_100_kcal);
            const freshness = formatFreshness(p.price_updated_at || p.last_seen_at);
            const equiv = computeRealFoodEquivalence(
              p.price_current,
              p.total_protein_g_package,
              eggBenchmark
            );
            const flags: Array<{ code: string; severity: string; label: string }> = Array.isArray(
              p.protein_quality_flags
            )
              ? p.protein_quality_flags
              : [];
            const primaryFlag = flags.find((f) => f.severity === "high") || flags[0];
            const isDelisted = p.catalog_status === "delisted";
            const podiumEmoji =
              globalIdx === 0 ? "🥇" : globalIdx === 1 ? "🥈" : globalIdx === 2 ? "🥉" : null;

            return (
              <article
                key={p.id}
                className={`elevation-l1 flex flex-col justify-between gap-3 rounded-[20px] border p-4 ${
                  isDelisted
                    ? "border-[#E8E2D8] bg-[#F5F1EA]/70 opacity-80"
                    : globalIdx === 0
                    ? "border-[#FFB800] bg-[#FFF8E7]/50"
                    : "border-[#E8E2D8] bg-[#FFFFFF]"
                }`}
              >
                {/* Row 1: Podium + Store chip + Price + Freshness + Fleje KPI */}
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-1.5 sm:gap-2">
                      {podiumEmoji && (
                        <span
                          aria-label={`Top ${globalIdx + 1}`}
                          className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-bold ${
                            globalIdx === 0
                              ? "bg-[#FFF1C2] text-[#7A5200]"
                              : "bg-[#F5F1EA] text-[#1F1C17]"
                          }`}
                        >
                          <span aria-hidden="true">{podiumEmoji}</span>
                          <span className="tabular-nums">#{globalIdx + 1}</span>
                        </span>
                      )}
                      <SupermarketBadge nameOrSlug={p.supermarket_name} size={13} />
                      <span className="tabular-nums text-[15px] font-semibold text-[#1F1C17] sm:text-[16px]">
                        {formatCLP(p.price_current)}
                      </span>
                      {priceBand && (
                        <span
                          className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                            priceBand.tone === "green"
                              ? "bg-[#E6F7EC] text-[#146C35]"
                              : priceBand.tone === "red"
                              ? "bg-[#FDECEA] text-[#B42318]"
                              : "bg-[#F5F1EA] text-[#6E675D]"
                          }`}
                        >
                          {priceBand.label}
                        </span>
                      )}
                      {isDelisted && (
                        <span className="rounded-full bg-[#FDECEA] px-2 py-0.5 text-[11px] font-semibold text-[#B42318]">
                          No disponible
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-1 text-xs font-medium text-[#6E675D]">
                      <AppIcon name="schedule" className="text-[14px]" />
                      <span>{freshness.label}</span>
                    </div>
                  </div>

                  {p.clp_per_gram_protein !== null ? (
                    <div
                      className={`shrink-0 rounded-full px-3 py-1 sm:px-3.5 sm:py-1.5 ${
                        useClayFleje ? "clay-yellow" : "bg-[#FFF1C2] text-[#1F1C17]"
                      }`}
                    >
                      <span className="tabular-nums text-[16px] font-extrabold text-[#1F1C17] sm:text-[18px]">
                        {formatClpPerGram(p.clp_per_gram_protein)}
                      </span>
                      <span className="ml-0.5 text-[11px] font-semibold text-[#1F1C17] sm:text-xs">/g prot</span>
                    </div>
                  ) : (
                    <span className="shrink-0 rounded-full bg-[#F5F1EA] px-2.5 py-1 text-[11px] font-medium text-[#6E675D] sm:px-3 sm:text-xs">
                      Sin tabla
                    </span>
                  )}
                </div>

                {/* Row 2: 56x56 photo + Name + Size */}
                <div className="flex items-center gap-3">
                  {p.image_url ? (
                    <img
                      src={p.image_url}
                      alt={p.name}
                      width={56}
                      height={56}
                      loading={idx < 4 ? "eager" : "lazy"}
                      decoding="async"
                      className="h-14 w-14 shrink-0 rounded-[12px] border border-[#E8E2D8] bg-[#FFFFFF] object-contain p-1"
                    />
                  ) : (
                    <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-[12px] border border-[#E8E2D8] bg-[#FFF8E7]">
                      <Fluent3DIcon name={getCategoryFluentIcon(p.category_slug)} size={36} />
                    </div>
                  )}
                  <div className="min-w-0 flex-1">
                    <Link
                      href={`/products/${p.id}`}
                      prefetch={false}
                      className="line-clamp-2 text-[16px] font-semibold leading-[22px] text-[#1F1C17] hover:text-[#7A5200]"
                    >
                      {p.name}
                    </Link>
                    <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs font-medium text-[#6E675D]">
                      {p.brand && <span>{p.brand}</span>}
                      {p.edible_content_status === "doubtful" ? (
                        <span className="inline-flex items-center gap-0.5 rounded-full bg-[#FFF1C2] px-2 py-0.5 text-[11px] font-semibold text-[#7A5200]">
                          Dudoso
                        </span>
                      ) : p.effective_net_content ? (
                        <span className="tabular-nums">
                          {formatNumberCL(p.effective_net_content, 0)} {p.base_unit || "g"}
                          {p.edible_content_status === "adjusted"
                            ? p.edible_content_source === "drained_weight"
                              ? " dren."
                              : " comest."
                            : ""}
                        </span>
                      ) : null}
                    </div>
                  </div>
                </div>

                {/* Row 3: 3-Column Tabular Metric Grid */}
                <div className="grid grid-cols-3 gap-1.5 rounded-[12px] bg-[#F5F1EA]/70 p-2 sm:gap-2 sm:p-2.5">
                  <div className="min-w-0">
                    {sort === "protein_per_serving" ? (
                      <>
                        <div className="truncate text-[11px] font-medium text-[#7A5200] sm:text-xs">Prot. / porción</div>
                        <div className="tabular-nums text-xs font-bold text-[#1F1C17] sm:text-sm">
                          {p.protein_g_per_serving !== null
                            ? `${formatNumberCL(p.protein_g_per_serving, 1)} g`
                            : "—"}
                          {p.serving_size_value ? (
                            <span className="ml-1 text-[11px] font-medium text-[#6E675D]">
                              ({formatNumberCL(p.serving_size_value, 0)} {p.serving_size_unit || "g"})
                            </span>
                          ) : null}
                        </div>
                      </>
                    ) : (
                      <>
                        <div className="truncate text-[11px] font-medium text-[#6E675D] sm:text-xs">Prot. envase</div>
                        <div className="tabular-nums text-xs font-semibold text-[#1F1C17] sm:text-sm">
                          {p.total_protein_g_package !== null
                            ? `${formatNumberCL(p.total_protein_g_package, 1)} g`
                            : "—"}
                        </div>
                      </>
                    )}
                  </div>
                  <div className="min-w-0">
                    <div className="truncate text-[11px] font-medium text-[#6E675D] sm:text-xs">Energía / 100</div>
                    <div className="tabular-nums text-xs font-semibold text-[#1F1C17] sm:text-sm">
                      {p.energy_kcal_per_100 !== null
                        ? `${formatNumberCL(p.energy_kcal_per_100, 0)} kcal`
                        : "—"}
                    </div>
                  </div>
                  <div className="min-w-0">
                    <div className="truncate text-[11px] font-medium text-[#6E675D] sm:text-xs">Eficiencia</div>
                    <div
                      className={`tabular-nums text-xs font-semibold leading-tight sm:text-sm ${
                        effTone === "green"
                          ? "text-[#146C35]"
                          : effTone === "red"
                          ? "text-[#B42318]"
                          : effTone === "ink"
                          ? "text-[#1F1C17]"
                          : "text-[#6E675D]"
                      }`}
                    >
                      {p.protein_per_100_kcal !== null
                        ? `${formatNumberCL(p.protein_per_100_kcal, 1)} g / 100 kcal`
                        : "—"}
                    </div>
                  </div>
                </div>

                {/* Row 4: Conditional Warning / Positive Strip */}
                {p.is_fake_fit && primaryFlag ? (
                  <div className="flex items-center gap-2 rounded-[12px] bg-[#FDECEA] px-3 py-2 text-[13px] font-semibold text-[#B42318]">
                    <AppIcon name="warning" className="text-[18px]" />
                    <span>Falso Fit: {primaryFlag.label}</span>
                  </div>
                ) : p.is_inflated_discount ? (
                  <div className="flex items-center gap-2 rounded-[12px] bg-[#FDECEA] px-3 py-2 text-[13px] font-semibold text-[#B42318]">
                    <AppIcon name="warning" className="text-[18px]" />
                    <span>Descuento inflado respecto a los últimos 60 días</span>
                  </div>
                ) : p.is_real_deal && p.discount_vs_median_pct ? (
                  <div className="flex items-center gap-2 rounded-[12px] bg-[#E6F7EC] px-3 py-2 text-[13px] font-semibold text-[#146C35]">
                    <AppIcon name="trending_down" className="text-[18px]" />
                    <span>
                      Baja real {formatPercentDrop(p.discount_vs_median_pct)} vs. promedio 60 días
                    </span>
                  </div>
                ) : null}

                {/* Row 5: Real-food equivalence footer + Comparar CTA */}
                <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                  <div className="flex min-w-0 flex-1 items-center gap-1.5 text-[12px] font-medium text-[#6E675D] sm:text-[13px]">
                    <Fluent3DIcon name="egg" size={18} />
                    <span className="tabular-nums truncate">
                      {equiv ? equiv.summaryText : "Sin equivalencia disponible"}
                    </span>
                  </div>
                  <Link
                    href={`/products/${p.id}`}
                    prefetch={false}
                    className="clay-yellow inline-flex min-h-[38px] shrink-0 items-center rounded-full px-4 text-[13px] font-semibold text-[#1F1C17] sm:min-h-[40px]"
                  >
                    Comparar
                  </Link>
                </div>
              </article>
            );
          })}
        </section>
      )}

      <Suspense fallback={null}>
        <TablePagination
          total={total}
          page={page}
          pageSize={pageSize}
          totalPages={totalPages}
          itemLabel="productos"
        />
      </Suspense>
    </>
  );
}
