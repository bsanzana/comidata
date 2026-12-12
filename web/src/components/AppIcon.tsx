import React from "react";

export type AppIconName =
  | "arrow_back"
  | "arrow_forward"
  | "autorenew"
  | "bolt"
  | "chevron_left"
  | "chevron_right"
  | "compare_arrows"
  | "document_scanner"
  | "done_all"
  | "downloading"
  | "engineering"
  | "fact_check"
  | "fitness_center"
  | "history"
  | "image"
  | "image_not_supported"
  | "inbox"
  | "info"
  | "inventory_2"
  | "linear_scale"
  | "link_off"
  | "local_fire_department"
  | "memory"
  | "notifications"
  | "nutrition"
  | "open_in_new"
  | "pause"
  | "photo_library"
  | "play_arrow"
  | "refresh"
  | "schedule"
  | "search"
  | "shopping_cart"
  | "storefront"
  | "sync"
  | "task_alt"
  | "trending_down"
  | "verified"
  | "warning";

interface AppIconProps {
  name: AppIconName;
  className?: string;
  filled?: boolean;
  size?: number;
}

function renderIconPaths(name: AppIconName, filled: boolean): React.ReactNode {
  switch (name) {
    case "arrow_back":
      return <path d="M19 12H5m0 0 6 6m-6-6 6-6" />;
    case "arrow_forward":
      return <path d="M5 12h14m0 0-6-6m6 6-6 6" />;
    case "chevron_left":
      return <path d="m15 18-6-6 6-6" />;
    case "chevron_right":
      return <path d="m9 18 6-6-6-6" />;
    case "search":
      return (
        <>
          <circle cx="11" cy="11" r="7" />
          <path d="m20 20-3.5-3.5" />
        </>
      );
    case "bolt":
      return filled ? (
        <path
          d="M13 2 4.5 13.5H11L10 22l8.5-11.5H12L13 2Z"
          fill="currentColor"
          stroke="none"
        />
      ) : (
        <path d="M13 2 4.5 13.5H11L10 22l8.5-11.5H12L13 2Z" />
      );
    case "local_fire_department":
      return filled ? (
        <path
          d="M12.5 2.5c.4 3.2-1.9 5.3-3.1 6.7-.9 1.1-1.4 2.2-1.4 3.6 0 2.3 1.8 4.2 4 4.2s4-1.9 4-4.2c0-1.1-.4-2.1-1-3 .7.4 1.6 1.2 2.2 2.2.5.9.8 1.9.8 3 0 3.6-2.7 6.5-6 6.5s-6-2.9-6-6.5c0-3.4 2.3-5.9 4.2-8.2 1-1.2 1.8-2.6 2.3-4.3Z"
          fill="currentColor"
          stroke="none"
        />
      ) : (
        <path d="M12.5 3c.5 3-1.8 5-3 6.5-.9 1.1-1.5 2.3-1.5 3.7 0 2.3 1.8 4.3 4 4.3s4-2 4-4.3c0-1.1-.4-2.1-1-3 1.8 1.2 3 3.2 3 5.5 0 3.5-2.7 6.3-6 6.3s-6-2.8-6-6.3c0-3.2 2.2-5.7 4-7.9 1-1.2 1.9-2.7 2.5-4.8Z" />
      );
    case "fitness_center":
      return (
        <>
          <path d="M6.5 6.5v11M17.5 6.5v11M3.5 9v6M20.5 9v6M6.5 12h11" />
        </>
      );
    case "trending_down":
      return (
        <>
          <path d="m21 17-7.5-7.5-4 4L3 7" />
          <path d="M15 17h6v-6" />
        </>
      );
    case "compare_arrows":
      return (
        <>
          <path d="M4 9h13m0 0-3.5-3.5M17 9l-3.5 3.5" />
          <path d="M20 15H7m0 0 3.5-3.5M7 15l3.5 3.5" />
        </>
      );
    case "notifications":
      return filled ? (
        <>
          <path
            d="M12 3a6 6 0 0 0-6 6v3.6L4.4 15a1 1 0 0 0 .8 1.6h13.6a1 1 0 0 0 .8-1.6L18 12.6V9a6 6 0 0 0-6-6Z"
            fill="currentColor"
            stroke="none"
          />
          <path d="M9.5 19a2.5 2.5 0 0 0 5 0" />
        </>
      ) : (
        <>
          <path d="M18 12.5V9a6 6 0 1 0-12 0v3.5L4.5 15.5h15L18 12.5Z" />
          <path d="M9.5 19a2.5 2.5 0 0 0 5 0" />
        </>
      );
    case "fact_check":
      return (
        <>
          <rect x="3" y="4" width="18" height="16" rx="2.5" />
          <path d="M7 9h4M7 13h3M7 17h4" />
          <path d="m14 12.5 1.8 1.8 3.2-3.6" />
        </>
      );
    case "sync":
      return (
        <>
          <path d="M20 11a8 8 0 0 0-14.5-4.5L4 8" />
          <path d="M4 4v4h4" />
          <path d="M4 13a8 8 0 0 0 14.5 4.5L20 16" />
          <path d="M20 20v-4h-4" />
        </>
      );
    case "autorenew":
    case "refresh":
      return (
        <>
          <path d="M20 12a8 8 0 1 1-2.3-5.6L20 8.5" />
          <path d="M20 4v4.5h-4.5" />
        </>
      );
    case "verified":
      return (
        <>
          <path d="M12 3l2.4 1.6 2.9-.2 1.2 2.6 2.4 1.7-.6 2.8.6 2.8-2.4 1.7-1.2 2.6-2.9-.2L12 21l-2.4-1.6-2.9.2-1.2-2.6-2.4-1.7.6-2.8-.6-2.8 2.4-1.7 1.2-2.6 2.9.2L12 3Z" />
          <path d="m9 12 2 2 4-4" />
        </>
      );
    case "warning":
      return (
        <>
          <path d="M10.3 4.3 2.7 17.5A1.8 1.8 0 0 0 4.3 20h15.4a1.8 1.8 0 0 0 1.6-2.5L13.7 4.3a1.9 1.9 0 0 0-3.4 0Z" />
          <path d="M12 9.5v4" />
          <circle cx="12" cy="16.5" r="0.8" fill="currentColor" stroke="none" />
        </>
      );
    case "info":
      return (
        <>
          <circle cx="12" cy="12" r="9" />
          <path d="M12 11v5" />
          <circle cx="12" cy="8" r="0.8" fill="currentColor" stroke="none" />
        </>
      );
    case "schedule":
      return (
        <>
          <circle cx="12" cy="12" r="9" />
          <path d="M12 7v5l3 2" />
        </>
      );
    case "open_in_new":
      return (
        <>
          <path d="M14 5h5v5M19 5l-8.5 8.5" />
          <path d="M18 13v5a1.5 1.5 0 0 1-1.5 1.5h-10A1.5 1.5 0 0 1 5 18V8.5A1.5 1.5 0 0 1 6.5 7H11" />
        </>
      );
    case "done_all":
      return (
        <>
          <path d="m2.5 12.5 4.2 4.2L15 8.5" />
          <path d="m8.5 12.5 4.2 4.2L21.5 8" />
        </>
      );
    case "link_off":
      return (
        <>
          <path d="M9.5 14.5 7 17a3.5 3.5 0 0 1-5-5l2.5-2.5" />
          <path d="M14.5 9.5 17 7a3.5 3.5 0 0 1 5 5l-2.5 2.5" />
          <path d="M3 3l18 18" />
        </>
      );
    case "storefront":
      return (
        <>
          <path d="M4 9V6.5A1.5 1.5 0 0 1 5.5 5h13A1.5 1.5 0 0 1 20 6.5V9" />
          <path d="M3 9h18l-1 3.5a2 2 0 0 1-4 0 2 2 0 0 1-4 0 2 2 0 0 1-4 0 2 2 0 0 1-4 0L3 9Z" />
          <path d="M5 13v6h14v-6" />
        </>
      );
    case "shopping_cart":
      return (
        <>
          <path d="M3 5h2.5l2.2 10.2a1.5 1.5 0 0 0 1.5 1.2h8.6a1.5 1.5 0 0 0 1.4-1.1L21 8H6.5" />
          <circle cx="9.5" cy="19.5" r="1.2" fill="currentColor" stroke="none" />
          <circle cx="17.5" cy="19.5" r="1.2" fill="currentColor" stroke="none" />
        </>
      );
    case "photo_library":
      return (
        <>
          <rect x="6" y="4" width="14" height="14" rx="2" />
          <path d="M4 8v10a2 2 0 0 0 2 2h10" />
          <path d="m8 15 3-3 2.5 2.5L16 12l2 3" />
        </>
      );
    case "document_scanner":
      return (
        <>
          <path d="M4 7V5a1 1 0 0 1 1-1h2M20 7V5a1 1 0 0 0-1-1h-2M4 17v2a1 1 0 0 0 1 1h2M20 17v2a1 1 0 0 1-1 1h-2" />
          <rect x="7" y="7" width="10" height="10" rx="1.5" />
          <path d="M9.5 10.5h5M9.5 13.5h5" />
        </>
      );
    case "pause":
      return (
        <>
          <path d="M9 5v14M15 5v14" />
        </>
      );
    case "play_arrow":
      return (
        <path
          d="M7 5.5v13l11-6.5-11-6.5Z"
          fill="currentColor"
          stroke="none"
        />
      );
    case "inventory_2":
      return (
        <>
          <rect x="3" y="4" width="18" height="4" rx="1" />
          <path d="M5 8v10a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8" />
          <path d="M9.5 12h5" />
        </>
      );
    case "nutrition":
      return (
        <>
          <path d="M12 6c-3.5 0-6.5 2.7-6.5 6.8 0 3.7 2.5 7.2 5.2 7.2 1 0 1.3-.4 1.3-.4s.3.4 1.3.4c2.7 0 5.2-3.5 5.2-7.2C18.5 8.7 15.5 6 12 6Z" />
          <path d="M12 6c0-1.8 1.2-3 3-3" />
        </>
      );
    case "engineering":
      return (
        <>
          <circle cx="9.5" cy="8.5" r="3" />
          <path d="M4 19a5.5 5.5 0 0 1 11 0" />
          <circle cx="17.5" cy="11.5" r="2.2" />
          <path d="M17.5 7.8v1M17.5 14.2v1M13.8 11.5h1M20.2 11.5h1" />
        </>
      );
    case "memory":
      return (
        <>
          <rect x="7" y="7" width="10" height="10" rx="1.5" />
          <path d="M9.5 4v3M14.5 4v3M9.5 17v3M14.5 17v3M4 9.5h3M4 14.5h3M17 9.5h3M17 14.5h3" />
        </>
      );
    case "linear_scale":
      return (
        <>
          <circle cx="5" cy="12" r="2" />
          <circle cx="12" cy="12" r="2" />
          <circle cx="19" cy="12" r="2" />
          <path d="M7 12h3M14 12h3" />
        </>
      );
    case "downloading":
      return (
        <>
          <circle cx="12" cy="12" r="9" />
          <path d="M12 8v7m0 0-3-3m3 3 3-3" />
        </>
      );
    case "image":
      return (
        <>
          <rect x="3" y="4" width="18" height="16" rx="2" />
          <circle cx="8.5" cy="9" r="1.5" />
          <path d="m5 17 4.5-4.5 3 3L15.5 12 19 17" />
        </>
      );
    case "image_not_supported":
      return (
        <>
          <path d="M3 3l18 18" />
          <path d="M19 19H5a2 2 0 0 1-2-2V7a2 2 0 0 1 1.4-1.9" />
          <path d="M9.5 4H19a2 2 0 0 1 2 2v9.5" />
        </>
      );
    case "inbox":
      return (
        <>
          <path d="M4 13V6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v7" />
          <path d="M4 13h4.5l1.5 2.5h4l1.5-2.5H20v5a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-5Z" />
        </>
      );
    case "task_alt":
      return (
        <>
          <circle cx="12" cy="12" r="9" />
          <path d="m8.5 12 2.3 2.3 4.7-4.8" />
        </>
      );
    case "history":
      return (
        <>
          <path d="M4 12a8 8 0 1 0 2.3-5.6L4 8.5" />
          <path d="M4 4v4.5h4.5" />
          <path d="M12 8v4l2.8 1.8" />
        </>
      );
  }
}

/**
 * Zero-network inline SVG icon component containing only the icons used by Comidata.
 * Scales automatically with Tailwind `text-*` font-size classes (1em x 1em).
 */
export default function AppIcon({
  name,
  className = "",
  filled = false,
  size,
}: AppIconProps) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      width={size ?? "1em"}
      height={size ?? "1em"}
      fill="none"
      stroke="currentColor"
      strokeWidth={2.1}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={`inline-block shrink-0 align-middle ${className}`.trim()}
    >
      {renderIconPaths(name, filled)}
    </svg>
  );
}
