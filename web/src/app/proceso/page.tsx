import type { Metadata } from "next";
import { getLivePipelineSnapshot } from "@/app/actions";
import LivePipelineMonitor from "@/components/LivePipelineMonitor";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Monitor de Ingesta y OCR",
  description: "Estado en tiempo real del pipeline de captura de precios y extracción nutricional.",
  robots: { index: false, follow: false },
};

export default async function ProcesoPage() {
  const initialData = await getLivePipelineSnapshot(30);
  return <LivePipelineMonitor initialData={initialData} />;
}
