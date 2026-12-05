import type { Metadata } from "next";

import { GestorReferencias } from "@/components/referencias/gestor-referencias";

export const metadata: Metadata = { title: "Referencias · Agentic MDA" };

export default function PaginaReferencias() {
  return <GestorReferencias />;
}
