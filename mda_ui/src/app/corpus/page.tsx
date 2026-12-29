import type { Metadata } from "next";

import { GestorCorpus } from "@/components/corpus/gestor-corpus";

export const metadata: Metadata = { title: "Corpus · Agentic MDA" };

export default function PaginaCorpus() {
  return <GestorCorpus />;
}
