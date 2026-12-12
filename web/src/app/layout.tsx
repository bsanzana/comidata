import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";
import { getUnreadAlertsCount } from "./actions";
import HeaderNav from "@/components/HeaderNav";

const SITE_URL = process.env.NEXT_PUBLIC_SITE_URL || "https://comidata.cl";

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: {
    default: "Comidata — Inteligencia Nutricional y Economía en Supermercados de Chile",
    template: "%s · Comidata",
  },
  description:
    "Analizador de datos de supermercados chilenos (Lider y Jumbo). Obtén indicadores de nutrición y economía: costo real por gramo de proteína, eficiencia calórica, detección de reduflación, Falso Fit y bajas reales de precios a 60 días.",
  keywords: [
    "analizador de datos supermercados chile",
    "indicadores nutricionales y economía",
    "costo por gramo de proteína",
    "comparador precios lider jumbo",
    "reduflación chile",
    "eficiencia calórica alimentos",
    "detector falso fit",
    "historial precios 60 días",
  ],
  alternates: {
    canonical: "/",
  },
  robots: {
    index: true,
    follow: true,
  },
  openGraph: {
    type: "website",
    locale: "es_CL",
    url: SITE_URL,
    siteName: "Comidata",
    title: "Comidata — Inteligencia Nutricional y Economía en Supermercados de Chile",
    description:
      "Observatorio de datos de supermercados en Chile: indicadores de nutrición, costo real por gramo de proteína, reduflación y precios históricos de 60 días.",
    images: [
      {
        url: "/brand/comidata-icon.png",
        width: 512,
        height: 512,
        alt: "Comidata — Analizador Nutricional y Económico de Supermercados",
      },
    ],
  },
  twitter: {
    card: "summary",
    title: "Comidata — Inteligencia Nutricional y Economía en Supermercados de Chile",
    description:
      "Indicadores de nutrición y economía en supermercados chilenos: $/g de proteína real, eficiencia calórica, reduflación y bajas reales 60d.",
    images: ["/brand/comidata-icon.png"],
  },
};

export default async function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  let unreadAlerts = 0;
  try {
    unreadAlerts = await getUnreadAlertsCount();
  } catch {
    unreadAlerts = 0;
  }

  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "WebApplication",
    name: "Comidata",
    url: SITE_URL,
    applicationCategory: "FinanceApplication",
    operatingSystem: "Web",
    inLanguage: "es-CL",
    description:
      "Analizador de datos de supermercados chilenos para obtener indicadores de nutrición y economía: costo por gramo de proteína real, eficiencia calórica, reduflación y evolución de precios a 60 días.",
    areaServed: {
      "@type": "Country",
      name: "Chile",
    },
  };

  return (
    <html lang="es-CL">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="anonymous" />
        <link
          rel="stylesheet"
          href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap"
        />
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }}
        />
      </head>
      <body className="min-h-screen bg-[#FFFFFF] text-[#1F1C17] antialiased">
        <header className="sticky top-0 z-30 border-b border-[#E8E2D8] bg-[#FFFFFF]/95 backdrop-blur">
          <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-3.5 py-3 sm:gap-4 sm:px-5 sm:py-3.5">
            <Link href="/" prefetch={false} className="flex items-center gap-2.5 sm:gap-3">
              <img
                src="/brand/comidata-icon-sm.webp"
                alt="Comidata"
                width={52}
                height={52}
                loading="eager"
                fetchPriority="high"
                decoding="async"
                className="h-10 w-10 shrink-0 object-contain sm:h-12 sm:w-12"
              />
              <div>
                <div className="text-base font-bold leading-tight tracking-tight text-[#1F1C17] sm:text-lg">
                  Comidata
                </div>
                <div className="hidden text-[11px] font-medium text-[#6E675D] sm:block">
                  Analítica nutricional y economía
                </div>
              </div>
            </Link>

            <HeaderNav unreadAlerts={unreadAlerts} />
          </div>
        </header>
        <main className="mx-auto max-w-6xl px-3.5 py-4 pb-24 sm:px-5 sm:py-6 sm:pb-8">{children}</main>
      </body>
    </html>
  );
}
