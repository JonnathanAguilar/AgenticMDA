import { Suspense } from "react";

import { VistaEjecucion } from "@/components/pipeline/vista-ejecucion";

export const metadata = { title: "Ejecución · Agentic MDA" };

/** `params` es una promesa en Next.js 16; `key` remonta la vista al cambiar de ejecución. */
export default async function PaginaEjecucion(props: PageProps<"/runs/[id]">) {
  const { id } = await props.params;
  // `useSearchParams` (la vista elegida va en la URL) exige un límite de Suspense.
  return (
    <Suspense>
      <VistaEjecucion key={id} runId={id} />
    </Suspense>
  );
}
