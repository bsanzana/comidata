export const PAGE_SIZE_OPTIONS = [5, 10, 15, 50, 100] as const;
export type PageSizeOption = (typeof PAGE_SIZE_OPTIONS)[number];
export const DEFAULT_PAGE_SIZE: PageSizeOption = 15;

export function parsePaginationParams(
  sp: { page?: string; limit?: string },
  defaultLimit: PageSizeOption = DEFAULT_PAGE_SIZE
): { page: number; pageSize: PageSizeOption } {
  const parsedLimit = Number(sp.limit);
  const pageSize = (PAGE_SIZE_OPTIONS as readonly number[]).includes(parsedLimit)
    ? (parsedLimit as PageSizeOption)
    : defaultLimit;

  const parsedPage = Number(sp.page);
  const page = Number.isFinite(parsedPage) && parsedPage >= 1 ? Math.floor(parsedPage) : 1;

  return { page, pageSize };
}
