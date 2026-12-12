import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import {
  getAlertsFeed,
  markAlertRead,
  markAllAlertsRead,
  type AlertFilterType,
} from "@/app/actions";
import TablePagination from "@/components/TablePagination";
import AppIcon, { type AppIconName } from "@/components/AppIcon";
import Fluent3DIcon from "@/components/Fluent3DIcon";
import SupermarketIcon, { SupermarketBadge } from "@/components/SupermarketIcon";
import { formatCLP, formatClpPerGram } from "@/lib/protein-format";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Alertas Económicas y Reduflación",
  description:
    "Monitoreo de bajas reales de precios frente a la mediana de 60 días, alertas de reduflación de envase o proteína y cambios de catálogo en supermercados chilenos.",
};

const VALID_TYPES: AlertFilterType[] = ["all", "deals", "shrinkflation", "catalog"];

export default async function AlertsPage({
  searchParams,
}: {
  searchParams: Promise<{ type?: string; unread?: string; page?: string }>;
}) {
  const sp = await searchParams;
  const filterType: AlertFilterType = VALID_TYPES.includes(sp.type as AlertFilterType)
    ? (sp.type as AlertFilterType)
    : "all";
  const onlyUnread = sp.unread === "1";
  const page = Math.max(1, Number(sp.page || 1) || 1);

  const feed = await getAlertsFeed(filterType, onlyUnread, page, 20);

  const buildTabHref = (type: AlertFilterType) => {
    const qs = new URLSearchParams();
    if (type !== "all") qs.set("type", type);
    if (onlyUnread) qs.set("unread", "1");
    const s = qs.toString();
    return s ? `/alertas?${s}` : "/alertas";
  };

  return (
    <div className="space-y-6">
      <section className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[24px] font-bold leading-[30px] text-[#1F1C17]">Alertas</h1>
          <p className="mt-1 text-sm text-[#6E675D]">
            Bajas reales frente a 60 días, reduflación de envase o proteína y productos caídos.
          </p>
        </div>

        <form action={markAllAlertsRead}>
          <button
            type="submit"
            className="clay-yellow inline-flex min-h-[44px] items-center gap-1.5 rounded-full px-4 text-[13px] font-semibold text-[#1F1C17]"
          >
            <AppIcon name="done_all" className="text-[18px]" />
            <span>Marcar todas leídas</span>
          </button>
        </form>
      </section>

      {/* Filter Chips */}
      <section className="no-scrollbar -mx-3.5 flex items-center gap-2 overflow-x-auto px-3.5 pb-1 sm:mx-0 sm:flex-wrap sm:px-0">
        {(
          [
            { key: "all", label: "Todas" },
            { key: "deals", label: "Bajas reales" },
            { key: "shrinkflation", label: "Reduflación" },
            { key: "catalog", label: "Catálogo y caídos" },
          ] as const
        ).map((tab) => {
          const active = filterType === tab.key;
          return (
            <Link
              key={tab.key}
              href={buildTabHref(tab.key)}
              prefetch={false}
              className={`inline-flex min-h-[40px] shrink-0 items-center rounded-full px-4 text-[13px] font-semibold ${
                active
                  ? "clay-yellow text-[#1F1C17]"
                  : "border border-[#E8E2D8] bg-[#FFFFFF] text-[#6E675D] hover:text-[#1F1C17]"
              }`}
            >
              {tab.label}
            </Link>
          );
        })}

        <Link
          href={onlyUnread ? buildTabHref(filterType).replace(/[?&]unread=1/, "") : `${buildTabHref(filterType)}${buildTabHref(filterType).includes("?") ? "&" : "?"}unread=1`}
          prefetch={false}
          className={`inline-flex min-h-[40px] shrink-0 items-center rounded-full px-4 text-[13px] font-semibold ${
            onlyUnread
              ? "bg-[#FFF1C2] text-[#1F1C17]"
              : "bg-[#F5F1EA] text-[#6E675D] hover:text-[#1F1C17]"
          }`}
        >
          Solo no leídas
        </Link>
      </section>

      {/* Alerts List */}
      {feed.rows.length === 0 ? (
        <section className="elevation-l1 rounded-[28px] border border-[#E8E2D8] bg-[#FFF8E7] p-8 text-center">
          <div className="mx-auto mb-3 inline-flex h-16 w-16 items-center justify-center rounded-full bg-[#FFF1C2]">
            <Fluent3DIcon name="bell" size={40} />
          </div>
          <p className="text-[16px] font-semibold text-[#1F1C17]">
            Hoy no hay bajas reales ni alertas pendientes en esta vista.
          </p>
          <p className="mt-1 text-sm text-[#6E675D]">
            Te avisaremos cuando un precio baje de su promedio de 60 días o detectemos reduflación.
          </p>
        </section>
      ) : (
        <section className="space-y-3">
          {feed.rows.map((a: any) => {
            const isDeal = a.alert_type === "real_deal" || a.alert_type === "all_time_low_60d";
            const isShrink =
              a.alert_type === "shrinkflation_net" || a.alert_type === "shrinkflation_protein";
            const badgeStyle = isDeal
              ? "bg-[#E6F7EC] text-[#146C35]"
              : isShrink || a.alert_type === "delisted"
              ? "bg-[#FDECEA] text-[#B42318]"
              : "bg-[#FFF1C2] text-[#7A5200]";
            const badgeIcon: AppIconName = isDeal
              ? "trending_down"
              : isShrink
              ? "warning"
              : a.alert_type === "delisted"
              ? "link_off"
              : "autorenew";
            const badgeText = isDeal
              ? "Baja real"
              : a.alert_type === "shrinkflation_net"
              ? "Reduflación envase"
              : a.alert_type === "shrinkflation_protein"
              ? "Reduflación proteína"
              : a.alert_type === "delisted"
              ? "Producto caído"
              : "Disponible nuevamente";

            return (
              <article
                key={a.id}
                className={`elevation-l1 flex flex-col gap-3 rounded-[20px] border p-4 sm:flex-row sm:items-center sm:justify-between ${
                  a.is_read
                    ? "border-[#E8E2D8] bg-[#FFFFFF]"
                    : "border-[#FFB800] bg-[#FFF8E7]/60"
                }`}
              >
                <div className="flex items-start gap-3">
                  {a.image_url ? (
                    <img
                      src={a.image_url}
                      alt={a.product_name}
                      width={56}
                      height={56}
                      loading="lazy"
                      decoding="async"
                      className="h-14 w-14 shrink-0 rounded-[12px] border border-[#E8E2D8] bg-[#FFFFFF] object-contain p-1"
                    />
                  ) : (
                    <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-[12px] border border-[#E8E2D8] bg-[#FFF8E7]">
                      <Fluent3DIcon name={isDeal ? "trophy" : "bell"} size={32} />
                    </div>
                  )}
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold ${badgeStyle}`}
                      >
                        <AppIcon name={badgeIcon} className="text-[15px]" />
                        <span>{badgeText}</span>
                      </span>
                      <SupermarketBadge nameOrSlug={a.supermarket_name} size={13} />
                      <span className="text-xs text-[#6E675D]">
                        {new Date(a.created_at).toLocaleString("es-CL")}
                      </span>
                    </div>
                    <div className="text-[15px] font-semibold text-[#1F1C17]">{a.title}</div>
                    <div className="tabular-nums flex flex-wrap items-center gap-3 text-xs text-[#6E675D]">
                      <span>Precio actual: {formatCLP(a.price_current)}</span>
                      {a.clp_per_gram_protein !== null && (
                        <span>{formatClpPerGram(a.clp_per_gram_protein)}/g prot</span>
                      )}
                    </div>
                  </div>
                </div>

                <div className="flex shrink-0 flex-wrap items-center gap-2 sm:flex-nowrap">
                  {!a.is_read && (
                    <form
                      action={async () => {
                        "use server";
                        await markAlertRead(Number(a.id));
                      }}
                      className="flex-1 sm:flex-none"
                    >
                      <button
                        type="submit"
                        className="inline-flex min-h-[40px] w-full items-center justify-center rounded-full bg-[#F5F1EA] px-3.5 text-xs font-semibold text-[#6E675D] hover:text-[#1F1C17] sm:w-auto"
                      >
                        Marcar leída
                      </button>
                    </form>
                  )}
                  <Link
                    href={`/products/${a.product_id}`}
                    prefetch={false}
                    className="clay-yellow inline-flex min-h-[40px] flex-1 items-center justify-center rounded-full px-4 text-[13px] font-semibold text-[#1F1C17] sm:flex-none"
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
          total={feed.total}
          page={feed.page}
          pageSize={feed.pageSize}
          totalPages={feed.totalPages}
          itemLabel="alertas"
        />
      </Suspense>
    </div>
  );
}
