"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import AppIcon, { type AppIconName } from "@/components/AppIcon";

interface HeaderNavProps {
  unreadAlerts: number;
}

const NAV_ITEMS: ReadonlyArray<{ href: string; label: string; icon: AppIconName }> = [
  { href: "/", label: "Comparar", icon: "compare_arrows" },
  { href: "/canasta", label: "Canasta", icon: "shopping_cart" },
  { href: "/alertas", label: "Alertas", icon: "notifications" },
  { href: "/auditoria", label: "Auditoría", icon: "fact_check" },
  { href: "/proceso", label: "Proceso", icon: "sync" },
];

/**
 * Header navigation with desktop pill bar and fixed mobile bottom navigation bar.
 */
export default function HeaderNav({ unreadAlerts }: HeaderNavProps) {
  const pathname = usePathname();

  const isRouteActive = (href: string) =>
    href === "/" ? pathname === "/" || pathname.startsWith("/products") : pathname.startsWith(href);

  return (
    <>
      {/* Desktop & tablet navigation */}
      <nav aria-label="Navegación principal" className="hidden items-center gap-2 text-[13px] font-semibold sm:flex">
        {NAV_ITEMS.map((item) => {
          const isActive = isRouteActive(item.href);

          return (
            <Link
              key={item.href}
              href={item.href}
              prefetch={false}
              className={`relative inline-flex min-h-[40px] items-center gap-1.5 rounded-full px-3.5 py-2 transition-colors ${
                isActive
                  ? "clay-yellow text-[#1F1C17]"
                  : "bg-[#F5F1EA] text-[#6E675D] hover:bg-[#FFF1C2] hover:text-[#1F1C17]"
              }`}
            >
              <AppIcon name={item.icon} filled={isActive} className="text-[18px]" />
              <span>{item.label}</span>
              {item.href === "/alertas" && unreadAlerts > 0 && (
                <span
                  className={`tabular-nums rounded-full px-1.5 py-0.5 text-[11px] font-bold ${
                    isActive ? "bg-[#FFFFFF] text-[#1F1C17]" : "bg-[#FFB800] text-[#1F1C17]"
                  }`}
                >
                  {unreadAlerts > 99 ? "99+" : unreadAlerts}
                </span>
              )}
            </Link>
          );
        })}
      </nav>

      {/* Mobile compact quick-alert link in top header */}
      <div className="flex items-center gap-2 sm:hidden">
        <Link
          href="/alertas"
          prefetch={false}
          aria-label="Alertas"
          className="relative inline-flex h-10 w-10 items-center justify-center rounded-full bg-[#F5F1EA] text-[#1F1C17]"
        >
          <AppIcon name="notifications" className="text-[20px]" />
          {unreadAlerts > 0 && (
            <span className="tabular-nums absolute -right-1 -top-1 rounded-full bg-[#FFB800] px-1.5 py-0.5 text-[10px] font-bold text-[#1F1C17] ring-2 ring-[#FFFFFF]">
              {unreadAlerts > 99 ? "99+" : unreadAlerts}
            </span>
          )}
        </Link>
      </div>

      {/* Mobile fixed bottom navigation */}
      <nav
        aria-label="Navegación móvil"
        className="fixed inset-x-0 bottom-0 z-40 grid grid-cols-5 border-t border-[#E8E2D8] bg-[#FFFFFF]/95 px-2 pb-[env(safe-area-inset-bottom)] pt-1.5 backdrop-blur sm:hidden"
      >
        {NAV_ITEMS.map((item) => {
          const isActive = isRouteActive(item.href);

          return (
            <Link
              key={item.href}
              href={item.href}
              prefetch={false}
              className={`relative flex min-h-[48px] flex-col items-center justify-center gap-0.5 rounded-[14px] px-1 py-1 text-[11px] font-semibold transition-colors ${
                isActive ? "text-[#1F1C17]" : "text-[#6E675D]"
              }`}
            >
              <span
                className={`inline-flex h-7 w-12 items-center justify-center rounded-full ${
                  isActive ? "clay-yellow text-[#1F1C17]" : ""
                }`}
              >
                <AppIcon name={item.icon} filled={isActive} className="text-[20px]" />
              </span>
              <span className="truncate">{item.label}</span>
              {item.href === "/alertas" && unreadAlerts > 0 && (
                <span className="tabular-nums absolute right-3 top-1 rounded-full bg-[#FFB800] px-1.5 py-0.2 text-[10px] font-bold text-[#1F1C17] ring-1 ring-[#FFFFFF]">
                  {unreadAlerts > 99 ? "99+" : unreadAlerts}
                </span>
              )}
            </Link>
          );
        })}
      </nav>
    </>
  );
}