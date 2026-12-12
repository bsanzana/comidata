import { NextRequest, NextResponse } from "next/server";
import { getLivePipelineSnapshot } from "@/app/actions";

export const dynamic = "force-dynamic";

export async function GET(req: NextRequest) {
  try {
    const limitParam = Number(req.nextUrl.searchParams.get("limit") || "25");
    const limit = Number.isFinite(limitParam) ? limitParam : 25;
    const data = await getLivePipelineSnapshot(limit);
    return NextResponse.json(data, {
      headers: {
        "Cache-Control": "no-store, max-age=0",
      },
    });
  } catch (err) {
    console.error("Error in /api/pipeline/live:", err);
    return NextResponse.json({ error: "Failed to load live pipeline status" }, { status: 500 });
  }
}
