"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import AppIcon from "@/components/AppIcon";

export interface LivePipelineData {
  serverTime: string;
  timezone: string;
  workers: any[];
  funnel: {
    total_products: number;
    pending_details: number;
    fetching_details: number;
    details_ok: number;
    scrape_errors: number;
    pending_ocr: number;
    processing_ocr: number;
    ocr_done: number;
    no_table_found: number;
    total_images: number;
    pending_images: number;
    downloading_images: number;
    downloaded_images: number;
    failed_images: number;
  };
  activeItems: {
    scrapingNow: any[];
    downloadingNow: any[];
    ocrNow: any[];
  };
  queues: {
    pendingDetails: any[];
    pendingImages: any[];
    pendingOcr: any[];
    recentCompleted: any[];
  };
  recentEvents: any[];
}

function formatCountdown(cooldownUntil: string | null | undefined, nowMs: number): string | null {
  if (!cooldownUntil) return null;
  const diffSec = Math.ceil((new Date(cooldownUntil).getTime() - nowMs) / 1000);
  if (diffSec <= 0) return null;
  const m = Math.floor(diffSec / 60);
  const s = diffSec % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export default function LiveStatusStrip({ initialData }: { initialData: LivePipelineData }) {
  const [data, setData] = useState<LivePipelineData>(initialData);
  const [nowMs, setNowMs] = useState<number>(() => Date.now());
  const inFlightRef = useRef(false);

  useEffect(() => {
    let active = true;
    const poll = async () => {
      if (inFlightRef.current) return;
      if (typeof document !== "undefined" && document.visibilityState !== "visible") return;
      inFlightRef.current = true;
      try {
        const res = await fetch("/api/pipeline/live?limit=5", { cache: "no-store" });
        if (res.ok && active) {
          const json = (await res.json()) as LivePipelineData;
          setData(json);
        }
      } catch {
        // ignore transient polling error
      } finally {
        inFlightRef.current = false;
      }
    };
    const pollTimer = setInterval(poll, 8000);
    const tickTimer = setInterval(() => {
      if (typeof document === "undefined" || document.visibilityState === "visible") {
        setNowMs(Date.now());
      }
    }, 1000);
    const onVisibility = () => {
      if (document.visibilityState === "visible") {
        setNowMs(Date.now());
        void poll();
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      active = false;
      clearInterval(pollTimer);
      clearInterval(tickTimer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, []);

  const f = data.funnel;

  return (
    <section className="grid gap-4 md:grid-cols-4">
      <div className="rounded-[20px] border border-[var(--sand-200)] bg-[var(--paper)] p-4 elevation-l1">
        <p className="text-xs font-semibold text-[var(--stone-500)]">Productos descubiertos</p>
        <p className="mt-1 text-2xl font-black tabular-nums text-[var(--ink)]">{f.total_products.toLocaleString("es-CL")}</p>
        <p className="mt-1 text-xs text-[var(--stone-500)]">
          Pendientes detalle: <span className="tabular-nums font-bold text-[var(--ink)]">{f.pending_details}</span>
          {f.fetching_details > 0 && (
            <span className="ml-1.5 tabular-nums font-semibold text-[var(--yellow-ink)]">({f.fetching_details} abriendo)</span>
          )}
        </p>
      </div>

      <div className="rounded-[20px] border border-[var(--sand-200)] bg-[var(--paper)] p-4 elevation-l1">
        <p className="text-xs font-semibold text-[var(--stone-500)]">Tablas nutricionales (OCR)</p>
        <p className="mt-1 text-2xl font-black tabular-nums text-[var(--green-700)]">{f.ocr_done.toLocaleString("es-CL")}</p>
        <p className="mt-1 text-xs text-[var(--stone-500)]">
          En cola OCR: <span className="tabular-nums font-bold text-[var(--ink)]">{f.pending_ocr}</span> · Sin tabla: <span className="tabular-nums font-bold text-[var(--stone-500)]">{f.no_table_found}</span>
        </p>
      </div>

      <div className="rounded-[20px] border border-[var(--sand-200)] bg-[var(--paper)] p-4 elevation-l1 md:col-span-2">
        <div className="mb-2 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="inline-block h-2.5 w-2.5 animate-pulse rounded-full bg-[var(--green-500)]" />
            <p className="text-xs font-bold text-[var(--ink)]">Estado en vivo del worker</p>
          </div>
          <Link
            href="/proceso"
            prefetch={false}
            className="inline-flex items-center gap-1 text-xs font-bold text-[var(--yellow-ink)] hover:underline"
          >
            Ver proceso en vivo
            <AppIcon name="arrow_forward" className="text-sm" />
          </Link>
        </div>

        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
          {data.workers.length === 0 ? (
            <p className="text-xs text-[var(--stone-500)]">Worker aún sin heartbeat registrado.</p>
          ) : (
            data.workers.map((w: any) => {
              const countdown =
                w.state === "paused_blocked" || w.state === "paused_rate_limit"
                  ? formatCountdown(w.cooldown_until, nowMs)
                  : null;
              return (
                <div key={w.worker_name} className="rounded-[12px] border border-[var(--sand-200)] bg-[var(--sand-100)] p-2.5">
                  <div className="flex items-center justify-between gap-1">
                    <span className="truncate text-xs font-bold text-[var(--ink)]">{w.worker_name}</span>
                    <span
                      className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-bold ${
                        w.state === "paused_blocked" || w.state === "error"
                          ? "bg-[var(--red-50)] text-[var(--red-700)] border border-[var(--red-700)]/20"
                          : w.state === "paused_rate_limit"
                          ? "bg-[var(--yellow-100)] text-[var(--yellow-ink)] border border-[var(--yellow-500)]/30"
                          : w.state === "idle"
                          ? "bg-[var(--paper)] text-[var(--stone-500)] border border-[var(--sand-200)]"
                          : "bg-[var(--green-50)] text-[var(--green-700)] border border-[var(--green-700)]/20"
                      }`}
                    >
                      {countdown ? `${w.state} (${countdown})` : w.state}
                    </span>
                  </div>
                  <p className="mt-1 truncate text-[11px] text-[var(--stone-500)]" title={w.current_task || ""}>
                    {w.current_product_name || w.current_task || "—"}
                  </p>
                </div>
              );
            })
          )}
        </div>
      </div>
    </section>
  );
}
