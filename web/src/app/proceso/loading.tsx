export default function ProcesoLoading() {
  return (
    <div className="space-y-6">
      <div className="space-y-2">
        <div className="h-7 w-48 animate-pulse rounded-full bg-[#F5F1EA] motion-reduce:animate-none" />
        <div className="h-4 w-72 animate-pulse rounded-full bg-[#F5F1EA] motion-reduce:animate-none" />
      </div>

      <div className="grid gap-3 sm:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <div
            key={i}
            className="elevation-l1 h-28 animate-pulse rounded-[20px] border border-[#E8E2D8] bg-[#FFFFFF] motion-reduce:animate-none"
          />
        ))}
      </div>

      <div className="elevation-l1 h-72 animate-pulse rounded-[20px] border border-[#E8E2D8] bg-[#FFFFFF] motion-reduce:animate-none" />
    </div>
  );
}
