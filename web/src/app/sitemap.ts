import type { MetadataRoute } from "next";
import { pool } from "@/lib/db";

export const dynamic = "force-dynamic";

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const baseUrl = process.env.NEXT_PUBLIC_SITE_URL || "https://comidata.cl";

  const staticRoutes: MetadataRoute.Sitemap = [
    {
      url: `${baseUrl}/`,
      lastModified: new Date(),
      changeFrequency: "hourly",
      priority: 1,
    },
    {
      url: `${baseUrl}/alertas`,
      lastModified: new Date(),
      changeFrequency: "hourly",
      priority: 0.8,
    },
  ];

  try {
    const res = await pool.query(
      `
      SELECT id, COALESCE(price_updated_at, last_seen_at, NOW()) AS updated_at
      FROM products
      WHERE COALESCE(catalog_status, 'active') = 'active'
        AND ocr_status = 'done'
      ORDER BY updated_at DESC NULLS LAST
      LIMIT 500
      `
    );

    const productRoutes: MetadataRoute.Sitemap = res.rows.map((row) => ({
      url: `${baseUrl}/products/${row.id}`,
      lastModified: row.updated_at ? new Date(row.updated_at) : new Date(),
      changeFrequency: "daily",
      priority: 0.7,
    }));

    return [...staticRoutes, ...productRoutes];
  } catch {
    return staticRoutes;
  }
}
