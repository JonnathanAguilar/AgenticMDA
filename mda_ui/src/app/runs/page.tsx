import { Historial } from "@/components/pipeline/historial";

export const metadata = { title: "Historial · Agentic MDA" };

export default function PaginaHistorial() {
  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="text-xl font-semibold">Historial de ejecuciones</h1>
        <p className="text-sm text-muted-foreground">
          Las últimas 50. La franja de cada una muestra hasta qué capa llegó y cuántas veces repitió.
        </p>
      </div>
      <Historial filtros />
    </div>
  );
}
