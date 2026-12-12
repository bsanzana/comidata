"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import AppIcon from "@/components/AppIcon";
import { DEFAULT_PAGE_SIZE, PAGE_SIZE_OPTIONS } from "@/lib/pagination";

interface TablePaginationProps {
  total: number;
  page: number;
  pageSize: number;
  totalPages: number;
  pageParam?: string;
  limitParam?: string;
  itemLabel?: string;
}

function getVisiblePages(current: number, totalPages: number): (number | "ellipsis")[] {
  if (totalPages <= 7) {
    return Array.from({ length: totalPages }, (_, i) => i + 1);
  }

  const pages: (number | "ellipsis")[] = [1];
  const start = Math.max(2, current - 1);
  const end = Math.min(totalPages - 1, current + 1);

  if (start > 2) pages.push("ellipsis");
  for (let p = start; p <= end; p++) pages.push(p);
  if (end < totalPages - 1) pages.push("ellipsis");
  pages.push(totalPages);

  return pages;
}

export default function TablePagination({
  total,
  page,
  pageSize,
  totalPages,
  pageParam = "page",
  limitParam = "limit",
  itemLabel = "registros",
}: TablePaginationProps) {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();

  const buildHref = (targetPage: number, targetLimit = pageSize) => {
    const params = new URLSearchParams(searchParams.toString());
    if (targetLimit === DEFAULT_PAGE_SIZE) {
      params.delete(limitParam);
    } else {
      params.set(limitParam, String(targetLimit));
    }
    if (targetPage <= 1) {
      params.delete(pageParam);
    } else {
      params.set(pageParam, String(targetPage));
    }
    const qs = params.toString();
    return qs ? `${pathname}?${qs}` : pathname;
  };

  const handlePageSizeChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    const nextLimit = Number(e.target.value);
    router.push(buildHref(1, nextLimit));
  };

  const start = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const end = Math.min(page * pageSize, total);
  const visiblePages = getVisiblePages(page, totalPages);

  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--sand-200)] bg-[var(--sand-100)] px-4 py-3 text-xs text-[var(--stone-500)]">
      <div className="flex flex-wrap items-center gap-4">
        <span>
          {total === 0 ? (
            `0 ${itemLabel}`
          ) : (
            <>
              Mostrando <strong className="tabular-nums font-semibold text-[var(--ink)]">{start}–{end}</strong> de{" "}
              <strong className="tabular-nums font-semibold text-[var(--ink)]">{total.toLocaleString("es-CL")}</strong> {itemLabel}
            </>
          )}
        </span>

        <label className="flex items-center gap-2">
          <span>Mostrar:</span>
          <select
            aria-label="Registros por página"
            value={pageSize}
            onChange={handlePageSizeChange}
            className="rounded-full border border-[var(--sand-200)] bg-[var(--paper)] px-3 py-1 text-xs font-medium text-[var(--ink)] focus:border-[var(--yellow-600)] focus:outline-none"
          >
            {PAGE_SIZE_OPTIONS.map((opt) => (
              <option key={opt} value={opt}>
                {opt}
              </option>
            ))}
          </select>
        </label>
      </div>

      {totalPages > 1 && (
        <nav aria-label="Paginación" className="w-full sm:w-auto">
          {/* Mobile compact pagination */}
          <div className="flex items-center justify-between gap-2 sm:hidden">
            {page <= 1 ? (
              <span className="inline-flex min-h-[38px] items-center gap-1 rounded-full border border-[var(--sand-200)] bg-[var(--paper)]/50 px-3.5 py-1.5 font-medium text-[var(--stone-500)]/50 cursor-not-allowed">
                <AppIcon name="chevron_left" className="text-base" />
                Anterior
              </span>
            ) : (
              <Link
                href={buildHref(page - 1)}
                prefetch={false}
                className="inline-flex min-h-[38px] items-center gap-1 rounded-full border border-[var(--sand-200)] bg-[var(--paper)] px-3.5 py-1.5 font-semibold text-[var(--ink)] hover:bg-[var(--sand-100)]"
              >
                <AppIcon name="chevron_left" className="text-base" />
                Anterior
              </Link>
            )}

            <span className="tabular-nums text-xs font-semibold text-[var(--ink)]">
              Pág. {page} / {totalPages}
            </span>

            {page >= totalPages ? (
              <span className="inline-flex min-h-[38px] items-center gap-1 rounded-full border border-[var(--sand-200)] bg-[var(--paper)]/50 px-3.5 py-1.5 font-medium text-[var(--stone-500)]/50 cursor-not-allowed">
                Siguiente
                <AppIcon name="chevron_right" className="text-base" />
              </span>
            ) : (
              <Link
                href={buildHref(page + 1)}
                prefetch={false}
                className="inline-flex min-h-[38px] items-center gap-1 rounded-full border border-[var(--sand-200)] bg-[var(--paper)] px-3.5 py-1.5 font-semibold text-[var(--ink)] hover:bg-[var(--sand-100)]"
              >
                Siguiente
                <AppIcon name="chevron_right" className="text-base" />
              </Link>
            )}
          </div>

          {/* Tablet/Desktop numbered pagination */}
          <div className="hidden items-center gap-1.5 sm:flex">
            {page <= 1 ? (
              <span className="inline-flex items-center gap-1 rounded-full border border-[var(--sand-200)] bg-[var(--paper)]/50 px-3 py-1 font-medium text-[var(--stone-500)]/50 cursor-not-allowed">
                <AppIcon name="chevron_left" className="text-sm" />
                Anterior
              </span>
            ) : (
              <Link
                href={buildHref(page - 1)}
                prefetch={false}
                className="inline-flex items-center gap-1 rounded-full border border-[var(--sand-200)] bg-[var(--paper)] px-3 py-1 font-medium text-[var(--ink)] hover:border-[var(--stone-500)] hover:bg-[var(--sand-100)] transition"
              >
                <AppIcon name="chevron_left" className="text-sm" />
                Anterior
              </Link>
            )}

            <div className="flex items-center gap-1">
              {visiblePages.map((item, i) =>
                item === "ellipsis" ? (
                  <span key={`ellipsis-${i}`} className="px-1 text-[var(--stone-500)]">
                    …
                  </span>
                ) : item === page ? (
                  <span
                    key={item}
                    aria-current="page"
                    className="clay-yellow inline-flex min-w-8 items-center justify-center rounded-full px-2.5 py-1 text-xs font-bold tabular-nums text-[var(--ink)]"
                  >
                    {item}
                  </span>
                ) : (
                  <Link
                    key={item}
                    href={buildHref(item)}
                    prefetch={false}
                    className="inline-flex min-w-8 items-center justify-center rounded-full border border-[var(--sand-200)] bg-[var(--paper)] px-2.5 py-1 font-medium tabular-nums text-[var(--ink)] hover:border-[var(--stone-500)] hover:bg-[var(--sand-100)] transition"
                  >
                    {item}
                  </Link>
                )
              )}
            </div>

            {page >= totalPages ? (
              <span className="inline-flex items-center gap-1 rounded-full border border-[var(--sand-200)] bg-[var(--paper)]/50 px-3 py-1 font-medium text-[var(--stone-500)]/50 cursor-not-allowed">
                Siguiente
                <AppIcon name="chevron_right" className="text-sm" />
              </span>
            ) : (
              <Link
                href={buildHref(page + 1)}
                prefetch={false}
                className="inline-flex items-center gap-1 rounded-full border border-[var(--sand-200)] bg-[var(--paper)] px-3 py-1 font-medium text-[var(--ink)] hover:border-[var(--stone-500)] hover:bg-[var(--sand-100)] transition"
              >
                Siguiente
                <AppIcon name="chevron_right" className="text-sm" />
              </Link>
            )}
          </div>
        </nav>
      )}
    </div>
  );
}
