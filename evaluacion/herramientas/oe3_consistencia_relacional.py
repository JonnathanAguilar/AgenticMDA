"""OE3: consistencia entre repeticiones mas alla de los nombres (Cap. 6).

Analisis posterior e informativo: no cambia la regla registrada ni la seleccion. Lee los ensayos validos de
`evaluacion/oe3/ensayos/oe3-v3/`, sin base de datos, y compara cada par de repeticiones del mismo caso y modelo. Media de los pares por caso y
luego de los casos, como la consistencia publicada.

  PIM. Todas las repeticiones parten del mismo CIM congelado: las entidades son terminos de su glosario y las reglas
  tienen el mismo identificador, asi que un cambio de nombre no se confunde con un cambio de significado.
     entidades    Jaccard de identificadores (reproduce la cifra publicada)
     relaciones   Jaccard de parejas de entidades relacionadas, sin mirar la cardinalidad
     cardinalidad de las parejas comunes, proporcion con la misma cardinalidad (normalizada: a 1-N b = b N-1 a)
     reglas       Jaccard de las reglas del CIM que alguna invariante formaliza
  CIM. glosario   Jaccard de identificadores (reproduce la cifra publicada)
     equivalente  igual, emparejando uno a uno los terminos que comparten identificador, termino o sinonimo

    python evaluacion/herramientas/oe3_consistencia_relacional.py

Escribe evaluacion/oe3/consistencia_relacional.{json,md}.
"""

from __future__ import annotations

import itertools
import json
import statistics
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "mda_pipeline"))

from benchmarks.oe3 import jaccard  # noqa: E402
import oe3_ensayos  # noqa: E402

DESTINO = RAIZ / "evaluacion" / "oe3"
INVERSA = {"uno_a_muchos": "muchos_a_uno", "muchos_a_uno": "uno_a_muchos"}
MEDIDAS = {"PIM": ("entidades", "relaciones", "cardinalidad", "reglas"), "CIM": ("glosario", "equivalente")}


def normal(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower().replace("_", " "))
    return " ".join("".join(c for c in s if not unicodedata.combining(c)).split())


def relaciones(pim: dict) -> dict[tuple[str, str], frozenset]:
    pares = defaultdict(list)
    for r in pim["relaciones"]:
        a, b, c = r["origen"], r["destino"], r["cardinalidad"]
        if a > b:
            a, b, c = b, a, INVERSA.get(c, c)
        pares[(a, b)].append(c)
    return {k: tuple(sorted(v)) for k, v in pares.items()}


def comparar_pim(x: dict, y: dict) -> dict:
    rx, ry = relaciones(x), relaciones(y)
    comunes = set(rx) & set(ry)
    reglas = lambda p: {i["origen_cim"] for e in p["entidades"] for i in e.get("invariantes", []) if i.get("origen_cim")}  # noqa: E731
    return {
        "entidades": jaccard({e["identificador"] for e in x["entidades"]}, {e["identificador"] for e in y["entidades"]}),
        "relaciones": jaccard(set(rx), set(ry)),
        "cardinalidad": sum(rx[k] == ry[k] for k in comunes) / len(comunes) if comunes else None,
        "reglas": jaccard(reglas(x), reglas(y)),
    }


def comparar_cim(x: dict, y: dict) -> dict:
    formas = lambda c: [{normal(f) for f in (t["identificador"], t["termino"], *t.get("sinonimos", [])) if f} for t in c["glosario"]]  # noqa: E731
    fx, fy = formas(x), formas(y)
    pareja: dict[int, int] = {}

    def buscar(i: int, vistos: set[int]) -> bool:
        for j, g in enumerate(fy):
            if j not in vistos and fx[i] & g:
                vistos.add(j)
                if j not in pareja or buscar(pareja[j], vistos):
                    pareja[j] = i
                    return True
        return False

    n = sum(buscar(i, set()) for i in range(len(fx)))
    return {"glosario": jaccard({t["identificador"] for t in x["glosario"]}, {t["identificador"] for t in y["glosario"]}),
            "equivalente": n / (len(fx) + len(fy) - n)}


def main() -> int:
    grupos = defaultdict(list)
    for e in oe3_ensayos.listar("oe3-v3", sin_artefacto=False):
        if e["agente"] in MEDIDAS and e["estado"] == "valido" and e.get("artefacto"):
            grupos[(e["agente"], e["modelo"], e["caso"])].append(e["artefacto"])
    por_caso: dict = defaultdict(lambda: defaultdict(dict))
    for (agente, modelo, caso), arts in sorted(grupos.items()):
        pares = [(comparar_pim if agente == "PIM" else comparar_cim)(a, b) for a, b in itertools.combinations(arts, 2)]
        for m in MEDIDAS[agente]:
            v = [p[m] for p in pares if p[m] is not None]
            if v:
                por_caso[f"{agente}/{modelo}"][m][caso] = round(statistics.fmean(v), 4)
    publicadas = json.loads((RAIZ / "mda_pipeline/benchmarks/resultados/oe3-v3.json").read_text(encoding="utf-8"))["celdas"]
    salida, md = {}, ["# Consistencia entre repeticiones: nombres, relaciones y reglas (oe3-v3)", "", "| Agente | Modelo | Medida | Media | Min. | Mediana | Max. | Peor caso |", "|---|---|---|---|---|---|---|---|"]
    for celda, medidas in por_caso.items():
        agente, modelo = celda.split("/")
        for m, casos in medidas.items():
            v = list(casos.values())
            r = {"media": round(statistics.fmean(v), 4), "minimo": min(v), "mediana": round(statistics.median(v), 4), "maximo": max(v), "peor_caso": min(casos, key=casos.get), "por_caso": casos}
            salida.setdefault(celda, {})[m] = r
            md.append(f"| {agente} | {modelo} | {m} | {r['media']:.3f} | {r['minimo']:.3f} | {r['mediana']:.3f} | {r['maximo']:.3f} | {r['peor_caso']} ({len(v)} casos) |")
        base, clave = (("glosario", "consistencia_glosario") if agente == "CIM" else ("entidades", "consistencia_entidades"))
        oficial = publicadas[agente][modelo]["metricas_v2"][clave]
        if abs(oficial - salida[celda][base]["media"]) > 0.0002:
            print("AVISO no reproduce", celda, oficial, salida[celda][base]["media"])
    (DESTINO / "consistencia_relacional.json").write_text(json.dumps(salida, ensure_ascii=False, indent=1), encoding="utf-8")
    (DESTINO / "consistencia_relacional.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
