export default function ProductDetailLoading() {
  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div className="h-5 w-36 animate-pulse rounded-full bg-[#F5F1EA] motion-reduce:animate-none" />
        <div className="h-6 w-40 animate-pulse rounded-full bg-[#F5F1EA] motion-reduce:animate-none" />
      </div>

      <div className="elevation-l1 h-52 animate-pulse rounded-[28px] border border-[#E8E2D8] bg-[#FFF8E7] motion-reduce:animate-none" />

      <div className="grid gap-4 md:grid-cols-2">
        <div className="elevation-l1 h-40 animate-pulse rounded-[20px] border border-[#E8E2D8] bg-[#FFFFFF] motion-reduce:animate-none" />
        <div className="elevation-l1 h-40 animate-pulse rounded-[20px] border border-[#E8E2D8] bg-[#FFFFFF] motion-reduce:animate-none" />
      </div>
    </div>
  );
}
