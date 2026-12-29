import type { Metadata } from "next";

import { GestorPrompts } from "@/components/prompts/gestor-prompts";

export const metadata: Metadata = { title: "Prompts · Agentic MDA" };

export default function PaginaPrompts() {
  return <GestorPrompts />;
}
