import React from "react";
import AppIcon from "@/components/AppIcon";

export type SupermarketKey = "lider" | "jumbo";

interface SupermarketIconProps {
  nameOrSlug?: string | null;
  size?: number;
  className?: string;
  showFallbackText?: boolean;
}

export function normalizeSupermarket(nameOrSlug?: string | null): SupermarketKey | null {
  if (!nameOrSlug) return null;
  const s = String(nameOrSlug).toLowerCase().trim();
  if (s.includes("lider") || s.includes("líder")) return "lider";
  if (s.includes("jumbo")) return "jumbo";
  return null;
}

/**
 * Supermarket brand icon (Líder or Jumbo) rendered with transparent logo assets.
 */
export default function SupermarketIcon({
  nameOrSlug,
  size = 18,
  className = "",
}: SupermarketIconProps) {
  const norm = normalizeSupermarket(nameOrSlug);

  if (norm === "lider") {
    return (
      <img
        src="/icons/supermarkets/lider.webp"
        alt="Líder"
        width={Math.round(size * 2.2)}
        height={size}
        className={`inline-block shrink-0 object-contain select-none ${className}`.trim()}
        style={{ height: size, width: "auto", maxHeight: size }}
        loading="eager"
        decoding="async"
      />
    );
  }

  if (norm === "jumbo") {
    return (
      <img
        src="/icons/supermarkets/jumbo.webp"
        alt="Jumbo"
        width={size}
        height={size}
        className={`inline-block shrink-0 object-contain select-none rounded-full ${className}`.trim()}
        style={{ width: size, height: size }}
        loading="eager"
        decoding="async"
      />
    );
  }

  return <AppIcon name="storefront" size={size} className={className} />;
}

/**
 * Convenience Badge component that displays the Supermarket icon + formatted name.
 */
export function SupermarketBadge({
  nameOrSlug,
  size = 14,
  className = "",
  label,
}: {
  nameOrSlug?: string | null;
  size?: number;
  className?: string;
  label?: React.ReactNode;
}) {
  const norm = normalizeSupermarket(nameOrSlug);
  const displayLabel = label ?? (norm === "lider" ? "Líder" : norm === "jumbo" ? "Jumbo" : nameOrSlug);

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full bg-[#F5F1EA] px-2.5 py-0.5 text-xs font-semibold text-[#1F1C17] ${className}`.trim()}
    >
      <SupermarketIcon nameOrSlug={nameOrSlug} size={size} />
      {displayLabel && <span>{displayLabel}</span>}
    </span>
  );
}
