export default function CanastaLoading() {
  return (
    <div className="space-y-6 py-4">
      <div className="h-36 animate-pulse rounded-[28px] bg-[#FFF8E7] border border-[#E8E2D8]" />
      <div className="grid gap-4 md:grid-cols-2">
        <div className="h-64 animate-pulse rounded-[20px] bg-[#F5F1EA]" />
        <div className="h-64 animate-pulse rounded-[20px] bg-[#F5F1EA]" />
      </div>
    </div>
  );
}
