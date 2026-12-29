"""Genera las tablas de resultados desde los JSON de `benchmarks/resultados/` (ADR-023)."""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from collections.abc import Callable
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
RESULTADOS = RAIZ / "benchmarks" / "resultados"
DOCUMENTOS = RAIZ / "docs" / "resultados_preliminares"
# La matriz de trazabilidad cita la tabla 3, generada como las demas.
MATRIZ = RAIZ / "docs" / "Matriz_Trazabilidad_Resultados_Conclusiones.md"

AGENTES = ("CIM", "PIM", "ARQ", "PSM", "PATRONES", "CODE")

# Experimento de autocorreccion del OE2 en la corrida final (R1-F10).
OE2 = "oe2-v2"

BLOQUE = re.compile(
    r"(<!-- generado:inicio (?P<id>[\w-]+) -->\n)(?P<cuerpo>.*?)(<!-- generado:fin -->)",
    re.DOTALL,
)


# --------------------------------------------------------------------------
# Formato en espanol: coma decimal y espacio fino como separador de miles
# --------------------------------------------------------------------------


def numero(valor: float | int | None, decimales: int = 0, escala: int = 1) -> str:
    """Redondeo a la mitad hacia arriba sobre el decimal escrito en el JSON."""
    if valor is None:
        return "—"
    exacto = (Decimal(str(valor)) * escala).quantize(Decimal(1).scaleb(-decimales), rounding=ROUND_HALF_UP)
    texto = f"{exacto:,.{decimales}f}"
    return texto.replace(",", " ").replace(".", ",")


def porcentaje(valor: float | None, decimales: int = 1) -> str:
    return "n/a" if valor is None else f"{numero(valor, decimales, escala=100)} %"


def intervalo(par: list[float] | None) -> str:
    if not par:
        return "—"
    bajo, alto = (numero(v, 1, escala=100) for v in par)
    return f"[{bajo} – {'100' if alto == '100,0' else alto}]"


def usd(valor: float | None, decimales: int = 4) -> str:
    return "—" if valor is None else f"{numero(valor, decimales)} USD"


def veces(valor: float) -> str:
    """Un cociente redondeado como se cita en la prosa: 7,8× por debajo de 10, 81× por encima."""
    return f"{numero(valor, 1 if valor < 10 else 0)}×"


def tabla(encabezados: list[str], filas: list[list[str]]) -> str:
    lineas = [
        "| " + " | ".join(f"**{e}**" for e in encabezados) + " |",
        "|" + "---|" * len(encabezados),
    ]
    lineas += ["| " + " | ".join(fila) + " |" for fila in filas]
    return "\n".join(lineas) + "\n"


# --------------------------------------------------------------------------
# Datos
# --------------------------------------------------------------------------


def cargar(experimento: str, raiz: Path = RESULTADOS) -> dict[str, Any]:
    return json.loads((raiz / f"{experimento}.json").read_text(encoding="utf-8"))


def _celdas_oe2(datos: dict[str, Any]) -> list[dict[str, Any]]:
    orden = {a: i for i, a in enumerate(AGENTES)}
    return sorted(datos["celdas"], key=lambda c: orden[c["agente"]])


def resumen_por_modelo(datos: dict[str, Any]) -> list[dict[str, Any]]:
    """Agrega las celdas agente x modelo del piloto en una fila por modelo."""
    modelos: dict[str, list[dict[str, Any]]] = {}
    for celda in datos["celdas"]:
        modelos.setdefault(celda["modelo"], []).append(celda)

    filas = []
    for modelo, celdas in modelos.items():
        por_agente = {c["agente"]: c for c in celdas}
        validos = sum(c["validos"] for c in celdas)
        costo = sum(c["costo_total_usd"] or 0 for c in celdas)
        code = por_agente.get("CODE") or {}
        filas.append(
            {
                "modelo": modelo,
                "ensayos": sum(c["ensayos"] for c in celdas),
                "validos": validos,
                "por_agente": por_agente,
                "fallos": {
                    a: (c["ensayos"] - c["validos"], c["ensayos"])
                    for a, c in por_agente.items()
                    if c["validos"] < c["ensayos"]
                },
                "errores_5xx": (code.get("macro_qa") or {}).get("errores_5xx_del_modelo"),
                "conformidad": (code.get("macro_qa") or {}).get("conformidad_media"),
                "latencia_p50": statistics.median(c["latencia_p50_s"] for c in celdas),
                "tokens": sum(c["tokens_totales"] for c in celdas),
                "costo": costo,
                "cpav": costo / validos if validos else None,
            }
        )
    return sorted(filas, key=lambda f: (f["cpav"] is None, f["cpav"]))


# --------------------------------------------------------------------------
# Tablas
# --------------------------------------------------------------------------


def tabla_07(datos: dict[str, Any]) -> str:
    filas = []
    for c in _celdas_oe2(datos):
        filas.append(
            [
                f"**{c['agente']}**",
                f"{c['validos']} / {c['ensayos']}",
                porcentaje(c["exito_primer_intento"]),
                intervalo(c["exito_primer_intento_ic95"]),
                porcentaje(c["exito_final"]),
                intervalo(c["exito_final_ic95"]),
                f"{'+' if c['ganancia_del_bucle'] > 0 else ''}{numero(c['ganancia_del_bucle'], 1, escala=100)} pp",
                porcentaje(c["tasa_reparacion"]),
                porcentaje(c["agotamiento"]),
            ]
        )
    return tabla(
        [
            "Agente", "Válidos / n", "Éxito 1.er intento", "IC 95 % (Wilson)",
            "Éxito final", "IC 95 % (Wilson)", "Ganancia del bucle", "Tasa de reparación",
            "Agotamiento",
        ],
        filas,
    )


def _rechazos(c: dict[str, Any]) -> tuple[int, int]:
    taxonomia = c.get("taxonomia_rechazos") or {}
    regla = taxonomia.get("regla", 0)
    return sum(taxonomia.values()) - regla, regla


def tabla_08(datos: dict[str, Any]) -> str:
    filas, totales = [], [0] * 7
    for c in _celdas_oe2(datos):
        distribucion = c["intentos_distribucion"]
        forma, regla = _rechazos(c)
        valores = [
            distribucion.get("1", 0), distribucion.get("2", 0), distribucion.get("3", 0),
            forma, regla, forma + regla, c["ensayos_con_fallo_de_transporte"],
        ]
        totales = [t + v for t, v in zip(totales, valores)]
        filas.append(
            [f"**{c['agente']}**", numero(c["intentos_media"], 3)]
            + [str(v) for v in valores]
            + [str(c["errores"])]
        )
    total_errores = sum(c["errores"] for c in datos["celdas"])
    filas.append(["**Total**", ""] + [f"**{t}**" for t in totales] + [f"**{total_errores}**"])
    return tabla(
        [
            "Agente", "Intentos (media)", "1 intento", "2 intentos", "3 intentos",
            "Rechazos de forma", "Rechazos de regla", "Total rechazos", "Fallos de transporte",
            "Errores",
        ],
        filas,
    )


def tabla_09(datos: dict[str, Any]) -> str:
    filas = []
    total = reparacion = 0
    for c in _celdas_oe2(datos):
        total += c["tokens_totales"]
        reparacion += c["tokens_reparacion"]
        filas.append(
            [
                f"**{c['agente']}**",
                numero(c["tokens_totales"]),
                numero(c["tokens_reparacion"]),
                porcentaje(c["tokens_reparacion"] / c["tokens_totales"]),
                numero(c["latencia_p50_s"], 1),
                numero(c["latencia_p95_s"], 1),
            ]
        )
    filas.append(
        ["**Total**", f"**{numero(total)}**", f"**{numero(reparacion)}**",
         f"**{porcentaje(reparacion / total)}**", "", ""]
    )
    return tabla(
        ["Agente", "Tokens totales", "En reparación", "% del gasto", "p50 (s)", "p95 (s)"],
        filas,
    )


def _f1(fila: dict[str, Any], agente: str) -> str:
    celda = fila["por_agente"].get(agente)
    if not celda or celda.get("f1_media") is None:
        return "—"
    valor = numero(celda["f1_media"], 3)
    # La F1 se promedia solo sobre los validos: si fueron menos que los ensayos, la
    # cifra refleja las mejores salidas del modelo y se marca.
    if celda["validos"] < celda["ensayos"]:
        return f"{valor} ({celda['validos']} de {celda['ensayos']})†"
    return valor


def tabla_12(datos: dict[str, Any]) -> str:
    filas = []
    for f in resumen_por_modelo(datos):
        fallos = ", ".join(f"{a} ({n} de {t})" for a, (n, t) in f["fallos"].items()) or "—"
        filas.append(
            [
                f"`{f['modelo']}`",
                f"{f['validos']} / {f['ensayos']}",
                fallos,
                _f1(f, "CIM"),
                _f1(f, "PIM"),
                _f1(f, "PSM"),
                numero(f["conformidad"], 3),
                numero(f["errores_5xx"]),
                f"{numero(f['latencia_p50'], 0)} s",
                numero(f["tokens"]),
                usd(f["costo"], 2),
                usd(f["cpav"]),
            ]
        )
    return tabla(
        [
            "Modelo", "Válidos", "Ensayos fallidos por capa", "F1 CIM", "F1 PIM", "F1 PSM",
            "Rutas conformes (CODE)", "5xx del modelo", "Latencia p50*", "Tokens", "Costo", "CPAV",
        ],
        filas,
    ) + (
        "\n† F1 promediada solo sobre los ensayos válidos indicados: refleja las mejores "
        "salidas del modelo, no su rendimiento medio.\n"
        "\\* Mediana de las latencias p50 de sus cuatro agentes.\n"
    )


def cocientes_12(datos: dict[str, Any], base: tuple[str, ...] = ("deepseek-flash", "gpt-6-luna", "deepseek-v4-pro")) -> str:
    """Cuantas veces cuesta cada modelo lo que cuesta cada base: total y por artefacto valido."""
    filas_modelo = {f["modelo"]: f for f in resumen_por_modelo(datos)}
    encabezados = ["Modelo"] + [
        f"{titulo} / `{b}`" for b in base if b in filas_modelo for titulo in ("Costo", "CPAV")
    ]
    filas = []
    for modelo, f in filas_modelo.items():
        fila = [f"`{modelo}`"]
        for b in base:
            if b not in filas_modelo:
                continue
            ref = filas_modelo[b]
            fila.append(veces(f["costo"] / ref["costo"]))
            fila.append(veces(f["cpav"] / ref["cpav"]) if f["cpav"] and ref["cpav"] else "—")
        filas.append(fila)
    return tabla(encabezados, filas)


def _filas_03(datos: dict[str, Any]) -> list[list[str]]:
    return [
        [
            f["modelo"],
            f"{f['validos']} / {f['ensayos']}",
            _f1(f, "PSM"),
            numero(f["conformidad"], 3),
            numero(f["cpav"], 4),
        ]
        for f in resumen_por_modelo(datos)
    ]


ENCABEZADOS_03 = ["Modelo", "Válidos", "F1 PSM", "Rutas conformes", "CPAV (USD)"]


def tabla_03(datos: dict[str, Any]) -> str:
    """Piloto resumido para la matriz de trazabilidad: lo sustancial de la tabla 12."""
    filas = [[f"`{fila[0]}`", *fila[1:]] for fila in _filas_03(datos)]
    return tabla(ENCABEZADOS_03, filas) + (
        "\n† F1 promediada solo sobre los ensayos válidos indicados.\n"
    )


def tabla_03_latex(datos: dict[str, Any]) -> str:
    """La misma tabla 3 con el formato de las tablas del manuscrito (\\hline, \\small)."""
    def tex(texto: str) -> str:
        return texto.replace("†", "$^\\dagger$").replace("—", "---")

    filas = "\n".join(
        "\t\t\\texttt{" + fila[0] + "} & " + " & ".join(tex(c) for c in fila[1:]) + " \\\\"
        for fila in _filas_03(datos)
    )
    return (
        "\\begin{table}[htbp]\n"
        "\t\\centering\n"
        "\t\\caption{Piloto de selección del LLM ($n = 1$; 12 ensayos por modelo), ordenado por CPAV}\n"
        "\t\\label{tab:piloto_oe3}\n"
        "\t\\small\n"
        "\t\\renewcommand{\\arraystretch}{1.3}\n"
        "\t\\begin{tabular}{l c c c c}\n"
        "\t\t\\hline\n"
        "\t\t" + " & ".join(f"\\textbf{{{e}}}" for e in ENCABEZADOS_03) + " \\\\\n"
        "\t\t\\hline\n"
        f"{filas}\n"
        "\t\t\\hline\n"
        "\t\\end{tabular}\n\n"
        "\t\\vspace{2pt}\n"
        "\t{\\footnotesize $^\\dagger$ F1 promediada solo sobre los ensayos válidos indicados.}\n"
        "\\end{table}\n"
    )


# Bloque -> (experimento, generador)
GENERADORES: dict[str, tuple[str, Callable[[dict[str, Any]], str]]] = {
    "tabla-03": ("oe3-piloto", tabla_03),
    "tabla-07": (OE2, tabla_07),
    "tabla-08": (OE2, tabla_08),
    "tabla-09": (OE2, tabla_09),
    "tabla-12": ("oe3-piloto", tabla_12),
    "tabla-12-cocientes": ("oe3-piloto", cocientes_12),
}


# --------------------------------------------------------------------------
# Reescritura de los documentos
# --------------------------------------------------------------------------


def regenerar(texto: str, resultados: Path = RESULTADOS) -> str:
    """El documento con cada bloque generado reemplazado por su tabla calculada."""
    cache: dict[str, dict[str, Any]] = {}

    def reemplazar(m: re.Match[str]) -> str:
        bloque = m.group("id")
        if bloque not in GENERADORES:
            raise KeyError(f"Bloque generado desconocido: {bloque!r}")
        experimento, generador = GENERADORES[bloque]
        if experimento not in cache:
            cache[experimento] = cargar(experimento, resultados)
        return m.group(1) + generador(cache[experimento]) + m.group(4)

    return BLOQUE.sub(reemplazar, texto)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--comprobar", action="store_true", help="no escribe; falla si algun bloque esta desactualizado"
    )
    parser.add_argument(
        "--latex", type=Path, metavar="ARCHIVO", help="escribe la tabla 3 en LaTeX, con el formato del manuscrito"
    )
    args = parser.parse_args(argv)

    if args.latex:
        args.latex.write_text(tabla_03_latex(cargar("oe3-piloto")), encoding="utf-8")
        print(f"Tabla 3 en LaTeX escrita en {args.latex}")
        return 0

    desactualizados = []
    for documento in [*sorted(DOCUMENTOS.glob("*.md")), MATRIZ]:
        actual = documento.read_text(encoding="utf-8")
        nuevo = regenerar(actual)
        if nuevo != actual:
            desactualizados.append(documento.name)
            if not args.comprobar:
                documento.write_text(nuevo, encoding="utf-8")

    if args.comprobar and desactualizados:
        print(f"Tablas desactualizadas: {', '.join(desactualizados)}. Ejecuta scripts/generar_tablas.py.")
        return 1
    print(f"Regeneradas: {', '.join(desactualizados) or 'ninguna (ya estaban al dia)'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
