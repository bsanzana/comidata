/**
 * Skeleton matching the product comparison card grid (design.md Section 9).
 */
export default function RankingSkeleton({ count = 6 }: { count?: number }) {
  return (
    <div className="space-y-4">
      <div className="flex items-baseline justify-between gap-2">
        <div className="h-6 w-44 animate-pulse rounded-full bg-[#F5F1EA] motion-reduce:animate-none" />
        <div className="h-4 w-24 animate-pulse rounded-full bg-[#F5F1EA] motion-reduce:animate-none" />
      </div>

      <section className="grid gap-3 md:grid-cols-2">
        {Array.from({ length: count }).map((_, idx) => (
          <div
            key={idx}
            className="elevation-l1 flex flex-col justify-between gap-3 rounded-[20px] border border-[#E8E2D8] bg-[#FFFFFF] p-4"
          >
            <div className="flex items-start justify-between gap-3">
              <div className="space-y-2">
                <div className="flex items-center gap-2">
                  <div className="h-5 w-14 animate-pulse rounded-full bg-[#F5F1EA] motion-reduce:animate-none" />
                  <div className="h-5 w-16 animate-pulse rounded-full bg-[#F5F1EA] motion-reduce:animate-none" />
                </div>
                <div className="h-3.5 w-28 animate-pulse rounded-full bg-[#F5F1EA] motion-reduce:animate-none" />
              </div>
              <div className="h-9 w-24 animate-pulse rounded-full bg-[#FFF1C2] motion-reduce:animate-none" />
            </div>

            <div className="flex items-center gap-3">
              <div className="h-14 w-14 shrink-0 animate-pulse rounded-[12px] bg-[#F5F1EA] motion-reduce:animate-none" />
              <div className="flex-1 space-y-2">
                <div className="h-4 w-4/5 animate-pulse rounded-full bg-[#F5F1EA] motion-reduce:animate-none" />
                <div className="h-3.5 w-1/2 animate-pulse rounded-full bg-[#F5F1EA] motion-reduce:animate-none" />
              </div>
            </div>

            <div className="grid grid-cols-3 gap-1.5 rounded-[12px] bg-[#F5F1EA]/70 p-2 sm:gap-2 sm:p-2.5">
              <div className="h-8 animate-pulse rounded-[8px] bg-[#FFFFFF]/80 motion-reduce:animate-none" />
              <div className="h-8 animate-pulse rounded-[8px] bg-[#FFFFFF]/80 motion-reduce:animate-none" />
              <div className="h-8 animate-pulse rounded-[8px] bg-[#FFFFFF]/80 motion-reduce:animate-none" />
            </div>

            <div className="flex items-center justify-between gap-3 pt-1">
              <div className="h-4 w-44 animate-pulse rounded-full bg-[#F5F1EA] motion-reduce:animate-none" />
              <div className="h-10 w-24 animate-pulse rounded-full bg-[#FFF1C2] motion-reduce:animate-none" />
            </div>
          </div>
        ))}
      </section>
    </div>
  );
}
