"""OE2 desde el lote de verificacion: intentos hasta la validez por agente (Fig. 5.1)."""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
REGRESION = RAIZ / "evaluacion" / "regresion"
DESTINO = RAIZ / "mda_pipeline" / "benchmarks" / "resultados" / "oe2-v2.json"
# Agentes con LLM en el lote (ARQ y PATRONES se omiten en la regresion; el PSM es determinista).
AGENTES = ("REQUISITOS", "CIM", "PIM", "CODE")
COTA = 3


def _corridas(seleccion: str) -> list[tuple[str, dict, dict]]:
    vuelta, _, casos = seleccion.partition(":")
    elegidos = set(casos.split(",")) if casos else None
    salida = []
    for resumen in sorted((REGRESION / vuelta).glob("*/c*/resumen.json")):
        if elegidos is not None and resumen.parent.parent.name not in elegidos:
            continue
        r = json.loads(resumen.read_text(encoding="utf-8"))
        estado = json.loads((resumen.parent / "estado_final.json").read_text(encoding="utf-8"))
        salida.append((resumen.parent.parent.name, r, estado))
    return salida


def main(vueltas: list[str]) -> int:
    distribucion: dict[str, Counter] = defaultdict(Counter)
    ensayos: Counter = Counter()
    validos: Counter = Counter()
    detalle = []
    for vuelta in vueltas:
        for caso, resumen, estado in _corridas(vuelta):
            vuelta_corta = vuelta.partition(":")[0]
            completada = str(resumen.get("status", "")).lower().endswith("completed")
            detenida = None if completada else str(estado.get("current_layer") or "")
            intentos = resumen.get("attempts") or {}
            for agente in AGENTES:
                n = intentos.get(agente)
                if not n:
                    continue  # la corrida no paso por este agente (semilla)
                ensayos[agente] += 1
                agoto = detenida is not None and detenida.upper().endswith(agente)
                validos[agente] += 0 if agoto else 1
                distribucion[agente][str(min(int(n), COTA))] += 1
            detalle.append({"vuelta": vuelta_corta, "caso": caso, "status": resumen.get("status"),
                            "attempts": intentos, "run_id": resumen.get("run_id")})
    documento = {
        "experimento": "oe2-v2",
        "fuente": f"lote de verificacion {', '.join(vueltas)} (evaluacion/regresion), una corrida por caso",
        "modelo": sorted({str(r.get("modelo", "")) for v in vueltas for _, r, _ in _corridas(v)}),
        "cota_intentos": COTA,
        "nota": "Los intentos de CODE incluyen las rondas de reparacion en ejecucion (la Macro-QA "
                "devuelve el fallo al agente); las corridas hexagonales arrancan en el PSM y solo aportan CODE.",
        "generado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "celdas": [
            {"agente": a, "ensayos": ensayos[a], "validos": validos[a],
             "intentos_distribucion": dict(sorted(distribucion[a].items()))}
            for a in AGENTES if ensayos[a]
        ],
        "corridas": detalle,
    }
    DESTINO.write_text(json.dumps(documento, ensure_ascii=False, indent=2), encoding="utf-8")
    for c in documento["celdas"]:
        print(c)
    print(f"-> {DESTINO}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
