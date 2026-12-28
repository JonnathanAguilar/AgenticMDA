"""OE3: mide la aceptacion de CODE con un plan unico por caso, escrito el dia de la medicion.

El plan de aceptacion traduce los criterios congelados del caso a pasos HTTP y es parte del
instrumento. Para que la variacion medida sea la del modelo y no la del plan:

  1. Por caso, la Macro-QA levanta el codigo de la ejecucion v5 aprobada (la ancla) y pide el
     plan al agente de aceptacion (deepseek-flash), que lo valida como siempre. Ese plan queda
     en benchmarks/planes_aceptacion/<caso>.json y la aceptacion obtenida es la ancla del caso.
  2. Con ese mismo plan se miden todos los ensayos de CODE del experimento: solo se repite la
     Macro-QA sobre el codigo ya generado, sin volver a llamar al modelo de CODE.

Todo corre el mismo dia: el plan usa la fecha del negocio («hoy») y la aplicacion generada
tambien, de modo que un informe «del dia» o una fecha de movimiento coinciden.

Uso, desde mda_pipeline:
    python benchmarks/medir_code.py            # en seco: casos, ensayos y anclas
    python benchmarks/medir_code.py --si
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from benchmarks.arnes import PLANES_ACEPTACION, _macro_qa, cargar_referencias, prompts_del_experimento  # noqa: E402
from benchmarks.congelar_entradas import CASOS_OE3  # noqa: E402

VERSION = "v5"
REGISTRO = PLANES_ACEPTACION / "_registro.json"


def _aceptacion(informe: dict[str, Any]) -> float | None:
    criterios = (informe.get("aceptacion") or {}).get("criterios") or []
    return round(sum(c.get("estado") == "cumple" for c in criterios) / len(criterios), 4) if criterios else None


def _plan_del_dia(caso: str, instrumento: dict[str, Any], umbrales: dict[str, Any]) -> tuple[dict, float | None]:
    """Mide el codigo de la ancla sin plan previo y se queda con el plan que escribio el agente."""
    from agents.qa_agent import ejecutar_macro_qa
    from services.aceptacion_congelada import congelados_de

    ancla = umbrales["agentes"]["CODE"]["anclas_aceptacion"][caso]
    code = json.loads((RAIZ.parent / Path(ancla["informe"]).parent / "code.json").read_text(encoding="utf-8"))
    entradas = cargar_referencias(caso, VERSION)
    estado = {"run_id": f"ancla-{caso}", "psm": entradas.psm, "pim": entradas.pim, "code": code,
              "cim": entradas.cim, "criterios_aceptacion": congelados_de(caso).model_dump(mode="json")}
    capturado: dict[str, Any] = {}
    with tempfile.TemporaryDirectory(prefix="mda-ancla-") as directorio:
        informe = ejecutar_macro_qa(
            estado, directorio_base=directorio, paquete_aceptacion=instrumento["paquete"],
            llm=instrumento["llm"], al_planificar=lambda plan: capturado.update(plan=plan))
    if "plan" not in capturado:
        raise SystemExit(f"{caso}: el agente de aceptacion no dejo un plan valido; no se mide con un plan rescatado.")
    return capturado["plan"], _aceptacion(informe)


def medir_lote(casos: list[str], umbrales: dict[str, Any]) -> None:
    """Cap. 5: la Macro-QA del lote de verificacion con el instrumento final.

    El codigo de cada caso es el de la ejecucion v5 aprobada (la misma de la ancla) y el plan
    es el del dia ya registrado, sin volver a llamar al agente de aceptacion. Guarda el
    informe completo en diagnostico/oe2/macroqa_lote/<caso>.json.
    """
    from agents.qa_agent import ejecutar_macro_qa
    from benchmarks.arnes import plan_congelado
    from services.aceptacion_congelada import congelados_de

    destino = RAIZ.parent / "diagnostico" / "oe2" / "macroqa_lote"
    destino.mkdir(parents=True, exist_ok=True)
    for caso in casos:
        ancla = umbrales["agentes"]["CODE"]["anclas_aceptacion"][caso]
        carpeta = RAIZ.parent / Path(ancla["informe"]).parent
        code = json.loads((carpeta / "code.json").read_text(encoding="utf-8"))
        entradas = cargar_referencias(caso, VERSION)
        estado = {"run_id": f"lote-{caso}", "psm": entradas.psm, "pim": entradas.pim, "code": code,
                  "cim": entradas.cim, "criterios_aceptacion": congelados_de(caso).model_dump(mode="json")}
        with tempfile.TemporaryDirectory(prefix="mda-lote-") as directorio:
            informe = ejecutar_macro_qa(estado, directorio_base=directorio, plan_previo=plan_congelado(caso))
        informe["_medicion"] = {"run_id": ancla["run_id"], "plan_sha256": ancla.get("plan_sha256"),
                                "fecha": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        (destino / f"{caso}.json").write_text(json.dumps(informe, ensure_ascii=False, indent=1, default=str),
                                             encoding="utf-8")
        m = informe.get("metricas") or {}
        print(f"[lote] {caso}: nivel {informe.get('nivel_alcanzado')}, conformes {m.get('conformes')}/"
              f"{m.get('rutas_totales')}, real {m.get('tasa_real')}, ajustada {m.get('tasa_conformidad_ajustada')}, "
              f"semantica {m.get('tasa_semantica')}, aceptacion {_aceptacion(informe)}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--experimento", default="oe3-v3")
    parser.add_argument("--casos", nargs="+", default=list(CASOS_OE3), choices=CASOS_OE3)
    parser.add_argument("--si", action="store_true")
    parser.add_argument("--lote", action="store_true",
                        help="Solo el lote del Cap. 5: el codigo de las anclas con el plan ya registrado.")
    args = parser.parse_args()

    from config.logging_config import setup_logging
    from services import ensayos_repository

    setup_logging()
    umbrales = json.loads((RAIZ / "benchmarks" / "umbrales_v3.json").read_text(encoding="utf-8"))
    if args.lote:
        if not args.si:
            print(f"Lote: {len(args.casos)} casos con el plan registrado. En seco: anade --si.")
            return 0
        medir_lote(args.casos, umbrales)
        return 0
    ensayos = [e for e in ensayos_repository.listar(args.experimento, sin_artefacto=False)
               if e["agente"] == "CODE" and e["caso"] in args.casos and e.get("estado") == "valido"]
    print(f"{args.experimento}: {len(args.casos)} anclas y {len(ensayos)} ensayos de CODE a medir.")
    if not args.si:
        print("En seco: anade --si para medir (Docker y un plan por caso con deepseek-flash).")
        return 0

    from benchmarks.run_oe3 import _instrumento

    instrumento = _instrumento(prompts_del_experimento())
    registro = json.loads(REGISTRO.read_text(encoding="utf-8")) if REGISTRO.is_file() else {}
    coleccion = ensayos_repository._ensayos()
    for caso in args.casos:
        plan, ancla = _plan_del_dia(caso, instrumento, umbrales)
        texto = json.dumps(plan, ensure_ascii=False, indent=1, sort_keys=True)
        # Saltos de linea fijos: la huella se calcula sobre este texto, no sobre lo que escriba Windows.
        (PLANES_ACEPTACION / f"{caso}.json").write_text(texto, encoding="utf-8", newline="\n")
        registro[caso] = {
            "fecha": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "sha256": hashlib.sha256(texto.encode("utf-8")).hexdigest(),
            "escenarios": len(plan.get("escenarios", [])),
            "aceptacion_ancla": ancla,
        }
        REGISTRO.write_text(json.dumps(registro, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[ancla] {caso}: plan de {len(plan.get('escenarios', []))} escenarios, aceptacion {ancla}", flush=True)
        entradas = cargar_referencias(caso, VERSION)
        for e in [x for x in ensayos if x["caso"] == caso]:
            informe = _macro_qa(entradas, e["artefacto"], e["ensayo_id"] if "ensayo_id" in e else
                                f"ens-{e['modelo']}-{caso}-{e['repeticion']}", instrumento)
            coleccion.update_one(
                {k: e[k] for k in ("experimento", "agente", "modelo", "caso", "repeticion")},
                {"$set": {"macro_qa": informe, "plan_aceptacion_sha256": registro[caso]["sha256"]}})
            print(f"  {e['modelo']:<16} r{e['repeticion']} -> aceptacion {_aceptacion(informe)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
