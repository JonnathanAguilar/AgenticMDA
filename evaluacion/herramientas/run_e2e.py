"""Corrida end-to-end del pipeline para el diagnostico (sin UI, sin revision humana)."""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

RAIZ_REPO = Path(__file__).resolve().parents[2]
PIPELINE = RAIZ_REPO / "mda_pipeline"
sys.path.insert(0, str(PIPELINE))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from comun import costo_usd, volcar  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("nivel")
    ap.add_argument("corrida")
    ap.add_argument("archivo_nl")
    ap.add_argument("--sin-docker", action="store_true")
    # Carpeta bajo evaluacion/ donde se guarda la corrida: la regresion usa regresion/<fase>.
    ap.add_argument("--raiz", default="runs")
    # M5: criterios de aceptacion congelados. Por defecto, el aceptacion.json que esta junto
    # al texto (corpus/casos/<caso>/), si existe; si existe, tiene que estar congelado.
    ap.add_argument("--aceptacion", default=None, help="Archivo de criterios congelados.")
    # Las respuestas del autor a las preguntas del agente de requisitos, congeladas con la
    # hoja. Por defecto, el aclaraciones.json que esta junto al texto, si existe.
    ap.add_argument("--aclaraciones", default=None, help="Archivo de aclaraciones congeladas.")
    # Arranca en el PSM con los artefactos de otra corrida, para que solo difiera lo posterior.
    ap.add_argument("--semilla", default=None, help="Carpeta de una corrida guardada (requisitos, cim y pim).")
    # OE4: el modelo de una capa, con el nombre de benchmarks/modelos.json (CODE=gpt-6-luna).
    # Las capas que no se nombran usan el modelo de la configuracion.
    ap.add_argument("--modelo", action="append", default=[], metavar="CAPA=NOMBRE",
                    help="Modelo de una capa; se puede repetir.")
    args = ap.parse_args()
    modelos_de_capa: dict[str, str] = {}
    for par in args.modelo:
        capa, _, nombre = par.partition("=")
        if not nombre:
            raise SystemExit(f"--modelo espera CAPA=NOMBRE, no '{par}'.")
        modelos_de_capa[capa.strip().upper()] = nombre.strip()

    semilla = None
    if args.semilla:
        origen = Path(args.semilla)
        archivos = {"REQUISITOS": "requisitos.json", "CIM": "cim.json", "PIM": "pim.json"}
        faltan = [nombre for nombre in archivos.values() if not (origen / nombre).is_file()]
        if faltan:
            raise SystemExit(f"La corrida {origen} no tiene {', '.join(faltan)}: no se puede sembrar.")
        semilla = {capa: json.loads((origen / nombre).read_text(encoding="utf-8")) for capa, nombre in archivos.items()}

    # Antes de nada (ni Atlas ni carpetas): la hoja tiene que estar congelada y atada por
    # hash a este mismo texto; si no, no se mide.
    from services.aceptacion_congelada import leer, leer_aclaraciones, verificar

    archivo_nl = Path(args.archivo_nl)
    hoja = Path(args.aceptacion) if args.aceptacion else archivo_nl.with_name("aceptacion.json")
    junto = archivo_nl.with_name("aclaraciones.json")
    aclaraciones = Path(args.aclaraciones) if args.aclaraciones else (junto if junto.is_file() else None)
    criterios = None
    if args.aceptacion or hoja.is_file():
        try:
            criterios = leer(hoja)
            verificar(criterios, archivo_nl, aclaraciones)
        except ValueError as exc:
            raise SystemExit(f"No se mide con {hoja}:\n{exc}") from exc

    salida = RAIZ_REPO / "evaluacion" / args.raiz / args.nivel / args.corrida
    salida.mkdir(parents=True, exist_ok=True)

    from config.logging_config import setup_logging
    from config.settings import get_settings

    setup_logging()
    manejador = logging.FileHandler(salida / "pipeline.log", encoding="utf-8")
    manejador.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logging.getLogger().addHandler(manejador)

    settings = get_settings()
    from services.prompts_repository import resolver_juego
    from agents.prompts import referencia_del_juego

    juego = resolver_juego()  # lectura de agentic_mda
    settings.mongodb_db = "mda_diagnostico"  # a partir de aqui, todo se escribe aparte
    settings.proyectos_dir = ""  # las corridas de diagnostico no son proyectos
    settings.generated_output_dir = str(salida / "generated")
    if args.sin_docker:
        settings.enable_macro_qa = False

    from graph.pipeline import run_pipeline
    from schemas.state import LayerName, new_run_id

    llms = None
    if modelos_de_capa:
        from benchmarks.modelos import catalogo

        disponibles = catalogo()
        desconocidos = sorted(n for n in modelos_de_capa.values() if n not in disponibles)
        if desconocidos:
            raise SystemExit(f"Modelos fuera de benchmarks/modelos.json: {desconocidos}")
        llms = {LayerName(capa): disponibles[nombre].construir() for capa, nombre in modelos_de_capa.items()}

    nl = archivo_nl.read_text(encoding="utf-8")
    if aclaraciones is not None:
        # Lo que en la interfaz responde el usuario en la inspeccion de requisitos.
        from schemas.layers.aclaraciones import texto_con_aclaraciones

        nl = texto_con_aclaraciones(nl, leer_aclaraciones(aclaraciones).model_dump(mode="json"))
    criterios_aceptacion = criterios.model_dump(mode="json") if criterios else None
    run_id = new_run_id()
    inicio_utc = datetime.now(timezone.utc)
    t0 = time.perf_counter()
    error = None
    try:
        final = run_pipeline(
            nl, run_id=run_id, prompts=juego, persistir=True, recursion_limit=80,
            criterios_aceptacion=criterios_aceptacion,
            semilla={LayerName(c): a for c, a in semilla.items()} if semilla else None,
            desde=LayerName.PSM if semilla else None,
            llms=llms,
        )
    except Exception:  # noqa: BLE001
        import traceback

        error = traceback.format_exc()
        final = {}
    segundos = time.perf_counter() - t0

    volcar(salida, final)
    resumen = {
        "nivel": args.nivel,
        "corrida": args.corrida,
        "run_id": run_id,
        "inicio_utc": inicio_utc.isoformat(),
        "segundos": round(segundos, 1),
        "modelo": settings.llm_model,
        "estilo": settings.target_architecture.value,
        "semilla": Path(args.semilla).resolve().relative_to(RAIZ_REPO).as_posix() if args.semilla else None,
        "prompts": referencia_del_juego(juego),
        "status": str(final.get("status")),
        "attempts": final.get("attempts"),
        "token_usage": final.get("token_usage"),
        "timings": final.get("timings"),
        "modelos_por_capa": modelos_de_capa or None,
        "costo_usd": _costo_por_capa(final.get("token_usage") or {}, inicio_utc, modelos_de_capa, settings.llm_model),
        # M4: la tasa de cada ronda de la Macro-QA y lo que se devolvio al CODE.
        "rondas_en_ejecucion": final.get("rondas_en_ejecucion") or [],
        # M5: con que criterios de aceptacion se midio (caso, version y los dos SHA-256).
        "aceptacion_congelada": (
            {
                "caso": criterios.caso,
                "version": criterios.version,
                "sha256": criterios.sha256,
                "texto": criterios.texto,
                "texto_sha256": criterios.texto_sha256,
                "aclaraciones_sha256": criterios.aclaraciones_sha256,
            }
            if criterios
            else None
        ),
        "excepcion": error,
    }
    (salida / "resumen.json").write_text(
        json.dumps(resumen, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    print(json.dumps({k: resumen[k] for k in ("status", "attempts", "segundos", "costo_usd")}, default=str))
    return 0


def _costo_por_capa(uso: dict, momento: datetime, modelos: dict[str, str], por_defecto: str) -> dict:
    """El costo de cada capa con el precio de su propio modelo (una sola tarifa si no se nombran)."""
    if not modelos:
        return costo_usd(uso, momento)
    por_capa: dict[str, float] = {}
    for capa, tokens in uso.items():
        por_capa[capa] = costo_usd({capa: tokens}, momento, modelos.get(capa.upper(), por_defecto))["total"]
    return {"total": round(sum(por_capa.values()), 6), "por_capa": por_capa, "modelos": modelos}


if __name__ == "__main__":
    raise SystemExit(main())
