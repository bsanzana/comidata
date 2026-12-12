import type { Metadata } from "next";
import { fetchBasketOptions } from "@/lib/basket-db";
import BasketPlannerClient from "@/components/BasketPlannerClient";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Canasta saludable | Comidata",
  description:
    "Arma tu canasta semanal optimizada según tu perfil de salud, presupuesto y menú chileno real con stock hoy.",
};

export default async function CanastaPage() {
  const options = await fetchBasketOptions();
  return <BasketPlannerClient initialOptions={options} />;
}
