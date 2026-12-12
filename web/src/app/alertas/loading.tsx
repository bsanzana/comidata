export default function AlertasLoading() {
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-2">
          <div className="h-7 w-28 animate-pulse rounded-full bg-[#F5F1EA] motion-reduce:animate-none" />
          <div className="h-4 w-80 animate-pulse rounded-full bg-[#F5F1EA] motion-reduce:animate-none" />
        </div>
        <div className="h-11 w-44 animate-pulse rounded-full bg-[#FFF1C2] motion-reduce:animate-none" />
      </div>

      <div className="flex flex-wrap gap-2">
        {Array.from({ length: 5 }).map((_, i) => (
          <div
            key={i}
            className="h-10 w-28 animate-pulse rounded-full bg-[#F5F1EA] motion-reduce:animate-none"
          />
        ))}
      </div>

      <div className="space-y-3">
        {Array.from({ length: 5 }).map((_, i) => (
          <div
            key={i}
            className="elevation-l1 h-24 animate-pulse rounded-[20px] border border-[#E8E2D8] bg-[#FFFFFF] motion-reduce:animate-none"
          />
        ))}
      </div>
    </div>
  );
}
