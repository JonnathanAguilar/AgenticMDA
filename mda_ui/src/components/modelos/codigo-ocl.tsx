import { tokensOcl, type ClaseToken } from "@/lib/ocl";
import { cn } from "@/lib/utils";

const COLOR: Record<ClaseToken, string> = {
  palabra: "text-violet-700 dark:text-violet-300 font-semibold",
  operacion: "text-blue-700 dark:text-blue-300",
  cadena: "text-emerald-700 dark:text-emerald-300",
  numero: "text-amber-700 dark:text-amber-300",
  variable: "",
  otro: "text-muted-foreground",
};

/** Una expresión OCL con resaltado de sintaxis. */
export function CodigoOcl({ expresion, className }: { expresion: string; className?: string }) {
  return (
    <code
      className={cn(
        "block rounded bg-background/80 px-1.5 py-0.5 font-mono text-[11px] leading-relaxed break-words",
        className,
      )}
      title="Restricción en OCL, verificada contra el modelo por el Micro-QA"
    >
      <span className="mr-1 text-[10px] font-sans font-medium text-muted-foreground uppercase">OCL</span>
      {tokensOcl(expresion).map((t, i) => (
        <span key={i} className={COLOR[t.clase]}>
          {t.texto}
        </span>
      ))}
    </code>
  );
}
