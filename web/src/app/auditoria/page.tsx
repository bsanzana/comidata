import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { ActionSubmitButton } from "@/components/ActionSubmitButton";
import TablePagination from "@/components/TablePagination";
import SupermarketIcon, { SupermarketBadge } from "@/components/SupermarketIcon";
import { DEFAULT_PAGE_SIZE, parsePaginationParams } from "@/lib/pagination";
import {
  bulkRequeueAuditCategory,
  getQualityAuditItems,
  getQualityAuditSummary,
  reopenAuditItem,
  requeueOcr,
  requeueProductDetail,
  resolveAuditItem,
  retryProductImages,
  type AuditIssueCategory,
  type AuditTriageFilter,
} from "@/app/actions";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Auditoría de Calidad Nutricional y Datos",
  description:
    "Triage de consistencia Atwater, anomalías de precio por gramo de proteína y verificación cruzada entre supermercados chilenos.",
  robots: { index: false, follow: false },
};

interface CategoryDef {
  key: AuditIssueCategory;
  label: string;
  description: string;
  severity: "high" | "medium" | "info";
  isPair?: boolean;
  bulkAction?: {
    issueKey: "detail_invalid" | "images_unavailable" | "atwater_mismatch" | "missing_nutrition_reocr";
    label: string;
    batchLimit: number;
  };
}

const AUDIT_GROUPS: { title: string; subtitle: string; items: CategoryDef[] }[] = [
  {
    title: "1. Revisar posible inconsistencia o error OCR",
    subtitle: "Anomalías en ficha técnica que requieren triage o re-procesamiento",
    items: [
      {
        key: "atwater_mismatch",
        label: "Error calórico Atwater",
        description: "Con 3 macros presentes, 4·P + 4·C + 9·G difiere >35% de las kcal",
        severity: "high",
        bulkAction: {
          issueKey: "atwater_mismatch",
          label: "Re-encolar OCR (hasta 50)",
          batchLimit: 50,
        },
      },
      {
        key: "zero_prot_dairy",
        label: "Lácteo real con 0g proteína",
        description: "Yoghurt/leche/queso (excluyendo saborizantes/margarina/vegetales)",
        severity: "high",
      },
      {
        key: "extreme_clp_per_g",
        label: "$ / g proteína anómalo",
        description: "< $15/g o > $1.500/g en productos con >1.5g proteína/100g",
        severity: "high",
      },
      {
        key: "edible_doubtful",
        label: "Contenido comestible dudoso",
        description: "Concha/hueso/entero sin porciones declaradas, plantilla incoherente o polvo reconstituido",
        severity: "high",
      },
      {
        key: "edible_adjusted",
        label: "Ajustados por tabla / drenado",
        description: "Peso comestible corregido automáticamente desde tabla nutricional o peso drenado declarado",
        severity: "info",
      },
      {
        key: "suspect_pack_net",
        label: "Pack con peso unitario",
        description: "Título indica Pack/Multipack pero peso neto <= 250 g/ml sin multiplicador",
        severity: "high",
      },
      {
        key: "missing_base_unit",
        label: "Sin unidad base (g/ml)",
        description: "Tiene tabla nutricional pero base_unit es nulo (impide calcular $/g)",
        severity: "medium",
      },
      {
        key: "net_content_diff",
        label: "Contenido neto distinto (EAN)",
        description: "Mismo EAN con >10% diferencia de peso entre Líder y Jumbo",
        severity: "high",
        isPair: true,
      },
      {
        key: "nutrition_diff",
        label: "Diferencia nutricional (EAN)",
        description: "Mismo EAN con >0.5g proteína o >5 kcal entre Líder y Jumbo",
        severity: "medium",
        isPair: true,
      },
      {
        key: "extreme_price_ratio",
        label: "Precio extremo ≥ 2.2x (EAN)",
        description: "Mismo EAN con diferencia de precio sospechosa (pack vs unidad)",
        severity: "high",
        isPair: true,
      },
      {
        key: "serving_gt_net",
        label: "Porción > peso neto (+15%)",
        description: "Porción supera el envase por >15% y >15g (descarta shrinkflation)",
        severity: "medium",
      },
    ],
  },
  {
    title: "2. Candidatos a re-scrapeo o re-OCR",
    subtitle: "Productos recuperables reintentando ficha HTML, descarga de fotos o 2º pase OCR",
    items: [
      {
        key: "detail_invalid",
        label: "Ficha inválida (re-scrapeo)",
        description: "Productos con scrape_status = detail_invalid fuera del catálogo activo",
        severity: "medium",
        bulkAction: {
          issueKey: "detail_invalid",
          label: "Re-encolar lote de 50 a HTML",
          batchLimit: 50,
        },
      },
      {
        key: "images_unavailable",
        label: "Imágenes fallidas",
        description: "Descarga de galería fallida (ocr_status = images_unavailable)",
        severity: "high",
        bulkAction: {
          issueKey: "images_unavailable",
          label: "Reintentar todas las imágenes",
          batchLimit: 50,
        },
      },
      {
        key: "missing_nutrition_reocr",
        label: "Sin tabla pero con ≥ 2 fotos",
        description: "Tiene 2+ fotos descargadas — posible tabla no detectada en OCR",
        severity: "medium",
        bulkAction: {
          issueKey: "missing_nutrition_reocr",
          label: "Re-encolar OCR (hasta 50)",
          batchLimit: 50,
        },
      },
      {
        key: "one_sided_nutrition",
        label: "Tabla solo en 1 tienda (EAN)",
        description: "Mismo EAN donde una tienda tiene tabla nutricional y la otra no",
        severity: "info",
        isPair: true,
      },
      {
        key: "missing_price",
        label: "Sin precio vigente",
        description: "Precio nulo o <= 0 (usualmente agotado en tienda)",
        severity: "info",
      },
    ],
  },
  {
    title: "3. Irreparables o limitaciones de origen",
    subtitle: "Datos ausentes en el supermercado (sin foto de tabla, venta por unidad o SKU sin EAN)",
    items: [
      {
        key: "missing_nutrition_no_photo",
        label: "Sin tabla y solo ≤ 1 foto",
        description: "El supermercado solo publicó foto frontal — nada que hacer en OCR",
        severity: "info",
      },
      {
        key: "missing_net_content",
        label: "Sin contenido neto en título",
        description: "Huevos o venta por unidad sin g/ml en nombre (muchos usan porciones)",
        severity: "info",
      },
      {
        key: "missing_ean",
        label: "Sin código EAN",
        description: "SKUs internos sin mapeo verificado (esperado en Líder)",
        severity: "info",
      },
      {
        key: "missing_serving_size",
        label: "Sin tamaño de porción",
        description: "Tiene tabla nutricional pero el envase/OCR no declaró tamaño de porción",
        severity: "info",
      },
    ],
  },
];

const ALL_CATEGORY_KEYS = new Set<AuditIssueCategory>(
  AUDIT_GROUPS.flatMap((g) => g.items.map((i) => i.key))
);

function formatCLP(v: number | string | null | undefined) {
  if (v === null || v === undefined) return "—";
  return `$${Math.round(Number(v)).toLocaleString("es-CL")}`;
}

function severityClasses(severity: CategoryDef["severity"], active: boolean, count: number) {
  if (active) {
    return "border-[var(--yellow-500)] bg-[var(--yellow-100)] ring-2 ring-[var(--yellow-500)]";
  }
  if (count === 0) {
    return "border-[var(--sand-200)] bg-[var(--sand-100)]/60 opacity-60 hover:opacity-100";
  }
  if (severity === "high") {
    return "border-[var(--red-700)]/20 bg-[var(--red-50)]/50 hover:border-[var(--red-700)]/40";
  }
  if (severity === "medium") {
    return "border-[var(--yellow-500)]/30 bg-[var(--cream)] hover:border-[var(--yellow-500)]/60";
  }
  return "border-[var(--sand-200)] bg-[var(--paper)] hover:border-[var(--stone-500)]/40";
}

function resolutionLabel(res: string | null | undefined) {
  if (res === "unfixable_source") return "Irreparable (origen)";
  if (res === "verified_ok") return "Verificado OK";
  return null;
}

export default async function AuditoriaPage({
  searchParams,
}: {
  searchParams: Promise<{
    issue?: string;
    supermarket?: string;
    triage?: string;
    page?: string;
    limit?: string;
  }>;
}) {
  const sp = await searchParams;
  const activeIssue: AuditIssueCategory = ALL_CATEGORY_KEYS.has(sp.issue as AuditIssueCategory)
    ? (sp.issue as AuditIssueCategory)
    : "atwater_mismatch";
  const supermarket: "all" | "lider" | "jumbo" =
    sp.supermarket === "lider" || sp.supermarket === "jumbo" ? sp.supermarket : "all";
  const triage: AuditTriageFilter =
    sp.triage === "resolved" || sp.triage === "all" ? sp.triage : "open";
  const { page: requestedPage, pageSize: requestedLimit } = parsePaginationParams(sp, DEFAULT_PAGE_SIZE);

  const [summary, itemsData] = await Promise.all([
    getQualityAuditSummary(triage),
    getQualityAuditItems(activeIssue, supermarket, requestedLimit, requestedPage, triage),
  ]);

  const activeDef =
    AUDIT_GROUPS.flatMap((g) => g.items).find((i) => i.key === activeIssue) || AUDIT_GROUPS[0].items[0];

  const buildHref = (
    issue: AuditIssueCategory,
    sup = supermarket,
    nextTriage = triage
  ) => {
    const qs = new URLSearchParams();
    qs.set("issue", issue);
    if (sup !== "all") qs.set("supermarket", sup);
    if (nextTriage !== "open") qs.set("triage", nextTriage);
    if (requestedLimit !== DEFAULT_PAGE_SIZE) qs.set("limit", String(requestedLimit));
    return `/auditoria?${qs.toString()}`;
  };

  return (
    <div className="space-y-6">
      {/* Overview header */}
      <section className="flex flex-col gap-4 rounded-[20px] border border-[var(--sand-200)] bg-[var(--paper)] p-4 elevation-l1 sm:p-5 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h1 className="text-xl font-black text-[var(--ink)]">Auditoría y triage de calidad</h1>
          <p className="mt-1 text-xs text-[var(--stone-500)]">
            <strong className="tabular-nums font-semibold text-[var(--ink)]">{summary.totalDetailsOk.toLocaleString("es-CL")}</strong> productos con ficha ·{" "}
            <strong className="tabular-nums font-semibold text-[var(--ink)]">{summary.totalDetailInvalid.toLocaleString("es-CL")}</strong> fichas inválidas ·{" "}
            <strong className="tabular-nums font-semibold text-[var(--ink)]">{summary.totalEanPairs.toLocaleString("es-CL")}</strong> pares EAN ·{" "}
            <span className="tabular-nums font-bold text-[var(--green-700)]">{summary.totalResolved.toLocaleString("es-CL")} marcados en triage</span>
          </p>
        </div>

        <div className="flex flex-col gap-3 text-xs sm:flex-row sm:flex-wrap sm:items-center sm:gap-4">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="font-semibold text-[var(--stone-500)]">Estado:</span>
            {(
              [
                { key: "open", label: "Pendientes" },
                { key: "resolved", label: "Descartados / OK" },
                { key: "all", label: "Todos" },
              ] as const
            ).map((opt) => (
              <Link
                key={opt.key}
                href={buildHref(activeIssue, supermarket, opt.key)}
                prefetch={false}
                className={`inline-flex min-h-[34px] items-center rounded-full px-3 py-1 font-bold transition ${
                  triage === opt.key
                    ? "clay-yellow text-[var(--ink)]"
                    : "border border-[var(--sand-200)] bg-[var(--sand-100)] text-[var(--stone-500)] hover:bg-[var(--sand-200)] hover:text-[var(--ink)]"
                }`}
              >
                {opt.label}
              </Link>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <span className="font-semibold text-[var(--stone-500)]">Supermercado:</span>
            {(["all", "lider", "jumbo"] as const).map((sup) => (
              <Link
                key={sup}
                href={buildHref(activeIssue, sup, triage)}
                prefetch={false}
                className={`inline-flex min-h-[34px] items-center gap-1.5 rounded-full px-3 py-1 font-bold transition ${
                  supermarket === sup
                    ? "clay-yellow text-[var(--ink)]"
                    : "border border-[var(--sand-200)] bg-[var(--sand-100)] text-[var(--stone-500)] hover:bg-[var(--sand-200)] hover:text-[var(--ink)]"
                }`}
              >
                {sup !== "all" && <SupermarketIcon nameOrSlug={sup} size={14} />}
                <span>{sup === "all" ? "Todos" : sup === "lider" ? "Líder" : "Jumbo"}</span>
              </Link>
            ))}
          </div>
        </div>
      </section>

      {/* 3 Action-Oriented Groups */}
      <div className="space-y-6">
        {AUDIT_GROUPS.map((group) => (
          <section key={group.title} className="space-y-3">
            <div>
              <h2 className="text-sm font-black text-[var(--ink)]">{group.title}</h2>
              <p className="text-xs text-[var(--stone-500)]">{group.subtitle}</p>
            </div>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-5">
              {group.items.map((cat) => {
                const c = summary.counts[cat.key];
                const isActive = cat.key === activeIssue;
                const displayCount =
                  supermarket === "lider" ? c.lider : supermarket === "jumbo" ? c.jumbo : c.total;
                return (
                  <Link
                    key={cat.key}
                    href={buildHref(cat.key)}
                    prefetch={false}
                    className={`rounded-[20px] border p-4 transition elevation-l1 ${severityClasses(
                      cat.severity,
                      isActive,
                      displayCount
                    )}`}
                  >
                    <div className="flex items-baseline justify-between gap-2">
                      <span className="text-xs font-bold text-[var(--ink)]">{cat.label}</span>
                      <span
                        className={`text-lg font-black tabular-nums ${
                          displayCount === 0
                            ? "text-[var(--green-700)]"
                            : cat.severity === "high"
                            ? "text-[var(--red-700)]"
                            : cat.severity === "medium"
                            ? "text-[var(--yellow-ink)]"
                            : "text-[var(--stone-500)]"
                        }`}
                      >
                        {displayCount.toLocaleString("es-CL")}
                      </span>
                    </div>
                    <p className="mt-1 text-[11px] leading-snug text-[var(--stone-500)]">{cat.description}</p>
                    {!cat.isPair && (
                      <div className="mt-3 flex items-center gap-1.5 border-t border-[var(--sand-200)] pt-2 text-[10px] text-[var(--stone-500)]">
                        <span className="inline-flex items-center gap-1">
                          <SupermarketIcon nameOrSlug="lider" size={11} />
                          <span>Líder: <strong className="tabular-nums font-semibold text-[var(--ink)]">{c.lider.toLocaleString("es-CL")}</strong></span>
                        </span>
                        <span>·</span>
                        <span className="inline-flex items-center gap-1">
                          <SupermarketIcon nameOrSlug="jumbo" size={11} />
                          <span>Jumbo: <strong className="tabular-nums font-semibold text-[var(--ink)]">{c.jumbo.toLocaleString("es-CL")}</strong></span>
                        </span>
                      </div>
                    )}
                  </Link>
                );
              })}
            </div>
          </section>
        ))}
      </div>

      {/* Active Category Details Table */}
      <section className="overflow-hidden rounded-[20px] border border-[var(--sand-200)] bg-[var(--paper)] elevation-l1">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--sand-200)] bg-[var(--cream)] px-5 py-4">
          <div>
            <h2 className="text-base font-black text-[var(--ink)]">
              {activeDef.label} <span className="tabular-nums font-bold text-[var(--stone-500)]">({itemsData.total.toLocaleString("es-CL")} en total)</span>
            </h2>
            <p className="mt-0.5 text-xs text-[var(--stone-500)]">{activeDef.description}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {itemsData.isPair && (
              <span className="rounded-full border border-[var(--sand-200)] bg-[var(--paper)] px-3 py-1 text-xs font-bold text-[var(--stone-500)]">
                Vista de pares (Líder vs Jumbo por EAN)
              </span>
            )}
            {activeDef.bulkAction && triage === "open" && itemsData.total > 0 && (
              <form
                action={async () => {
                  "use server";
                  await bulkRequeueAuditCategory(
                    activeDef.bulkAction!.issueKey,
                    supermarket,
                    activeDef.bulkAction!.batchLimit
                  );
                }}
              >
                <ActionSubmitButton
                  label={activeDef.bulkAction.label}
                  pendingLabel="Encolando..."
                  className="clay-yellow inline-flex items-center gap-1 rounded-full px-4 py-1.5 text-xs font-bold text-[var(--ink)]"
                />
              </form>
            )}
          </div>
        </div>

        {/* Mobile stacked cards (< md) */}
        <div className="divide-y divide-[var(--sand-200)] md:hidden">
          {itemsData.rows.length === 0 ? (
            <div className="px-4 py-10 text-center text-xs font-bold text-[var(--green-700)]">
              {triage === "resolved"
                ? "No hay productos marcados como resueltos en esta categoría."
                : "Sin problemas pendientes en esta categoría."}
            </div>
          ) : itemsData.isPair ? (
            itemsData.rows.map((r: any) => {
              const liderId = Number(r.id);
              const jumboId = Number(r.other_id);
              const resBadge = resolutionLabel(r.audit_resolution);
              return (
                <div key={`m-${liderId}-${jumboId}`} className="space-y-2.5 p-4 text-xs">
                  <div>
                    <Link href={`/products/${liderId}`} prefetch={false} className="text-sm font-bold text-[var(--ink)] hover:text-[var(--yellow-ink)] hover:underline">
                      {r.name}
                    </Link>
                    <div className="mt-0.5 text-[11px] text-[var(--stone-500)]">
                      EAN: {r.ean} · Líder #{liderId} vs Jumbo #{jumboId}
                    </div>
                    <div className="mt-0.5 flex flex-wrap items-center gap-1 text-[11px] font-medium text-[var(--stone-500)]">
                      <SupermarketBadge nameOrSlug="jumbo" size={12} label={<span>Jumbo: {r.other_name}</span>} />
                    </div>
                    {resBadge && (
                      <span className="mt-1 inline-block rounded-full border border-[var(--green-700)]/20 bg-[var(--green-50)] px-2 py-0.5 text-[10px] font-bold text-[var(--green-700)]">
                        {resBadge}
                      </span>
                    )}
                  </div>
                  <div className="rounded-[12px] bg-[var(--cream)] px-3 py-2 font-medium text-[var(--yellow-ink)]">
                    {activeIssue === "net_content_diff" && (
                      <span>Líder: <strong>{r.net_content_value ?? "—"} {r.net_content_unit || ""}</strong> vs Jumbo: <strong>{r.other_net_content_value ?? "—"} {r.other_net_content_unit || ""}</strong></span>
                    )}
                    {activeIssue === "nutrition_diff" && (
                      <span>Prot: {r.protein_g_per_100 ?? "—"}g vs {r.other_protein_g_per_100 ?? "—"}g · kcal: {r.energy_kcal_per_100 ?? "—"} vs {r.other_energy_kcal_per_100 ?? "—"}</span>
                    )}
                    {activeIssue === "one_sided_nutrition" && (
                      <span>Líder OCR: <strong>{r.ocr_status}</strong> · Jumbo OCR: <strong>{r.other_ocr_status}</strong></span>
                    )}
                    {activeIssue === "extreme_price_ratio" && (
                      <span>Líder {formatCLP(r.price_current)} vs Jumbo {formatCLP(r.other_price)}</span>
                    )}
                  </div>
                  <div className="grid grid-cols-2 gap-2 rounded-[12px] bg-[var(--sand-100)] p-2.5 text-[11px]">
                    <div>
                      <div className="text-[var(--stone-500)]">Precios</div>
                      <div className="tabular-nums font-semibold text-[var(--ink)]">L: {formatCLP(r.price_current)} · J: {formatCLP(r.other_price)}</div>
                    </div>
                    <div>
                      <div className="text-[var(--stone-500)]">Nutrición (100)</div>
                      <div className="tabular-nums font-semibold text-[var(--ink)]">L: {r.protein_g_per_100 ?? "—"}g · J: {r.other_protein_g_per_100 ?? "—"}g</div>
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-1.5 pt-1">
                    <Link
                      href={`/products/${liderId}`}
                      prefetch={false}
                      className="inline-flex min-h-[34px] items-center rounded-full border border-[var(--sand-200)] bg-[var(--paper)] px-3 py-1 text-[11px] font-bold text-[var(--ink)]"
                    >
                      Comparar
                    </Link>
                    {r.audit_resolution ? (
                      <form action={async () => { "use server"; await reopenAuditItem(liderId, activeIssue); }}>
                        <ActionSubmitButton label="Reabrir" pendingLabel="..." className="clay-yellow min-h-[34px] rounded-full px-3 py-1 text-[11px] font-bold text-[var(--ink)]" />
                      </form>
                    ) : (
                      <>
                        <form action={async () => { "use server"; await resolveAuditItem(liderId, activeIssue, "unfixable_source"); }}>
                          <ActionSubmitButton label="Irreparable" pendingLabel="..." className="min-h-[34px] rounded-full border border-[var(--sand-200)] bg-[var(--sand-100)] px-3 py-1 text-[11px] font-bold text-[var(--stone-500)]" />
                        </form>
                        <form action={async () => { "use server"; await resolveAuditItem(liderId, activeIssue, "verified_ok"); }}>
                          <ActionSubmitButton label="Marcar OK" pendingLabel="..." className="min-h-[34px] rounded-full border border-[var(--green-700)]/30 bg-[var(--green-50)] px-3 py-1 text-[11px] font-bold text-[var(--green-700)]" />
                        </form>
                      </>
                    )}
                  </div>
                </div>
              );
            })
          ) : (
            itemsData.rows.map((r: any) => {
              const prodId = Number(r.id);
              const resBadge = resolutionLabel(r.audit_resolution);
              const dlImgs = Number(r.downloaded_images || 0);
              return (
                <div key={`m-${prodId}`} className="space-y-2.5 p-4 text-xs">
                  <div>
                    <Link href={`/products/${prodId}`} prefetch={false} className="text-sm font-bold text-[var(--ink)] hover:text-[var(--yellow-ink)] hover:underline">
                      {r.name}
                    </Link>
                    <div className="mt-0.5 flex flex-wrap items-center gap-1 text-[11px] text-[var(--stone-500)]">
                      <SupermarketBadge nameOrSlug={r.supermarket_name} size={12} />
                      <span>#{prodId} · {dlImgs} {dlImgs === 1 ? "foto" : "fotos"} · OCR:</span>
                      <span className="font-semibold text-[var(--ink)]">{r.ocr_status}</span>
                    </div>
                    {resBadge && (
                      <span className="mt-1 inline-block rounded-full border border-[var(--green-700)]/20 bg-[var(--green-50)] px-2 py-0.5 text-[10px] font-bold text-[var(--green-700)]">
                        {resBadge}
                      </span>
                    )}
                  </div>
                  <div className="grid grid-cols-2 gap-2 rounded-[12px] bg-[var(--sand-100)] p-2.5 text-[11px]">
                    <div>
                      <div className="text-[var(--stone-500)]">Precio / Envase</div>
                      <div className="tabular-nums font-semibold text-[var(--ink)]">
                        {formatCLP(r.price_current)} · {r.net_content_value ? `${r.net_content_value} ${r.net_content_unit || ""}` : "—"}
                      </div>
                    </div>
                    <div>
                      <div className="text-[var(--stone-500)]">Nutrición (100)</div>
                      <div className="tabular-nums font-semibold text-[var(--ink)]">
                        {r.protein_g_per_100 ?? "—"} g · {r.energy_kcal_per_100 ?? "—"} kcal
                      </div>
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-1.5 pt-1">
                    <Link
                      href={`/products/${prodId}`}
                      prefetch={false}
                      className="inline-flex min-h-[34px] items-center rounded-full border border-[var(--sand-200)] bg-[var(--paper)] px-3 py-1 text-[11px] font-bold text-[var(--ink)]"
                    >
                      Ver ficha
                    </Link>
                    {r.url && (
                      <form action={async () => { "use server"; await requeueProductDetail(prodId); }}>
                        <ActionSubmitButton label={r.scrape_status === "pending_details" ? "En cola" : "Re-HTML"} pendingLabel="..." className="min-h-[34px] rounded-full border border-[var(--sand-200)] bg-[var(--paper)] px-3 py-1 text-[11px] font-bold text-[var(--ink)]" />
                      </form>
                    )}
                    {r.scrape_status === "details_ok" && (
                      <form action={async () => { "use server"; await requeueOcr(prodId); }}>
                        <ActionSubmitButton label={r.ocr_status === "pending" ? "OCR en cola" : "Re-OCR"} pendingLabel="..." className="min-h-[34px] rounded-full border border-[var(--sand-200)] bg-[var(--paper)] px-3 py-1 text-[11px] font-bold text-[var(--ink)]" />
                      </form>
                    )}
                    {r.audit_resolution ? (
                      <form action={async () => { "use server"; await reopenAuditItem(prodId, activeIssue); }}>
                        <ActionSubmitButton label="Reabrir" pendingLabel="..." className="clay-yellow min-h-[34px] rounded-full px-3 py-1 text-[11px] font-bold text-[var(--ink)]" />
                      </form>
                    ) : (
                      <>
                        <form action={async () => { "use server"; await resolveAuditItem(prodId, activeIssue, "unfixable_source"); }}>
                          <ActionSubmitButton label="Origen" pendingLabel="..." className="min-h-[34px] rounded-full border border-[var(--sand-200)] bg-[var(--sand-100)] px-3 py-1 text-[11px] font-bold text-[var(--stone-500)]" />
                        </form>
                        <form action={async () => { "use server"; await resolveAuditItem(prodId, activeIssue, "verified_ok"); }}>
                          <ActionSubmitButton label="Marcar OK" pendingLabel="..." className="min-h-[34px] rounded-full border border-[var(--green-700)]/30 bg-[var(--green-50)] px-3 py-1 text-[11px] font-bold text-[var(--green-700)]" />
                        </form>
                      </>
                    )}
                  </div>
                </div>
              );
            })
          )}
        </div>

        <div className="hidden overflow-x-auto md:block">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-[var(--sand-200)] bg-[var(--sand-100)] text-[var(--stone-500)]">
              <tr>
                <th className="px-4 py-3 font-bold">Producto</th>
                <th className="px-4 py-3 font-bold">Detalle del problema</th>
                <th className="px-4 py-3 font-bold">Precio / Envase</th>
                <th className="px-4 py-3 font-bold">Nutrición (100 g/ml)</th>
                <th className="px-4 py-3 font-bold">Acciones y triage</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--sand-200)]">
              {itemsData.rows.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-10 text-center font-bold text-[var(--green-700)]">
                    {triage === "resolved"
                      ? "No hay productos marcados como resueltos en esta categoría."
                      : "Sin problemas pendientes en esta categoría."}
                  </td>
                </tr>
              ) : itemsData.isPair ? (
                itemsData.rows.map((r: any) => {
                  const liderId = Number(r.id);
                  const jumboId = Number(r.other_id);
                  const resBadge = resolutionLabel(r.audit_resolution);
                  return (
                    <tr key={`${liderId}-${jumboId}`} className="hover:bg-[var(--sand-100)]/50 transition">
                      <td className="px-4 py-3">
                        <Link href={`/products/${liderId}`} prefetch={false} className="font-bold text-[var(--ink)] hover:text-[var(--yellow-ink)] hover:underline">
                          {r.name}
                        </Link>
                        <div className="mt-0.5 text-[11px] text-[var(--stone-500)]">
                          EAN: {r.ean} · Líder #{liderId} vs Jumbo #{jumboId}
                        </div>
                        <div className="mt-0.5 flex flex-wrap items-center gap-1 text-[11px] font-medium text-[var(--stone-500)]">
                      <SupermarketBadge nameOrSlug="jumbo" size={12} label={<span>Jumbo: {r.other_name}</span>} />
                    </div>
                        {resBadge && (
                          <span className="mt-1 inline-block rounded-full bg-[var(--green-50)] border border-[var(--green-700)]/20 px-2 py-0.5 text-[10px] font-bold text-[var(--green-700)]">
                            {resBadge}
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3 font-medium text-[var(--yellow-ink)]">
                        {activeIssue === "net_content_diff" && (
                          <div>
                            Líder:{" "}
                            <strong>
                              {r.net_content_value ?? "—"} {r.net_content_unit || ""}
                            </strong>{" "}
                            vs Jumbo:{" "}
                            <strong>
                              {r.other_net_content_value ?? "—"} {r.other_net_content_unit || ""}
                            </strong>
                          </div>
                        )}
                        {activeIssue === "nutrition_diff" && (
                          <div>
                            Prot: {r.protein_g_per_100 ?? "—"}g vs {r.other_protein_g_per_100 ?? "—"}g · kcal:{" "}
                            {r.energy_kcal_per_100 ?? "—"} vs {r.other_energy_kcal_per_100 ?? "—"}
                          </div>
                        )}
                        {activeIssue === "one_sided_nutrition" && (
                          <div>
                            Líder OCR: <strong>{r.ocr_status}</strong> · Jumbo OCR:{" "}
                            <strong>{r.other_ocr_status}</strong>
                          </div>
                        )}
                        {activeIssue === "extreme_price_ratio" && (
                          <div>
                            Líder {formatCLP(r.price_current)} vs Jumbo {formatCLP(r.other_price)}
                          </div>
                        )}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-[var(--ink)]">
                        <div className="font-semibold">Líder: {formatCLP(r.price_current)}</div>
                        <div className="text-[11px] text-[var(--stone-500)]">Jumbo: {formatCLP(r.other_price)}</div>
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-[var(--ink)]">
                        <div className="font-medium">
                          L: {r.protein_g_per_100 ?? "—"}g · {r.energy_kcal_per_100 ?? "—"} kcal
                        </div>
                        <div className="text-[11px] text-[var(--stone-500)]">
                          J: {r.other_protein_g_per_100 ?? "—"}g · {r.other_energy_kcal_per_100 ?? "—"} kcal
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex flex-wrap gap-1.5">
                          <Link
                            href={`/products/${liderId}`}
                            prefetch={false}
                            className="inline-flex items-center rounded-full border border-[var(--sand-200)] bg-[var(--paper)] px-3 py-1 text-[11px] font-bold text-[var(--ink)] hover:bg-[var(--sand-100)] transition"
                          >
                            Comparar
                          </Link>
                          <form
                            action={async () => {
                              "use server";
                              await requeueOcr(liderId);
                            }}
                          >
                            <ActionSubmitButton
                              label="Re-OCR Líder"
                              pendingLabel="..."
                              className="rounded-full border border-[var(--sand-200)] bg-[var(--paper)] px-3 py-1 text-[11px] font-bold text-[var(--ink)] hover:bg-[var(--sand-100)] transition"
                            />
                          </form>
                          <form
                            action={async () => {
                              "use server";
                              await requeueProductDetail(jumboId);
                            }}
                          >
                            <ActionSubmitButton
                              label="Re-HTML Jumbo"
                              pendingLabel="..."
                              className="rounded-full border border-[var(--sand-200)] bg-[var(--paper)] px-3 py-1 text-[11px] font-bold text-[var(--ink)] hover:bg-[var(--sand-100)] transition"
                            />
                          </form>
                          {r.audit_resolution ? (
                            <form
                              action={async () => {
                                "use server";
                                await reopenAuditItem(liderId, activeIssue);
                              }}
                            >
                              <ActionSubmitButton
                                label="Reabrir"
                                pendingLabel="..."
                                className="clay-yellow rounded-full px-3 py-1 text-[11px] font-bold text-[var(--ink)]"
                              />
                            </form>
                          ) : (
                            <>
                              <form
                                action={async () => {
                                  "use server";
                                  await resolveAuditItem(liderId, activeIssue, "unfixable_source");
                                }}
                              >
                                <ActionSubmitButton
                                  label="Irreparable"
                                  pendingLabel="..."
                                  className="rounded-full border border-[var(--sand-200)] bg-[var(--sand-100)] px-3 py-1 text-[11px] font-bold text-[var(--stone-500)] hover:bg-[var(--sand-200)] hover:text-[var(--ink)] transition"
                                />
                              </form>
                              <form
                                action={async () => {
                                  "use server";
                                  await resolveAuditItem(liderId, activeIssue, "verified_ok");
                                }}
                              >
                                <ActionSubmitButton
                                  label="Marcar OK"
                                  pendingLabel="..."
                                  className="rounded-full border border-[var(--green-700)]/30 bg-[var(--green-50)] px-3 py-1 text-[11px] font-bold text-[var(--green-700)] hover:bg-[var(--green-50)]/80 transition"
                                />
                              </form>
                            </>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })
              ) : (
                itemsData.rows.map((r: any) => {
                  const prodId = Number(r.id);
                  const resBadge = resolutionLabel(r.audit_resolution);
                  const dlImgs = Number(r.downloaded_images || 0);
                  return (
                    <tr key={prodId} className="hover:bg-[var(--sand-100)]/50 transition">
                      <td className="px-4 py-3">
                        <Link href={`/products/${prodId}`} prefetch={false} className="font-bold text-[var(--ink)] hover:text-[var(--yellow-ink)] hover:underline">
                          {r.name}
                        </Link>
                        <div className="mt-0.5 text-[11px] text-[var(--stone-500)]">
                          {r.supermarket_name} #{prodId} · {dlImgs} {dlImgs === 1 ? "foto" : "fotos"} · OCR:{" "}
                          <span className="font-semibold text-[var(--ink)]">{r.ocr_status}</span>
                          {r.nutrition_source ? ` · ${r.nutrition_source}` : ""}
                        </div>
                        {resBadge && (
                          <span className="mt-1 inline-block rounded-full bg-[var(--green-50)] border border-[var(--green-700)]/20 px-2 py-0.5 text-[10px] font-bold text-[var(--green-700)]">
                            {resBadge}
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3 font-medium text-[var(--yellow-ink)]">
                        {activeIssue === "suspect_pack_net" && (
                          <span>
                            Peso neto guardado:{" "}
                            <strong>
                              {r.net_content_value} {r.net_content_unit}
                            </strong>
                          </span>
                        )}
                        {activeIssue === "atwater_mismatch" && (
                          <span>
                            Atwater: <strong>{r.atwater_kcal} kcal</strong> vs tabla:{" "}
                            <strong>{r.energy_kcal_per_100} kcal</strong>{" "}
                            <span className="text-[var(--stone-500)]">
                              (P:{r.protein_g_per_100} C:{r.carbs_g_per_100} G:{r.total_fat_g_per_100})
                            </span>
                          </span>
                        )}
                        {activeIssue === "zero_prot_dairy" && (
                          <span>
                            0g proteína · {r.energy_kcal_per_100 ?? "—"} kcal · fuente: {r.nutrition_source}
                          </span>
                        )}
                        {activeIssue === "serving_gt_net" && (
                          <span>
                            Porción{" "}
                            <strong>
                              {r.serving_size_value} {r.serving_size_unit}
                            </strong>{" "}
                            &gt; envase{" "}
                            <strong>
                              {r.net_content_value} {r.net_content_unit}
                            </strong>
                          </span>
                        )}
                        {activeIssue === "edible_doubtful" && (
                          <div className="space-y-0.5">
                            <div className="font-semibold text-[#9A6700]">
                              {r.edible_yield_reason || "Contenido comestible dudoso"}
                            </div>
                            <div className="text-[11px] text-[var(--stone-500)]">
                              Envase: {r.net_content_value ? `${r.net_content_value} ${r.net_content_unit || ""}` : "—"} ·
                              Tabla: {r.serving_size_value ? `${r.serving_size_value} ${r.serving_size_unit || ""}` : "—"} ×{" "}
                              {r.servings_per_container ?? "NULL"} porc.
                            </div>
                          </div>
                        )}
                        {activeIssue === "edible_adjusted" && (
                          <div className="space-y-0.5">
                            <div className="font-semibold text-[#146C35]">
                              {r.edible_net_content_value} {r.edible_net_content_unit || "g"} comestibles
                              {r.edible_yield_ratio
                                ? ` (${Math.round(Number(r.edible_yield_ratio) * 100)}%)`
                                : ""}
                            </div>
                            <div className="text-[11px] text-[var(--stone-500)]">
                              {r.edible_yield_reason ||
                                `Envase: ${r.net_content_value ?? "—"} ${r.net_content_unit || ""}`}
                            </div>
                          </div>
                        )}
                        {activeIssue === "extreme_clp_per_g" && (
                          <span>
                            Costo: <strong>${r.clp_per_gram_protein} / g prot</strong> ({r.protein_g_per_100}g/100)
                          </span>
                        )}
                        {activeIssue === "detail_invalid" && (
                          <span>
                            scrape_status = detail_invalid
                            {r.last_error ? ` · ${r.last_error}` : " · sin mensaje de error"}
                          </span>
                        )}
                        {activeIssue === "images_unavailable" && (
                          <span>Descarga fallida (0 fotos disponibles)</span>
                        )}
                        {activeIssue === "missing_nutrition_reocr" && (
                          <span>
                            {r.ocr_status} con <strong>{dlImgs} fotos</strong> descargadas
                          </span>
                        )}
                        {activeIssue === "missing_nutrition_no_photo" && (
                          <span>
                            Solo <strong>{dlImgs} foto</strong> descargada (sin tabla en origen)
                          </span>
                        )}
                        {activeIssue === "missing_net_content" && <span>net_content_value = NULL</span>}
                        {activeIssue === "missing_ean" && <span>Sin EAN-13 válido</span>}
                        {activeIssue === "missing_base_unit" && (
                          <span>base_unit = NULL (serving_unit: {r.serving_size_unit || "NULL"})</span>
                        )}
                        {activeIssue === "missing_serving_size" && <span>serving_size_value = NULL</span>}
                        {activeIssue === "missing_price" && <span>price_current = {r.price_current ?? "NULL"}</span>}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-[var(--ink)]">
                        <div className="font-semibold">{formatCLP(r.price_current)}</div>
                        <div className="text-[11px] text-[var(--stone-500)]">
                          {r.net_content_value ? `${r.net_content_value} ${r.net_content_unit || ""}` : "Sin envase"}
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-[var(--ink)]">
                        <div className="font-semibold">
                          {r.protein_g_per_100 !== null && r.protein_g_per_100 !== undefined
                            ? `${r.protein_g_per_100} g prot`
                            : "—"}
                        </div>
                        <div className="text-[11px] text-[var(--stone-500)]">
                          {r.energy_kcal_per_100 !== null && r.energy_kcal_per_100 !== undefined
                            ? `${r.energy_kcal_per_100} kcal`
                            : "Sin kcal"}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex flex-wrap gap-1.5">
                          <Link
                            href={`/products/${prodId}`}
                            prefetch={false}
                            className="inline-flex items-center rounded-full border border-[var(--sand-200)] bg-[var(--paper)] px-3 py-1 text-[11px] font-bold text-[var(--ink)] hover:bg-[var(--sand-100)] transition"
                          >
                            Ver ficha
                          </Link>
                          {r.ocr_status === "images_unavailable" && (
                            <form
                              action={async () => {
                                "use server";
                                await retryProductImages(prodId);
                              }}
                            >
                              <ActionSubmitButton
                                label="Reintentar imgs"
                                pendingLabel="..."
                                className="clay-yellow rounded-full px-3 py-1 text-[11px] font-bold text-[var(--ink)]"
                              />
                            </form>
                          )}
                          {r.url && (
                            <form
                              action={async () => {
                                "use server";
                                await requeueProductDetail(prodId);
                              }}
                            >
                              <ActionSubmitButton
                                label={r.scrape_status === "pending_details" ? "En cola" : "Re-HTML"}
                                pendingLabel="..."
                                className="rounded-full border border-[var(--sand-200)] bg-[var(--paper)] px-3 py-1 text-[11px] font-bold text-[var(--ink)] hover:bg-[var(--sand-100)] transition"
                              />
                            </form>
                          )}
                          {r.scrape_status === "details_ok" && (
                            <form
                              action={async () => {
                                "use server";
                                await requeueOcr(prodId);
                              }}
                            >
                              <ActionSubmitButton
                                label={r.ocr_status === "pending" ? "OCR en cola" : "Re-OCR"}
                                pendingLabel="..."
                                className="rounded-full border border-[var(--sand-200)] bg-[var(--paper)] px-3 py-1 text-[11px] font-bold text-[var(--ink)] hover:bg-[var(--sand-100)] transition"
                              />
                            </form>
                          )}
                          {r.audit_resolution ? (
                            <form
                              action={async () => {
                                "use server";
                                await reopenAuditItem(prodId, activeIssue);
                              }}
                            >
                              <ActionSubmitButton
                                label="Reabrir"
                                pendingLabel="..."
                                className="clay-yellow rounded-full px-3 py-1 text-[11px] font-bold text-[var(--ink)]"
                              />
                            </form>
                          ) : (
                            <>
                              <form
                                action={async () => {
                                  "use server";
                                  await resolveAuditItem(prodId, activeIssue, "unfixable_source");
                                }}
                              >
                                <ActionSubmitButton
                                  label="Sin tabla / origen"
                                  pendingLabel="..."
                                  className="rounded-full border border-[var(--sand-200)] bg-[var(--sand-100)] px-3 py-1 text-[11px] font-bold text-[var(--stone-500)] hover:bg-[var(--sand-200)] hover:text-[var(--ink)] transition"
                                />
                              </form>
                              <form
                                action={async () => {
                                  "use server";
                                  await resolveAuditItem(prodId, activeIssue, "verified_ok");
                                }}
                              >
                                <ActionSubmitButton
                                  label="Marcar OK"
                                  pendingLabel="..."
                                  className="rounded-full border border-[var(--green-700)]/30 bg-[var(--green-50)] px-3 py-1 text-[11px] font-bold text-[var(--green-700)] hover:bg-[var(--green-50)]/80 transition"
                                />
                              </form>
                            </>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
        <Suspense fallback={null}>
          <TablePagination
            total={itemsData.total}
            page={itemsData.page}
            pageSize={itemsData.pageSize}
            totalPages={itemsData.totalPages}
            itemLabel={itemsData.isPair ? "pares" : "productos"}
          />
        </Suspense>
      </section>
    </div>
  );
}
