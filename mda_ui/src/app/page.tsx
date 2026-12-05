import Link from "next/link";
import { Suspense } from "react";

import { Historial } from "@/components/pipeline/historial";
import { NuevaEjecucion } from "@/components/pipeline/nueva-ejecucion";

export default function Inicio() {
  return (
    <div className="flex flex-col gap-8">
      {/* `useSearchParams` exige un límite de Suspense en Next 16. */}
      <Suspense>
        <NuevaEjecucion />
      </Suspense>
      <section className="flex flex-col gap-3">
        <div className="flex items-baseline justify-between">
          <h2 className="text-lg font-semibold">Últimas ejecuciones</h2>
          <Link href="/runs" className="text-sm text-primary hover:underline">
            Ver historial completo
          </Link>
        </div>
        <Historial limite={5} />
      </section>
    </div>
  );
}
