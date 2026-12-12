import { NextResponse } from "next/server";
import { fetchBasketOptions } from "@/lib/basket-db";

export const dynamic = "force-dynamic";

export async function GET() {
  try {
    const options = await fetchBasketOptions();
    return NextResponse.json(options);
  } catch (err) {
    console.error("[GET /api/basket/options] error:", err);
    return NextResponse.json(
      { error: "No se pudieron cargar las opciones de canasta." },
      { status: 500 },
    );
  }
}
