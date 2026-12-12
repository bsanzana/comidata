"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import AppIcon, { type AppIconName } from "@/components/AppIcon";
import SupermarketIcon from "@/components/SupermarketIcon";
import type { LivePipelineData } from "./LiveStatusStrip";

type QueueTab = "pendingDetails" | "pendingImages" | "pendingOcr" | "recentCompleted";

function formatChileTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleTimeString("es-CL", {
    timeZone: "America/Santiago",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
}

function formatCountdown(cooldownUntil: string | null | undefined, nowMs: number): string | null {
  if (!cooldownUntil) return null;
  const diffSec = Math.ceil((new Date(cooldownUntil).getTime() - nowMs) / 1000);
  if (diffSec <= 0) return null;
  const m = Math.floor(diffSec / 60);
  const s = diffSec % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

const WORKER_META: Record<string, { label: string; icon: AppIconName; supermarket?: string; description: string }> = {
  scraper_lider: {
    label: "Scraper Líder",
    icon: "storefront",
    supermarket: "lider",
    description: "Catálogo, precios y ficha HTML",
  },
  scraper_jumbo: {
    label: "Scraper Jumbo",
    icon: "shopping_cart",
    supermarket: "jumbo",
    description: "Catálogo, especificaciones y EANs",
  },
  image_lane: {
    label: "Galería de Fotos",
    icon: "photo_library",
    description: "Descarga paralela de fotos de envases",
  },
  ocr_lane: {
    label: "Motor RapidOCR",
    icon: "document_scanner",
    description: "Extracción y conciliación nutricional",
  },
};

export default function LivePipelineMonitor({ initialData }: { initialData: LivePipelineData }) {
  const [data, setData] = useState<LivePipelineData>(initialData);
  const [paused, setPaused] = useState(false);
  const [activeTab, setActiveTab] = useState<QueueTab>("pendingDetails");
  const [filterText, setFilterText] = useState("");
  const [nowMs, setNowMs] = useState<number>(() => Date.now());
  const [isRefreshing, setIsRefreshing] = useState(false);
  const inFlightRef = useRef(false);

  const fetchSnapshot = useCallback(async () => {
    if (inFlightRef.current) return;
    inFlightRef.current = true;
    setIsRefreshing(true);
    try {
      const res = await fetch("/api/pipeline/live?limit=30", { cache: "no-store" });
      if (res.ok) {
        const json = (await res.json()) as LivePipelineData;
        setData(json);
      }
    } catch {
      // ignore transient network errors
    } finally {
      inFlightRef.current = false;
      setIsRefreshing(false);
    }
  }, []);

  useEffect(() => {
    const tick = setInterval(() => {
      if (typeof document === "undefined" || document.visibilityState === "visible") {
        setNowMs(Date.now());
      }
    }, 1000);
    return () => clearInterval(tick);
  }, []);

  useEffect(() => {
    if (paused) return;
    const poll = setInterval(() => {
      if (typeof document === "undefined" || document.visibilityState === "visible") {
        void fetchSnapshot();
      }
    }, 4000);
    const onVisibility = () => {
      if (document.visibilityState === "visible") {
        setNowMs(Date.now());
        void fetchSnapshot();
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      clearInterval(poll);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [paused, fetchSnapshot]);

  const f = data.funnel;

  // Compute funnel progression percentages
  const detailPct = f.total_products > 0 ? Math.round((f.details_ok / f.total_products) * 100) : 0;
  const ocrPct = f.details_ok > 0 ? Math.round((f.ocr_done / f.details_ok) * 100) : 0;

  const filteredQueueRows = useMemo(() => {
    const rows = data.queues[activeTab] ?? [];
    const q = filterText.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter(
      (r: any) =>
        String(r.name || "").toLowerCase().includes(q) ||
        String(r.sku || "").toLowerCase().includes(q) ||
        String(r.brand || "").toLowerCase().includes(q)
    );
  }, [data.queues, activeTab, filterText]);

  return (
    <div className="space-y-6">
      {/* 1. HERO BANNER: Status & Live Controls */}
      <section className="relative overflow-hidden rounded-[28px] border border-[var(--sand-200)] bg-[var(--cream)] p-6 elevation-l1 md:p-8">
        <div className="flex flex-col gap-5 lg:flex-row lg:items-center lg:justify-between">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2.5">
              <span
                className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-bold ${
                  paused
                    ? "bg-[var(--sand-100)] text-[var(--stone-500)] border border-[var(--sand-200)]"
                    : "bg-[var(--green-50)] text-[var(--green-700)] border border-[var(--green-700)]/20"
                }`}
              >
                <span
                  className={`h-2 w-2 rounded-full ${
                    paused ? "bg-[var(--stone-500)]" : "animate-pulse bg-[var(--green-500)]"
                  }`}
                />
                {paused ? "Pausado" : "Transmisión en vivo · cada 4s"}
              </span>

              <span className="inline-flex items-center gap-1 text-xs text-[var(--stone-500)] font-medium">
                <AppIcon name="schedule" className="text-sm" />
                Chile: <span className="tabular-nums font-mono font-semibold text-[var(--ink)]">{formatChileTime(data.serverTime)}</span>
              </span>
            </div>

            <h1 className="text-2xl font-black tracking-tight text-[var(--ink)] sm:text-3xl">
              Monitor del pipeline en tiempo real
            </h1>
            <p className="max-w-2xl text-xs sm:text-sm text-[var(--stone-500)] leading-relaxed">
              Supervisión de extremo a extremo: descubrimiento de catálogo en Líder y Jumbo, cola de descarga de imágenes en paralelo, extracción de tablas con RapidOCR y conciliación en PostgreSQL.
            </p>
          </div>

          {/* Action buttons (Clay) */}
          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={() => setPaused((p) => !p)}
              className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-full border border-[var(--sand-200)] bg-[var(--paper)] px-4 py-2 text-xs font-bold text-[var(--ink)] hover:bg-[var(--sand-100)] active:scale-95 transition sm:flex-none"
            >
              <AppIcon name={paused ? "play_arrow" : "pause"} className="text-base" />
              {paused ? "Reanudar" : "Pausar"}
            </button>

            <button
              type="button"
              onClick={() => void fetchSnapshot()}
              disabled={isRefreshing}
              className="clay-yellow inline-flex flex-1 items-center justify-center gap-1.5 rounded-full px-5 py-2 text-xs font-bold text-[var(--ink)] disabled:opacity-60 sm:flex-none"
            >
              <AppIcon name="refresh" className={`text-base ${isRefreshing ? "animate-spin" : ""}`} />
              {isRefreshing ? "Actualizando…" : "Actualizar ahora"}
            </button>

            <Link
              href="/"
              prefetch={false}
              className="inline-flex items-center justify-center gap-1.5 rounded-full border border-[var(--sand-200)] bg-[var(--paper)] px-4 py-2 text-xs font-bold text-[var(--stone-500)] hover:text-[var(--ink)] hover:bg-[var(--sand-100)] transition"
            >
              <AppIcon name="arrow_back" className="text-base" />
              Ranking
            </Link>
          </div>
        </div>

        {/* Global Progress Strip inside Hero */}
        <div className="mt-6 pt-5 border-t border-[var(--sand-200)]/80 grid gap-4 sm:grid-cols-3">
          <div className="flex items-center gap-3">
            <span className="clay-yellow inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-full">
              <AppIcon name="inventory_2" className="text-xl" />
            </span>
            <div>
              <div className="text-[11px] font-semibold text-[var(--stone-500)]">Catálogo total descubierto</div>
              <div className="text-lg font-black tabular-nums text-[var(--ink)]">{f.total_products.toLocaleString("es-CL")} productos</div>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-[var(--green-50)] border border-[var(--green-700)]/20 text-[var(--green-700)]">
              <AppIcon name="fact_check" className="text-xl" />
            </span>
            <div>
              <div className="text-[11px] font-semibold text-[var(--stone-500)]">Fichas analizadas ({detailPct}%)</div>
              <div className="text-lg font-black tabular-nums text-[var(--green-700)]">{f.details_ok.toLocaleString("es-CL")} con detalle</div>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-[var(--yellow-100)] border border-[var(--yellow-500)]/30 text-[var(--yellow-ink)]">
              <AppIcon name="nutrition" className="text-xl" />
            </span>
            <div>
              <div className="text-[11px] font-semibold text-[var(--stone-500)]">Tablas extraídas ({ocrPct}%)</div>
              <div className="text-lg font-black tabular-nums text-[var(--ink)]">{f.ocr_done.toLocaleString("es-CL")} listas</div>
            </div>
          </div>
        </div>
      </section>

      {/* 2. THE 4 ACTIVE WORKERS (Cards with icons & status badges) */}
      <section className="space-y-3">
        <div className="flex items-center justify-between px-1">
          <div className="flex items-center gap-2">
            <AppIcon name="engineering" className="text-lg text-[var(--yellow-ink)]" />
            <h2 className="text-sm font-black text-[var(--ink)]">Carriles de ejecución (Workers)</h2>
          </div>
          <span className="text-xs text-[var(--stone-500)] font-medium">4 hilos dedicados</span>
        </div>

        <div className="grid gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
          {data.workers.map((w: any) => {
            const meta = WORKER_META[w.worker_name] || {
              label: w.worker_name,
              icon: "memory",
              description: "Worker del sistema",
            };
            const countdown =
              w.state === "paused_blocked" || w.state === "paused_rate_limit"
                ? formatCountdown(w.cooldown_until, nowMs)
                : null;
            const isWorking = w.state !== "idle" && w.state !== "paused_blocked" && w.state !== "paused_rate_limit" && w.state !== "error";

            return (
              <div
                key={w.worker_name}
                className="flex flex-col justify-between rounded-[20px] border border-[var(--sand-200)] bg-[var(--paper)] p-4 elevation-l1 hover:border-[var(--stone-500)]/30 transition"
              >
                <div>
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-2.5">
                      <span className={`inline-flex h-9 w-9 items-center justify-center rounded-full ${
                        isWorking
                          ? "clay-yellow text-[var(--ink)]"
                          : "bg-[var(--sand-100)] text-[var(--stone-500)] border border-[var(--sand-200)]"
                      }`}>
                        {meta.supermarket ? (
                          <SupermarketIcon nameOrSlug={meta.supermarket} size={18} />
                        ) : (
                          <AppIcon name={meta.icon} className="text-lg" />
                        )}
                      </span>
                      <div>
                        <div className="text-xs font-bold text-[var(--ink)] leading-tight">{meta.label}</div>
                        <div className="text-[10px] text-[var(--stone-500)] font-medium">{meta.description}</div>
                      </div>
                    </div>

                    <span
                      className={`rounded-full px-2.5 py-0.5 text-[10px] font-bold shrink-0 ${
                        w.state === "paused_blocked" || w.state === "error"
                          ? "bg-[var(--red-50)] text-[var(--red-700)] border border-[var(--red-700)]/20"
                          : w.state === "paused_rate_limit"
                          ? "bg-[var(--yellow-100)] text-[var(--yellow-ink)] border border-[var(--yellow-500)]/30"
                          : w.state === "idle"
                          ? "bg-[var(--sand-100)] text-[var(--stone-500)] border border-[var(--sand-200)]"
                          : "bg-[var(--green-50)] text-[var(--green-700)] border border-[var(--green-700)]/20"
                      }`}
                    >
                      {countdown ? `${w.state} (${countdown})` : w.state}
                    </span>
                  </div>

                  <div className="mt-3 rounded-[12px] bg-[var(--sand-100)]/60 border border-[var(--sand-200)]/50 p-2 text-xs">
                    <div className="text-[10px] font-semibold text-[var(--stone-500)] uppercase tracking-wider">Tarea actual</div>
                    <p className="mt-0.5 truncate text-[11px] font-medium text-[var(--ink)]" title={w.current_task || ""}>
                      {w.current_task || "En espera de nuevos elementos"}
                    </p>
                    {w.current_product_name && (
                      <p className="mt-0.5 truncate text-[11px] font-bold text-[var(--yellow-ink)]">
                        {w.current_product_name}
                      </p>
                    )}
                  </div>
                </div>

                <div className="mt-3 flex items-center justify-between border-t border-[var(--sand-200)]/60 pt-2.5 text-[11px] text-[var(--stone-500)]">
                  <span>Procesados: <strong className="tabular-nums font-bold text-[var(--ink)]">{w.items_processed.toLocaleString("es-CL")}</strong></span>
                  <span className="tabular-nums font-mono text-[10px]">{formatChileTime(w.heartbeat_at)}</span>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* 3. PIPELINE FUNNEL (Step-by-step visual progression) */}
      <section className="space-y-3">
        <div className="flex items-center justify-between px-1">
          <div className="flex items-center gap-2">
            <AppIcon name="linear_scale" className="text-lg text-[var(--yellow-ink)]" />
            <h2 className="text-sm font-black text-[var(--ink)]">Embudo de procesamiento (5 etapas)</h2>
          </div>
          <span className="text-xs text-[var(--stone-500)] font-medium">De descubrimiento a tabla nutricional</span>
        </div>

        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {/* Step 1: Descubiertos */}
          <div className="rounded-[20px] border border-[var(--sand-200)] bg-[var(--paper)] p-4 elevation-l1">
            <div className="flex items-center justify-between gap-1 text-[11px] font-bold text-[var(--stone-500)]">
              <span>Etapa 1 · Catálogo</span>
              <span className="rounded-full bg-[var(--sand-100)] px-2 py-0.5 text-[10px] text-[var(--ink)]">Total</span>
            </div>
            <div className="mt-2 text-2xl font-black tabular-nums text-[var(--ink)]">
              {f.total_products.toLocaleString("es-CL")}
            </div>
            <p className="mt-1 text-xs text-[var(--stone-500)]">
              Listados en Líder y Jumbo
            </p>
            <div className="mt-3 border-t border-[var(--sand-200)]/60 pt-2 text-[11px] text-[var(--stone-500)]">
              Con ficha: <strong className="tabular-nums font-semibold text-[var(--ink)]">{f.details_ok}</strong>
            </div>
          </div>

          {/* Step 2: Pendientes Detalle */}
          <div className="rounded-[20px] border border-[var(--sand-200)] bg-[var(--paper)] p-4 elevation-l1">
            <div className="flex items-center justify-between gap-1 text-[11px] font-bold text-[var(--stone-500)]">
              <span>Etapa 2 · Ficha HTML</span>
              {f.fetching_details > 0 ? (
                <span className="rounded-full bg-[var(--yellow-100)] px-2 py-0.5 text-[10px] font-bold text-[var(--yellow-ink)] animate-pulse">
                  {f.fetching_details} abriendo
                </span>
              ) : (
                <span className="rounded-full bg-[var(--sand-100)] px-2 py-0.5 text-[10px] text-[var(--stone-500)]">
                  En cola
                </span>
              )}
            </div>
            <div className="mt-2 text-2xl font-black tabular-nums text-[var(--ink)]">
              {f.pending_details.toLocaleString("es-CL")}
            </div>
            <p className="mt-1 text-xs text-[var(--stone-500)]">
              Pendientes de scrapear
            </p>
            <div className="mt-3 border-t border-[var(--sand-200)]/60 pt-2 text-[11px] text-[var(--stone-500)]">
              Errores: <span className="tabular-nums font-semibold text-[var(--red-700)]">{f.scrape_errors}</span>
            </div>
          </div>

          {/* Step 3: Galería de Fotos */}
          <div className="rounded-[20px] border border-[var(--sand-200)] bg-[var(--paper)] p-4 elevation-l1">
            <div className="flex items-center justify-between gap-1 text-[11px] font-bold text-[var(--stone-500)]">
              <span>Etapa 3 · Imágenes</span>
              <span className="rounded-full bg-[var(--green-50)] px-2 py-0.5 text-[10px] font-bold text-[var(--green-700)]">
                {f.downloaded_images} OK
              </span>
            </div>
            <div className="mt-2 text-2xl font-black tabular-nums text-[var(--ink)]">
              {(f.pending_images + f.downloading_images).toLocaleString("es-CL")}
            </div>
            <p className="mt-1 text-xs text-[var(--stone-500)]">
              Pendientes en cola fotos
            </p>
            <div className="mt-3 border-t border-[var(--sand-200)]/60 pt-2 text-[11px] text-[var(--stone-500)]">
              Descargadas: <strong className="tabular-nums font-semibold text-[var(--ink)]">{f.downloaded_images}</strong> fotos
            </div>
          </div>

          {/* Step 4: RapidOCR */}
          <div className="rounded-[20px] border border-[var(--sand-200)] bg-[var(--paper)] p-4 elevation-l1">
            <div className="flex items-center justify-between gap-1 text-[11px] font-bold text-[var(--stone-500)]">
              <span>Etapa 4 · Cola OCR</span>
              {f.processing_ocr > 0 ? (
                <span className="rounded-full bg-[var(--yellow-100)] px-2 py-0.5 text-[10px] font-bold text-[var(--yellow-ink)] animate-pulse">
                  {f.processing_ocr} leyendo
                </span>
              ) : (
                <span className="rounded-full bg-[var(--sand-100)] px-2 py-0.5 text-[10px] text-[var(--stone-500)]">
                  Listos
                </span>
              )}
            </div>
            <div className="mt-2 text-2xl font-black tabular-nums text-[var(--ink)]">
              {(f.pending_ocr + f.processing_ocr).toLocaleString("es-CL")}
            </div>
            <p className="mt-1 text-xs text-[var(--stone-500)]">
              Esperando turno RapidOCR
            </p>
            <div className="mt-3 border-t border-[var(--sand-200)]/60 pt-2 text-[11px] text-[var(--stone-500)]">
              En proceso: <strong className="tabular-nums font-semibold text-[var(--ink)]">{f.processing_ocr}</strong>
            </div>
          </div>

          {/* Step 5: Completados OK */}
          <div className="rounded-[20px] border border-[var(--sand-200)] bg-[var(--paper)] p-4 elevation-l1">
            <div className="flex items-center justify-between gap-1 text-[11px] font-bold text-[var(--stone-500)]">
              <span>Etapa 5 · Tablas OK</span>
              <span className="rounded-full bg-[var(--green-50)] px-2 py-0.5 text-[10px] font-bold text-[var(--green-700)]">
                Finalizado
              </span>
            </div>
            <div className="mt-2 text-2xl font-black tabular-nums text-[var(--green-700)]">
              {f.ocr_done.toLocaleString("es-CL")}
            </div>
            <p className="mt-1 text-xs text-[var(--stone-500)]">
              Con tabla validada en DB
            </p>
            <div className="mt-3 border-t border-[var(--sand-200)]/60 pt-2 text-[11px] text-[var(--stone-500)]">
              Sin tabla: <span className="tabular-nums font-semibold text-[var(--stone-500)]">{f.no_table_found}</span>
            </div>
          </div>
        </div>
      </section>

      {/* 4. ACTIVE EXECUTION STRIP (If any item is active right now) */}
      {(data.activeItems.scrapingNow.length > 0 ||
        data.activeItems.downloadingNow.length > 0 ||
        data.activeItems.ocrNow.length > 0) && (
        <section className="grid gap-4 lg:grid-cols-3">
          <div className="rounded-[20px] border border-[var(--sand-200)] bg-[var(--paper)] p-4 elevation-l1">
            <h2 className="mb-3 flex items-center gap-1.5 text-xs font-bold text-[var(--ink)]">
              <AppIcon name="downloading" className="text-base text-[var(--yellow-ink)]" />
              Abriendo detalle ahora ({data.activeItems.scrapingNow.length})
            </h2>
            <ul className="space-y-2">
              {data.activeItems.scrapingNow.map((p: any) => (
                <li key={p.id} className="rounded-[12px] border border-[var(--sand-200)] bg-[var(--sand-100)] p-2.5 text-xs">
                  <Link href={`/products/${p.id}`} className="font-bold text-[var(--ink)] hover:text-[var(--yellow-ink)] hover:underline">
                    {p.name}
                  </Link>
                  <div className="mt-0.5 text-[11px] text-[var(--stone-500)]">SKU {p.sku}</div>
                </li>
              ))}
            </ul>
          </div>

          <div className="rounded-[20px] border border-[var(--sand-200)] bg-[var(--paper)] p-4 elevation-l1">
            <h2 className="mb-3 flex items-center gap-1.5 text-xs font-bold text-[var(--ink)]">
              <AppIcon name="image" className="text-base text-[var(--yellow-ink)]" />
              Descargando imágenes ({data.activeItems.downloadingNow.length})
            </h2>
            <ul className="space-y-2">
              {data.activeItems.downloadingNow.map((p: any) => (
                <li key={p.id} className="rounded-[12px] border border-[var(--sand-200)] bg-[var(--sand-100)] p-2.5 text-xs">
                  <Link href={`/products/${p.id}`} className="font-bold text-[var(--ink)] hover:text-[var(--yellow-ink)] hover:underline">
                    {p.name}
                  </Link>
                  <div className="mt-0.5 text-[11px] font-medium text-[var(--stone-500)]">
                    Descargadas: {p.downloaded_count}/{p.total_images} (foto #{p.active_position})
                  </div>
                </li>
              ))}
            </ul>
          </div>

          <div className="rounded-[20px] border border-[var(--sand-200)] bg-[var(--paper)] p-4 elevation-l1">
            <h2 className="mb-3 flex items-center gap-1.5 text-xs font-bold text-[var(--ink)]">
              <AppIcon name="document_scanner" className="text-base text-[var(--yellow-ink)]" />
              Ejecutando RapidOCR ({data.activeItems.ocrNow.length})
            </h2>
            <ul className="space-y-2">
              {data.activeItems.ocrNow.map((p: any) => (
                <li key={p.id} className="rounded-[12px] border border-[var(--sand-200)] bg-[var(--sand-100)] p-2.5 text-xs">
                  <Link href={`/products/${p.id}`} className="font-bold text-[var(--ink)] hover:text-[var(--yellow-ink)] hover:underline">
                    {p.name}
                  </Link>
                  <div className="mt-0.5 text-[11px] text-[var(--stone-500)]">SKU {p.sku}</div>
                </li>
              ))}
            </ul>
          </div>
        </section>
      )}

      {/* 5. QUEUES & LIVE EVENT LOG */}
      <section className="grid gap-6 lg:grid-cols-3">
        {/* Left 2 Cols: Queues table */}
        <div className="rounded-[24px] border border-[var(--sand-200)] bg-[var(--paper)] p-5 elevation-l1 lg:col-span-2">
          <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            {/* Tabs (Clay for active) */}
            <div role="tablist" aria-label="Colas del pipeline" className="no-scrollbar flex items-center gap-1.5 overflow-x-auto pb-1 sm:flex-wrap sm:pb-0">
              {(
                [
                  ["pendingDetails", `Pend. detalle (${f.pending_details})`, "schedule"],
                  ["pendingImages", `Cola imágenes (${data.queues.pendingImages.length})`, "photo_library"],
                  ["pendingOcr", `Listos OCR (${f.pending_ocr})`, "document_scanner"],
                  ["recentCompleted", "Recién terminados", "task_alt"],
                ] as [QueueTab, string, AppIconName][]
              ).map(([tabKey, label, iconName]) => (
                <button
                  key={tabKey}
                  role="tab"
                  aria-selected={activeTab === tabKey}
                  type="button"
                  onClick={() => setActiveTab(tabKey)}
                  className={`inline-flex shrink-0 items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-bold transition ${
                    activeTab === tabKey
                      ? "clay-yellow text-[var(--ink)]"
                      : "border border-[var(--sand-200)] bg-[var(--sand-100)] text-[var(--stone-500)] hover:bg-[var(--sand-200)] hover:text-[var(--ink)]"
                  }`}
                >
                  <AppIcon name={iconName} className="text-sm" />
                  {label}
                </button>
              ))}
            </div>

            {/* Filter input */}
            <div className="relative">
              <input
                type="text"
                value={filterText}
                onChange={(e) => setFilterText(e.target.value)}
                placeholder="Filtrar por nombre, marca o SKU…"
                className="w-full sm:w-60 rounded-full border border-[var(--sand-200)] bg-[var(--sand-100)] px-3.5 py-1.5 text-xs text-[var(--ink)] placeholder:text-[var(--stone-500)] focus:border-[var(--yellow-600)] focus:bg-[var(--paper)] focus:outline-none"
              />
            </div>
          </div>

          {/* Queue List Content */}
          <div className="max-h-[460px] overflow-auto divide-y divide-[var(--sand-200)]/70">
            {filteredQueueRows.length === 0 ? (
              <div className="py-12 text-center text-xs text-[var(--stone-500)]">
                <AppIcon name="inbox" className="mx-auto block text-3xl text-[var(--stone-500)]/40 mb-1" />
                No hay productos en esta cola en este momento.
              </div>
            ) : (
              filteredQueueRows.map((p: any) => (
                <div key={p.id} className="flex items-center justify-between gap-3 py-3 text-xs hover:bg-[var(--sand-100)]/40 px-2 rounded-[12px] transition">
                  <Link href={`/products/${p.id}`} prefetch={false} className="flex min-w-0 items-center gap-3 hover:underline">
                    {p.image_url ? (
                      <img
                        src={p.image_url}
                        alt={p.name}
                        width={40}
                        height={40}
                        loading="lazy"
                        decoding="async"
                        className="h-10 w-10 shrink-0 rounded-[12px] border border-[var(--sand-200)] bg-white object-contain p-0.5"
                      />
                    ) : (
                      <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-[12px] border border-[var(--sand-200)] bg-[var(--sand-100)] text-[var(--stone-500)]">
                        <AppIcon name="image_not_supported" className="text-lg" />
                      </span>
                    )}
                    <div className="min-w-0">
                      <div className="truncate font-bold text-[var(--ink)]">{p.name}</div>
                      <div className="text-[11px] text-[var(--stone-500)]">
                        {p.brand ? `${p.brand} · ` : ""}SKU <span className="font-mono">{p.sku}</span>
                      </div>
                    </div>
                  </Link>

                  <div className="shrink-0 text-right">
                    {activeTab === "pendingImages" && (
                      <span className="tabular-nums font-semibold text-[var(--stone-500)]">
                        {p.downloaded_count}/{p.total_images} imgs
                      </span>
                    )}
                    {activeTab === "pendingOcr" && (
                      <span className="tabular-nums font-semibold text-[var(--yellow-ink)]">
                        {p.downloaded_images} fotos descargadas
                      </span>
                    )}
                    {activeTab === "recentCompleted" && (
                      <div className="flex flex-col items-end">
                        {p.ocr_status === "done" ? (
                          <>
                            <span className="rounded-full bg-[var(--green-50)] border border-[var(--green-700)]/20 px-2 py-0.5 text-[10px] font-bold text-[var(--green-700)]">
                              OCR listo
                            </span>
                            {p.clp_per_gram_protein && (
                              <span className="mt-0.5 tabular-nums text-[11px] font-black text-[var(--ink)]">
                                ${Math.round(Number(p.clp_per_gram_protein))}/g prot
                              </span>
                            )}
                          </>
                        ) : (
                          <span className="rounded-full bg-[var(--sand-100)] border border-[var(--sand-200)] px-2 py-0.5 text-[10px] font-semibold text-[var(--stone-500)]">
                            Sin tabla
                          </span>
                        )}
                      </div>
                    )}
                    {activeTab === "pendingDetails" && p.price_current && (
                      <span className="tabular-nums font-bold text-[var(--ink)]">
                        ${Number(p.price_current).toLocaleString("es-CL")}
                      </span>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        {/* Right 1 Col: Live Event Bitácora */}
        <div className="rounded-[24px] border border-[var(--sand-200)] bg-[var(--paper)] p-5 elevation-l1">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="flex items-center gap-1.5 text-xs font-bold text-[var(--ink)]">
              <AppIcon name="history" className="text-base text-[var(--yellow-ink)]" />
              Bitácora en vivo
            </h2>
            <span className="tabular-nums font-mono text-[10px] text-[var(--stone-500)]">Chile</span>
          </div>

          <div className="max-h-[460px] space-y-2 overflow-auto pr-1">
            {data.recentEvents.length === 0 ? (
              <p className="py-8 text-center text-xs text-[var(--stone-500)]">
                Aún sin eventos registrados en este intervalo.
              </p>
            ) : (
              data.recentEvents.map((ev: any) => (
                <div
                  key={ev.id}
                  className="rounded-[14px] border border-[var(--sand-200)] bg-[var(--sand-100)]/70 p-2.5 text-xs hover:bg-[var(--sand-100)] transition"
                >
                  <div className="flex items-center justify-between gap-2 text-[10px]">
                    <span className="font-bold text-[var(--yellow-ink)] bg-[var(--yellow-100)] px-1.5 py-0.5 rounded-full">
                      {ev.lane}
                    </span>
                    <span className="font-mono text-[var(--stone-500)] tabular-nums">
                      {formatChileTime(ev.created_at)}
                    </span>
                  </div>
                  <p className="mt-1.5 font-medium text-[var(--ink)] leading-snug">
                    {ev.message}
                  </p>
                  {ev.product_name && (
                    <p className="mt-1 truncate text-[11px] text-[var(--stone-500)] font-semibold" title={ev.product_name}>
                      {ev.product_name}
                    </p>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      </section>
    </div>
  );
}
