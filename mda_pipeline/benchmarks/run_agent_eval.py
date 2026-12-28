"""Ejecuta un experimento de ensayos por agente y produce su informe (OE2 y OE3).

Uso:
    # OE2: autocorreccion con un motor fijo (exito al primer intento frente a final)
    python benchmarks/run_agent_eval.py --experimento oe2-v2 --version v2 \\
        --modelos deepseek-flash --repeticiones 5

    # OE3 (Fase 9): los seis modelos
    python benchmarks/run_agent_eval.py --experimento oe3-v1 --repeticiones 3 --macro-qa

    # Con prompts fijados (por defecto, la version activa de cada agente)
    python benchmarks/run_agent_eval.py --experimento oe3-v1 --prompts CIM=2 PIM=1

    # Solo el informe de un experimento ya corrido (sin llamadas)
    python benchmarks/run_agent_eval.py --experimento oe3-v1 --solo-informe

    # Seleccion jerarquica (ADR-023): por agente, del modelo mas barato hacia arriba,
    # parando en el primero que cumple los umbrales preregistrados
    python benchmarks/run_agent_eval.py --experimento oe3-v2 --escalado --repeticiones 3 --macro-qa

Sin `--si` no se invoca a ningun modelo: se muestra cuantos ensayos faltan, que es lo
que costaria la corrida. Los ensayos ya registrados en Atlas se omiten, de modo que
una corrida interrumpida se reanuda sin volver a pagar lo terminado.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from benchmarks import finops  # noqa: E402
from benchmarks.arnes import (  # noqa: E402
    AGENTES,
    cargar_referencias,
    conflictos_de_prompts,
    ejecutar_matriz,
    matriz,
    prompts_del_experimento,
)
from benchmarks.metricas import cargar_sinonimos, evaluar_artefacto  # noqa: E402
from benchmarks.modelos import catalogo, costo_o_nada, precio, tabla_de_precios, version_modelos  # noqa: E402
from config.logging_config import setup_logging  # noqa: E402
from services import ensayos_repository  # noqa: E402

RESULTADOS = RAIZ / "benchmarks" / "resultados"
UMBRALES = RAIZ / "benchmarks" / "umbrales.json"
CASOS = ("facturacion_tienda", "inventario_proveedores")


class RegistroAtlas:
    def existe(self, clave: dict) -> bool:
        return ensayos_repository.existe(clave)

    def guardar(self, documento: dict) -> bool:
        return ensayos_repository.guardar(documento)


def enriquecer_con_calidad(ensayos: list[dict], version: str) -> None:
    """Anade `calidad` a cada ensayo valido de CIM, PIM y PSM.

    El CODE usa la Macro-QA. ARQ y PATRONES tendran metrica con las referencias v2.
    """
    referencias: dict[str, dict] = {}
    for ensayo in ensayos:
        if (
            ensayo["estado"] != "valido"
            or ensayo["agente"] not in ("CIM", "PIM", "PSM")
            or not ensayo.get("artefacto")
        ):
            continue
        caso = ensayo["caso"]
        if caso not in referencias:
            entradas = cargar_referencias(caso, version)
            referencias[caso] = {"cim": entradas.cim, "pim": entradas.pim, "psm": entradas.psm}
        detalle = evaluar_artefacto(
            ensayo["agente"], ensayo["artefacto"], referencias[caso], cargar_sinonimos(caso)
        )
        ensayo["calidad"] = {"f1": detalle["total"]["f1"], **detalle}


def informe(experimento: str, version: str, escalado: dict | None = None) -> dict:
    ensayos = ensayos_repository.listar(experimento, sin_artefacto=False)
    enriquecer_con_calidad(ensayos, version)
    filas = finops.resumir(ensayos)
    decision = finops.seleccionar(filas)
    extra = {"escalado": escalado} if escalado else {}
    return {
        **extra,
        "experimento": experimento,
        "version_referencias": version,
        "ensayos": len(ensayos),
        "celdas": filas,
        "seleccion": decision,
        "economia_unitaria": finops.economia_unitaria(filas, decision),
        "precios": {k: v for k, v in tabla_de_precios().items() if not k.startswith("_")},
    }


def fijadas_de(valores: list[str], parser: argparse.ArgumentParser) -> dict[str, int]:
    """`["CIM=2", "PIM=1"]` -> `{"CIM": 2, "PIM": 1}`."""
    fijadas = {}
    for valor in valores:
        agente, _, version = valor.partition("=")
        if agente.upper() not in AGENTES or not version.isdigit():
            parser.error(f"--prompts espera AGENTE=VERSION con AGENTE en {AGENTES}: {valor!r}")
        fijadas[agente.upper()] = int(version)
    return fijadas


def main() -> int:
    parser = argparse.ArgumentParser(description="Ensayos por agente con entradas congeladas.")
    parser.add_argument("--experimento", required=True)
    parser.add_argument("--agentes", nargs="+", default=list(AGENTES), choices=AGENTES)
    parser.add_argument("--modelos", nargs="+", default=list(catalogo()))
    parser.add_argument("--casos", nargs="+", default=list(CASOS))
    parser.add_argument("--repeticiones", type=int, default=1)
    parser.add_argument("--version", default="v1", help="Version de las referencias congeladas.")
    parser.add_argument("--macro-qa", action="store_true", help="Levanta el codigo de los ensayos CODE.")
    parser.add_argument("--max-intentos", type=int, default=None)
    parser.add_argument(
        "--prompts",
        nargs="+",
        default=[],
        metavar="AGENTE=VERSION",
        help="Version publicada de prompts por agente; por defecto, la activa.",
    )
    parser.add_argument(
        "--escalado",
        action="store_true",
        help=(
            "Seleccion jerarquica (ADR-023): por agente, ejecuta los modelos del mas barato "
            "al mas caro y se detiene en el primero que cumple benchmarks/umbrales.json."
        ),
    )
    parser.add_argument("--si", action="store_true", help="Ejecuta de verdad (consume tokens).")
    parser.add_argument("--solo-informe", action="store_true")
    args = parser.parse_args()

    setup_logging()
    desconocidos = sorted(set(args.modelos) - set(catalogo()))
    if desconocidos:
        parser.error(f"Modelos fuera de benchmarks/modelos.json: {desconocidos}")
    if args.escalado:
        return escalar(args, parser)
    ensayos_repository.ensure_indexes()

    if not args.solo_informe:
        configuraciones = matriz(
            args.experimento, args.agentes, args.modelos, args.casos, args.repeticiones
        )
        registro = RegistroAtlas()
        pendientes = [c for c in configuraciones if not registro.existe(asdict(c))]
        print(f"Experimento {args.experimento}: {len(configuraciones)} ensayos, {len(pendientes)} pendientes.")

        prompts = prompts_del_experimento(fijadas_de(args.prompts, parser))
        print("Prompts: " + ", ".join(f"{a.value} v{p.version}" for a, p in prompts.items()))
        conflictos = conflictos_de_prompts(ensayos_repository.listar(args.experimento), prompts)
        if pendientes and conflictos:
            parser.error(
                f"El experimento {args.experimento} ya tiene ensayos de {conflictos} con otros "
                "prompts. Fija las versiones con que corrio (--prompts) o usa otro nombre de "
                "experimento."
            )
        if not args.si:
            print("Ejecucion en seco: anade --si para invocar a los modelos.")
            return 0

        precios = tabla_de_precios()
        metadatos = {"version_modelos": version_modelos(), "version_precios": precios["version"]}
        for i, documento in enumerate(
            ejecutar_matriz(
                pendientes,
                cargar_entradas=lambda caso: cargar_referencias(caso, args.version),
                construir_llm=lambda nombre: catalogo()[nombre].construir(),
                registro=registro,
                costear=lambda modelo, tokens: costo_o_nada(modelo, tokens, precios),
                macro_qa=args.macro_qa,
                max_intentos=args.max_intentos,
                metadatos=metadatos,
                prompts=prompts,
            ),
            start=1,
        ):
            print(
                f"[{i}/{len(pendientes)}] {documento['agente']:<4} {documento['modelo']:<16} "
                f"{documento['caso']:<22} r{documento['repeticion']} "
                f"-> {documento['estado']} ({documento['intentos']} int., "
                f"{documento['tokens'].get('total', 0)} tok, {documento['segundos']:.0f} s)"
            )

    resultado = informe(args.experimento, args.version)
    RESULTADOS.mkdir(parents=True, exist_ok=True)
    destino = RESULTADOS / f"{args.experimento}.json"
    destino.write_text(json.dumps(resultado, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"\nInforme: {destino.relative_to(RAIZ)}")
    for agente, fila in resultado["seleccion"]["agentes"].items():
        print(f"  {agente:<5} -> {fila['ganador']}  (CPAV {fila['cpav_usd']}, calidad {fila['calidad']})")
    return 0



def _ejecutar(configuraciones: list, args: argparse.Namespace, prompts: dict, registro: RegistroAtlas) -> None:
    """Ejecuta los ensayos pendientes de una lista de configuraciones."""
    pendientes = [c for c in configuraciones if not registro.existe(asdict(c))]
    precios = tabla_de_precios()
    metadatos = {"version_modelos": version_modelos(), "version_precios": precios["version"]}
    for i, documento in enumerate(
        ejecutar_matriz(
            pendientes,
            cargar_entradas=lambda caso: cargar_referencias(caso, args.version),
            construir_llm=lambda nombre: catalogo()[nombre].construir(),
            registro=registro,
            costear=lambda modelo, tokens: costo_o_nada(modelo, tokens, precios),
            macro_qa=args.macro_qa,
            max_intentos=args.max_intentos,
            metadatos=metadatos,
            prompts=prompts,
        ),
        start=1,
    ):
        print(
            f"  [{i}/{len(pendientes)}] {documento['agente']:<8} {documento['modelo']:<16} "
            f"{documento['caso']:<22} r{documento['repeticion']} -> {documento['estado']} "
            f"({documento['intentos']} int., {documento['tokens'].get('total', 0)} tok)"
        )


def escalar(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    """Seleccion jerarquica: por agente, del modelo mas barato hacia arriba (ADR-023).

    Solo se pagan los modelos necesarios: si el mas barato cumple los umbrales, los
    demas no se ejecutan. La ruta de escalado (que se probo y por que se subio) queda
    en el informe.
    """
    try:
        regla, umbrales = finops.cargar_regla_escalado(UMBRALES)
    except finops.UmbralesNoRegistrados as exc:
        parser.error(str(exc))
    precios = tabla_de_precios()
    orden = finops.orden_por_costo(args.modelos, lambda nombre: precio(nombre, precios), regla)
    print(f"Escalado {args.experimento}: orden por costo estimado -> {', '.join(orden)}")
    if not args.si:
        por_modelo = len(args.casos) * args.repeticiones
        print(
            f"Ejecucion en seco: como minimo {len(args.agentes) * por_modelo} ensayos (si el mas "
            f"barato basta en todos los agentes) y como maximo {len(args.agentes) * por_modelo * len(orden)}."
            " Anade --si para invocar a los modelos."
        )
        return 0

    ensayos_repository.ensure_indexes()
    registro = RegistroAtlas()
    prompts = prompts_del_experimento(fijadas_de(args.prompts, parser))
    resultado: dict[str, dict] = {}
    for agente in args.agentes:
        print(f"\n{agente}:")

        def evaluar(modelo: str, agente: str = agente) -> dict:
            _ejecutar(
                matriz(args.experimento, [agente], [modelo], args.casos, args.repeticiones),
                args, prompts, registro,
            )
            ensayos = [
                e for e in ensayos_repository.listar(args.experimento, sin_artefacto=False)
                if e["agente"] == agente and e["modelo"] == modelo
            ]
            enriquecer_con_calidad(ensayos, args.version)
            fila = finops.resumir_celda(ensayos)
            print(f"  {modelo}: validez {fila['exito_final']}, calidad {finops._calidad_de({'agente': agente, **fila})}")
            return fila

        resultado[agente] = finops.escalar(agente, orden, evaluar, regla)
        print(f"  -> elegido: {resultado[agente]['elegido']}")

    documento = informe(
        args.experimento, args.version, escalado={"umbrales": umbrales, "orden": orden, "agentes": resultado}
    )
    RESULTADOS.mkdir(parents=True, exist_ok=True)
    destino = RESULTADOS / f"{args.experimento}.json"
    destino.write_text(json.dumps(documento, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"\nInforme: {destino.relative_to(RAIZ)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
