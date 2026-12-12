import RankingSkeleton from "@/components/RankingSkeleton";

export default function HomeLoading() {
  return (
    <div className="space-y-6">
      <section className="space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="space-y-2">
            <div className="h-7 w-32 animate-pulse rounded-full bg-[#F5F1EA] motion-reduce:animate-none" />
            <div className="h-4 w-72 animate-pulse rounded-full bg-[#F5F1EA] motion-reduce:animate-none" />
          </div>
          <div className="h-4 w-40 animate-pulse rounded-full bg-[#F5F1EA] motion-reduce:animate-none" />
        </div>
        <div className="h-12 w-full animate-pulse rounded-full bg-[#F5F1EA] motion-reduce:animate-none" />
        <div className="flex gap-2 overflow-hidden">
          {Array.from({ length: 6 }).map((_, i) => (
            <div
              key={i}
              className="h-10 w-28 shrink-0 animate-pulse rounded-full bg-[#F5F1EA] motion-reduce:animate-none"
            />
          ))}
        </div>
      </section>

      <div className="grid grid-cols-3 gap-2 sm:max-w-lg sm:gap-3">
        {Array.from({ length: 3 }).map((_, i) => (
          <div
            key={i}
            className="h-28 animate-pulse rounded-[20px] border border-[#E8E2D8] bg-[#FFFFFF] p-3 motion-reduce:animate-none"
          />
        ))}
      </div>

      <RankingSkeleton />
    </div>
  );
}
