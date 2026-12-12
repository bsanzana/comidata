"use client";

import { useMemo, useState } from "react";
import { formatCLP } from "@/lib/protein-format";

export interface PriceHistoryPoint {
  id: number;
  price_current: number;
  price_normal: number | null;
  in_stock: boolean | null;
  recorded_at: string;
}

export interface PriceStats60dSummary {
  avg_price_60d: number | null;
  median_price_60d: number | null;
  time_weighted_avg_60d: number | null;
  min_price_60d: number | null;
  max_price_60d: number | null;
  observations_60d: number;
  days_observed_60d: number;
  discount_vs_median_pct: number | null;
  is_real_deal: boolean;
  is_inflated_discount: boolean;
}

export default function PriceHistoryChart({
  history,
  stats,
}: {
  history: PriceHistoryPoint[];
  stats: PriceStats60dSummary | null;
}) {
  const ordered = useMemo(
    () =>
      [...history]
        .filter((h) => Number(h.price_current) > 0)
        .sort((a, b) => new Date(a.recorded_at).getTime() - new Date(b.recorded_at).getTime()),
    [history]
  );

  const [activeIdx, setActiveIdx] = useState<number | null>(null);

  if (ordered.length === 0) {
    return (
      <div className="rounded-[12px] bg-[#F5F1EA] p-4 text-sm text-[#6E675D]">
        Aún no hay observaciones suficientes en el historial de precios.
      </div>
    );
  }

  const width = 640;
  const height = 210;
  const padL = 58;
  const padR = 16;
  const padT = 18;
  const padB = 30;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;

  const prices = ordered.map((p) => Number(p.price_current));
  const medianVal = stats?.median_price_60d ? Number(stats.median_price_60d) : null;
  const allY = medianVal ? [...prices, medianVal] : prices;
  const rawMin = Math.min(...allY);
  const rawMax = Math.max(...allY);
  const span = Math.max(rawMax - rawMin, Math.max(rawMax * 0.1, 100));
  const yMin = Math.max(0, rawMin - span * 0.15);
  const yMax = rawMax + span * 0.15;

  const tMin = new Date(ordered[0].recorded_at).getTime();
  const tMax = Math.max(new Date(ordered[ordered.length - 1].recorded_at).getTime(), tMin + 1);

  const xFor = (t: number) =>
    ordered.length === 1 ? padL + plotW / 2 : padL + ((t - tMin) / (tMax - tMin)) * plotW;
  const yFor = (val: number) => padT + (1 - (val - yMin) / Math.max(1, yMax - yMin)) * plotH;

  // Step path (matches how supermarket prices stay constant until changed)
  const stepPath = ordered
    .map((pt, idx) => {
      const x = xFor(new Date(pt.recorded_at).getTime());
      const y = yFor(Number(pt.price_current));
      if (idx === 0) return `M ${x.toFixed(1)} ${y.toFixed(1)}`;
      const prevY = yFor(Number(ordered[idx - 1].price_current));
      return `L ${x.toFixed(1)} ${prevY.toFixed(1)} L ${x.toFixed(1)} ${y.toFixed(1)}`;
    })
    .join(" ");

  const activePoint = activeIdx !== null ? ordered[activeIdx] : ordered[ordered.length - 1];
  const medianY = medianVal !== null ? yFor(medianVal) : null;

  return (
    <div className="space-y-3">
      {stats && (
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          <div className="rounded-[12px] bg-[#F5F1EA] px-3 py-2">
            <div className="text-xs font-medium text-[#6E675D]">Mediana 60 días</div>
            <div className="tabular-nums text-sm font-semibold text-[#1F1C17]">
              {formatCLP(stats.median_price_60d)}
            </div>
          </div>
          <div className="rounded-[12px] bg-[#F5F1EA] px-3 py-2">
            <div className="text-xs font-medium text-[#6E675D]">Mínimo 60 días</div>
            <div className="tabular-nums text-sm font-semibold text-[#146C35]">
              {formatCLP(stats.min_price_60d)}
            </div>
          </div>
          <div className="rounded-[12px] bg-[#F5F1EA] px-3 py-2">
            <div className="text-xs font-medium text-[#6E675D]">Máximo 60 días</div>
            <div className="tabular-nums text-sm font-semibold text-[#1F1C17]">
              {formatCLP(stats.max_price_60d)}
            </div>
          </div>
          <div className="rounded-[12px] bg-[#F5F1EA] px-3 py-2">
            <div className="text-xs font-medium text-[#6E675D]">Historial</div>
            <div className="tabular-nums text-sm font-semibold text-[#1F1C17]">
              {stats.days_observed_60d} d ({stats.observations_60d} reg.)
            </div>
          </div>
        </div>
      )}

      <div className="rounded-[12px] border border-[#E8E2D8] bg-white p-3">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs text-[#6E675D]">
          <span className="tabular-nums font-medium text-[#1F1C17]">
            {new Date(activePoint.recorded_at).toLocaleDateString("es-CL", {
              day: "2-digit",
              month: "short",
              year: "numeric",
            })}
            : {formatCLP(activePoint.price_current)}
            {activePoint.price_normal && activePoint.price_normal > activePoint.price_current
              ? ` (normal ${formatCLP(activePoint.price_normal)})`
              : ""}
          </span>
          {medianVal !== null && (
            <span className="inline-flex items-center gap-1.5 text-xs text-[#146C35]">
              <span className="inline-block h-0.5 w-4 border-t-2 border-dashed border-[#146C35]" />
              Mediana 60d: {formatCLP(medianVal)}
            </span>
          )}
        </div>

        <svg
          viewBox={`0 0 ${width} ${height}`}
          className="h-44 w-full overflow-visible sm:h-48"
          role="img"
          aria-label="Gráfico de historial de precios"
        >
          {/* Horizontal grid lines */}
          {[0, 0.5, 1].map((frac) => {
            const val = yMin + (yMax - yMin) * (1 - frac);
            const y = padT + plotH * frac;
            return (
              <g key={frac}>
                <line x1={padL} y1={y} x2={width - padR} y2={y} stroke="#E8E2D8" strokeWidth="1" />
                <text
                  x={padL - 8}
                  y={y + 4}
                  textAnchor="end"
                  fill="#6E675D"
                  fontSize="12"
                  className="tabular-nums"
                >
                  {formatCLP(val)}
                </text>
              </g>
            );
          })}

          {/* Median reference line */}
          {medianY !== null && (
            <line
              x1={padL}
              y1={medianY}
              x2={width - padR}
              y2={medianY}
              stroke="#146C35"
              strokeWidth="1.5"
              strokeDasharray="5 4"
            />
          )}

          {/* Step line */}
          <path d={stepPath} fill="none" stroke="#1F1C17" strokeWidth="2.25" strokeLinejoin="round" />

          {/* Interactive points (hover + tap) */}
          {ordered.map((pt, idx) => {
            const x = xFor(new Date(pt.recorded_at).getTime());
            const y = yFor(Number(pt.price_current));
            const isSelected = activeIdx === idx || (activeIdx === null && idx === ordered.length - 1);
            return (
              <g
                key={pt.id}
                onMouseEnter={() => setActiveIdx(idx)}
                onClick={() => setActiveIdx(idx)}
                className="cursor-pointer"
              >
                <circle cx={x} cy={y} r={14} fill="transparent" />
                <circle
                  cx={x}
                  cy={y}
                  r={isSelected ? 5.5 : 3.5}
                  fill={isSelected ? "#FFB800" : "#1F1C17"}
                  stroke="#1F1C17"
                  strokeWidth={isSelected ? 2 : 0}
                />
              </g>
            );
          })}

          {/* X-axis start & end dates */}
          <text x={padL} y={height - 6} fill="#6E675D" fontSize="12">
            {new Date(ordered[0].recorded_at).toLocaleDateString("es-CL", { day: "2-digit", month: "short" })}
          </text>
          <text x={width - padR} y={height - 6} textAnchor="end" fill="#6E675D" fontSize="11">
            {new Date(ordered[ordered.length - 1].recorded_at).toLocaleDateString("es-CL", {
              day: "2-digit",
              month: "short",
            })}
          </text>
        </svg>
      </div>
    </div>
  );
}
