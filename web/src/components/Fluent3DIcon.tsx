export type FluentIconName =
  | "milk"
  | "poultry"
  | "meat"
  | "fish"
  | "egg"
  | "cheese"
  | "bread"
  | "avocado"
  | "canned-food"
  | "bowl"
  | "beverage-box"
  | "ice"
  | "chocolate-bar"
  | "biceps"
  | "search"
  | "bell"
  | "trophy";

const CATEGORY_ICON_MAP: Record<string, FluentIconName> = {
  all: "trophy",
  lacteos: "milk",
  "carnes-y-aves": "poultry",
  "pescados-y-mariscos": "fish",
  huevos: "egg",
  "quesos-y-fiambres": "cheese",
  "panaderia-y-pasteleria": "bread",
  "frutas-y-verduras": "avocado",
  despensa: "canned-food",
  "cereales-y-avena": "bowl",
  "bebidas-y-jugos": "beverage-box",
  congelados: "ice",
  "snacks-y-dulces": "chocolate-bar",
  "proteinas-y-suplementos": "biceps",
};

/**
 * Resolve a supermarket category slug to its matching Microsoft Fluent Emoji 3D asset.
 */
export function getCategoryFluentIcon(slug?: string | null): FluentIconName {
  if (!slug) return "canned-food";
  return CATEGORY_ICON_MAP[slug] ?? "canned-food";
}

interface Fluent3DIconProps {
  name: FluentIconName;
  size?: number;
  alt?: string;
  className?: string;
  priority?: boolean;
}

/**
 * Render a local optimized WebP Microsoft Fluent Emoji 3D asset from `/icons/fluent-3d/`.
 */
export default function Fluent3DIcon({
  name,
  size = 20,
  alt = "",
  className = "",
  priority = false,
}: Fluent3DIconProps) {
  return (
    <img
      src={`/icons/fluent-3d/${name}.webp`}
      alt={alt}
      width={size}
      height={size}
      loading={priority ? "eager" : "lazy"}
      fetchPriority={priority ? "high" : undefined}
      decoding="async"
      className={`inline-block shrink-0 object-contain select-none ${className}`.trim()}
      style={{ width: size, height: size }}
    />
  );
}
