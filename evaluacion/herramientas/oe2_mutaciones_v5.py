"""OE2: pruebas de mutacion del Micro-QA sobre las entradas v5 congeladas (Cap. 5)."""

from __future__ import annotations

import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
PIPELINE = RAIZ / "mda_pipeline"
sys.path.insert(0, str(PIPELINE))

from benchmarks.congelar_entradas import CARPETA, CASOS_OE3, REFERENCIAS, REGRESION  # noqa: E402
from benchmarks.mutaciones import evaluar, resumir  # noqa: E402

VERSION = "v5"
DESTINO = RAIZ / "evaluacion" / "oe2" / "mutaciones_v5.json"


def _cargar(caso: str) -> tuple[dict, dict]:
    directorio = REFERENCIAS / caso / VERSION
    origen = json.loads((directorio / "origen.json").read_text(encoding="utf-8"))
    refs = {
        capa: json.loads((directorio / f"{capa}.json").read_text(encoding="utf-8"))
        for capa in ("cim", "pim", "psm")
    }
    corrida = REGRESION / origen["vuelta"] / CARPETA[caso] / origen["corrida"]
    refs["code"] = json.loads((corrida / "code.json").read_text(encoding="utf-8"))
    # ADR-061: los requisitos aprobados, para la revision semantica del CIM.
    aprobados = directorio / "requisitos_aprobados.json"
    if aprobados.is_file():
        refs["requisitos"] = json.loads(aprobados.read_text(encoding="utf-8"))
        refs["verificar_semantica"] = True
    return refs, origen


def _dispersion(valores: dict[str, float]) -> dict:
    serie = list(valores.values())
    return {"por_caso": valores, "min": min(serie), "max": max(serie),
            "mediana": round(statistics.median(serie), 4), "media": round(statistics.mean(serie), 4),
            "peor_caso": min(valores, key=valores.get)}


def main() -> int:
    casos = []
    for caso in CASOS_OE3:
        refs, origen = _cargar(caso)
        try:
            resultados = evaluar(refs)
        except ValueError as exc:
            # Una referencia que no pasa su propio Micro-QA invalida la medicion del caso.
            casos.append({"caso": caso, "run_id": origen["run_id"], "error": str(exc)[:500]})
            print(f"{caso}: referencia invalida, se omite")
            continue
        resumen = resumir(resultados)
        casos.append({"caso": caso, "vuelta": origen["vuelta"], "run_id": origen["run_id"],
                      "resumen": resumen,
                      "mutaciones": [r.__dict__ for r in resultados]})
        e, s = resumen["esperadas"], resumen["semanticas"]
        print(f"{caso:<24} estructurales {e['detectadas']}/{e['mutaciones']}  "
              f"semanticas {s['detectadas']}/{s['mutaciones']}  no aplicables {len(resumen['no_aplicables'])}"
              f"  falsos negativos {resumen['falsos_negativos']}")

    medidos = [c for c in casos if "resumen" in c]
    documento = {
        "experimento": "oe2-mutaciones-v5",
        "fuente": f"benchmarks/referencias/<caso>/{VERSION} (cim, pim, psm) y code.json de la corrida de origen",
        "nota": "Estructurales = mutaciones que un contrato estructural deberia detectar (tasa de deteccion); "
                "semanticas = limite declarado, se informan aparte. Las no aplicables quedan fuera de las tasas.",
        "generado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "deteccion_estructural": _dispersion(
            {c["caso"]: c["resumen"]["esperadas"]["tasa"] for c in medidos}),
        "semanticas_detectadas": {c["caso"]: f"{c['resumen']['semanticas']['detectadas']}/"
                                  f"{c['resumen']['semanticas']['mutaciones']}" for c in medidos},
        "casos": casos,
    }
    DESTINO.parent.mkdir(parents=True, exist_ok=True)
    DESTINO.write_text(json.dumps(documento, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"-> {DESTINO.relative_to(RAIZ)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
