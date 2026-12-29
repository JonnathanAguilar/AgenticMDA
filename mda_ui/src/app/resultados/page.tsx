import type { Metadata } from "next";

import { PaginaResultados } from "@/components/resultados/pagina-resultados";

export const metadata: Metadata = { title: "Resultados · Agentic MDA" };

export default function Resultados() {
  return <PaginaResultados />;
}
