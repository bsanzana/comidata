import type { MetadataRoute } from "next";

export default function robots(): MetadataRoute.Robots {
  const baseUrl = process.env.NEXT_PUBLIC_SITE_URL || "https://comidata.cl";
  return {
    rules: [
      {
        userAgent: "*",
        allow: ["/", "/products/", "/alertas"],
        disallow: ["/api/", "/proceso", "/auditoria"],
      },
    ],
    sitemap: `${baseUrl}/sitemap.xml`,
  };
}
