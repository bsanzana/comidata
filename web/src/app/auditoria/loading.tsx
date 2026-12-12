export default function AuditoriaLoading() {
  return (
    <div className="space-y-6">
      <div className="space-y-2">
        <div className="h-7 w-56 animate-pulse rounded-full bg-[#F5F1EA] motion-reduce:animate-none" />
        <div className="h-4 w-96 animate-pulse rounded-full bg-[#F5F1EA] motion-reduce:animate-none" />
      </div>

      <div className="grid gap-3 sm:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <div
            key={i}
            className="elevation-l1 h-24 animate-pulse rounded-[20px] border border-[#E8E2D8] bg-[#FFFFFF] motion-reduce:animate-none"
          />
        ))}
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {Array.from({ length: 6 }).map((_, i) => (
          <div
            key={i}
            className="elevation-l1 h-28 animate-pulse rounded-[20px] border border-[#E8E2D8] bg-[#FFFFFF] motion-reduce:animate-none"
          />
        ))}
      </div>
    </div>
  );
}
