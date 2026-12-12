import { NextRequest, NextResponse } from "next/server";
import fs from "node:fs/promises";
import path from "node:path";
import { pool } from "@/lib/db";

const IMAGE_DIR = process.env.IMAGE_DIR || "/app/data/images";

export async function GET(
  _req: NextRequest,
  context: { params: Promise<{ path: string[] }> }
) {
  const { path: segments } = await context.params;
  const safePath = path.resolve(IMAGE_DIR, ...segments);
  const rootPath = path.resolve(IMAGE_DIR);

  if (!safePath.startsWith(rootPath + path.sep)) {
    return new NextResponse("Forbidden", { status: 403 });
  }

  try {
    const data = await fs.readFile(safePath);
    const ext = path.extname(safePath).toLowerCase();
    const contentType =
      ext === ".png" ? "image/png" : ext === ".webp" ? "image/webp" : "image/jpeg";
    return new NextResponse(data, {
      headers: {
        "Content-Type": contentType,
        "Cache-Control": "public, max-age=86400",
      },
    });
  } catch {
    // Fallback for lightweight demo/VPS deployments without local data/images mounted
    const relPath = segments.join("/");
    try {
      const res = await pool.query<{ source_url: string }>(
        `SELECT source_url FROM product_images WHERE local_path = $1 OR local_path = $2 LIMIT 1`,
        [relPath, safePath],
      );
      const remoteUrl = res.rows[0]?.source_url;
      if (remoteUrl && /^https?:\/\//i.test(remoteUrl)) {
        return NextResponse.redirect(remoteUrl, 307);
      }
    } catch {
      // Ignore DB lookup errors and fall through to 404
    }
    return new NextResponse("Not Found", { status: 404 });
  }
}
