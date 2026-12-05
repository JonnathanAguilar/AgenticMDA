"""OE3: datos por caso y detalle del acuerdo para el Cap. 6 (tablas y Figs. 6.1 y 6.2)."""

from __future__ import annotations

import itertools
import json
import random
import statistics
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
PIPELINE = RAIZ / "mda_pipeline"
sys.path.insert(0, str(PIPELINE))

RESULTADOS = PIPELINE / "benchmarks" / "resultados"
JUICIOS = RESULTADOS / "juicios"
DESTINO = RAIZ / "evaluacion" / "oe3"
EXPERIMENTO = "oe3-v3"
MODELOS = ("gpt-6-luna", "deepseek-flash", "deepseek-v4-pro", "gpt-6.1-sol")
CASOS = ("simple_tienda_barrio", "tienda_mascotas", "facturacion_tienda",
         "kardex_llantas", "inventario_proveedores", "farmacia")
VALOR = {"cubierto": 1.0, "parcial": 0.5, "ausente": 0.0, "trazado": 1.0, "inventado": 0.0, "contradice": 0.0}


def _leer(ruta: Path):
    return json.loads(ruta.read_text(encoding="utf-8"))


def _resumen(por_caso: dict[str, float]) -> dict:
    valores = list(por_caso.values())
    return {
        "por_caso": {c: round(v, 4) for c, v in por_caso.items()},
        "minimo": round(min(valores), 4), "mediana": round(statistics.median(valores), 4),
        "maximo": round(max(valores), 4), "peor_caso": min(por_caso, key=por_caso.__getitem__),
    }


def por_caso() -> dict:
    from benchmarks import oe3
    from benchmarks.run_oe3 import VERSION, cargar_referencias
    from services import ensayos_repository

    informe = _leer(RESULTADOS / f"{EXPERIMENTO}.json")
    anclas = oe3.anclas_de_aceptacion(informe["umbrales"])
    juicios = [r for r in _leer(JUICIOS / f"{EXPERIMENTO}--principal.json") if r.get("pasada", 1) == 1]
    ensayos = ensayos_repository.listar(EXPERIMENTO, sin_artefacto=False)
    entradas = {caso: cargar_referencias(caso, VERSION) for caso in CASOS}
    for ensayo in ensayos:
        ensayo["metricas_v2"] = oe3.metricas_del_ensayo(ensayo, entradas[ensayo["caso"]])
    salida: dict = {"anclas_aceptacion": anclas, "anclas_f1": informe["anclas"], "agentes": {}}
    for agente, clave in (("CIM", "glosario"), ("PIM", "entidades"), ("CODE", None)):
        salida["agentes"][agente] = {}
        for modelo in MODELOS:
            propios = [e for e in ensayos if e["agente"] == agente and e["modelo"] == modelo
                       and e.get("estado") == "valido"]
            fila: dict = {}
            if clave:
                consistencia = {}
                for caso in CASOS:
                    conjuntos = [set(e["metricas_v2"][clave]) for e in propios
                                 if e["caso"] == caso and (e.get("metricas_v2") or {}).get(clave) is not None]
                    pares = [oe3.jaccard(a, b) for a, b in itertools.combinations(conjuntos, 2)]
                    if pares:
                        consistencia[caso] = statistics.fmean(pares)
                fila["consistencia"] = _resumen(consistencia)
                fila["f1_por_ensayo"] = {
                    caso: sorted(r["puntaje"]["f1"] for r in juicios
                                 if r["agente"] == agente and r["modelo"] == modelo and r["caso"] == caso
                                 and r["puntaje"].get("f1") is not None)
                    for caso in CASOS}
            else:
                fila["aceptacion_relativa_por_ensayo"] = {
                    caso: sorted(oe3.aceptacion_relativa((e.get("metricas_v2") or {}).get("aceptacion"), anclas.get(caso))
                                 for e in propios if e["caso"] == caso)
                    for caso in CASOS}
            salida["agentes"][agente][modelo] = fila
    return salida


def _estados(juicio: dict) -> dict[str, str]:
    from benchmarks import juez

    return {v["identificador"]: juez._estado(v)
            for v in juicio.get("cobertura", []) + juicio.get("fidelidad", []) + juicio.get("cuerpos", [])}


def _f1(cobertura: list[str], fidelidad: list[str]) -> dict[str, float]:
    c = [VALOR[x] for x in cobertura if x in VALOR]
    f = [VALOR[x] for x in fidelidad if x in VALOR]
    a, b = statistics.fmean(c), statistics.fmean(f)
    return {"cobertura": round(a, 4), "fidelidad": round(b, 4),
            "f1": round(0.0 if a + b == 0 else 2 * a * b / (a + b), 4)}


def acuerdo_detalle() -> dict:
    from benchmarks import juez

    principal = _leer(JUICIOS / f"{EXPERIMENTO}--principal.json")
    etiquetas = _leer(JUICIOS / f"etiquetas-{EXPERIMENTO}.json")["etiquetas"]
    muestra = {a["id"]: a for a in _leer(JUICIOS / f"muestra-{EXPERIMENTO}.json")["artefactos"]}
    pares_por_artefacto: dict[str, list[tuple[str, str]]] = {}
    grupos: dict[str, list[tuple[str, str]]] = {"CIM": [], "PIM": [], "cobertura": [], "fidelidad": []}
    artefactos = []
    for identificador, humanas in etiquetas.items():
        a = muestra[identificador]
        registro = next(r for r in principal if r.get("pasada", 1) == 1
                        and [r["agente"], r["modelo"], r["caso"], r["repeticion"]] == a["clave"][:4])
        veredictos = _estados(registro["juicio"])
        pares = [(humanas[e], veredictos[e]) for e in humanas if e in veredictos]
        pares_por_artefacto[identificador] = pares
        grupos[a["clave"][0]] += pares
        grupos["cobertura"] += [(humanas[e], veredictos[e]) for e in a["aprobados"] if e in veredictos]
        grupos["fidelidad"] += [(humanas[e], veredictos[e]) for e in a["candidatos"] if e in veredictos]
        artefactos.append({
            "id": identificador, "agente": a["clave"][0], "modelo": a["clave"][1], "caso": a["clave"][2],
            "autor": _f1([humanas[e] for e in a["aprobados"]], [humanas[e] for e in a["candidatos"]]),
            "juez": _f1([veredictos[e] for e in a["aprobados"] if e in veredictos],
                        [veredictos[e] for e in a["candidatos"] if e in veredictos]),
        })
    azar = random.Random(56)
    identificadores = list(pares_por_artefacto)
    kappas = sorted(
        k for k in (juez.kappa_ponderada([p for i in azar.choices(identificadores, k=len(identificadores))
                                          for p in pares_por_artefacto[i]]) for _ in range(5000))
        if k is not None)
    f1_autor = [a["autor"]["f1"] for a in artefactos]
    f1_juez = [a["juez"]["f1"] for a in artefactos]
    return {
        "kappa_total": juez.kappa_ponderada([p for v in pares_por_artefacto.values() for p in v]),
        "ic95_kappa_bootstrap_artefactos": [kappas[int(0.025 * len(kappas))], kappas[int(0.975 * len(kappas))]],
        "por_grupo": {n: {"kappa": juez.kappa_ponderada(p), "n": len(p),
                          "acuerdo_exacto": round(sum(x == y for x, y in p) / len(p), 4)}
                      for n, p in grupos.items()},
        "artefactos": artefactos,
        "f1_media_muestra": {"autor": round(statistics.fmean(f1_autor), 4), "juez": round(statistics.fmean(f1_juez), 4)},
        "spearman_f1_autor_juez": juez.spearman(f1_autor, f1_juez),
        "elementos_inventados_segun_autor": {
            "total": sum(1 for v in etiquetas.values() for x in v.values() if x == "inventado"),
            "juez_trazado": sum(1 for i, v in etiquetas.items() for e, x in v.items() if x == "inventado"
                                and dict(zip(v, [p[1] for p in pares_por_artefacto[i]])).get(e) == "trazado"),
        },
    }


def main() -> int:
    DESTINO.mkdir(parents=True, exist_ok=True)
    datos = por_caso()
    (DESTINO / "por_caso.json").write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    detalle = acuerdo_detalle()
    (DESTINO / "acuerdo_detalle.json").write_text(json.dumps(detalle, ensure_ascii=False, indent=1), encoding="utf-8")
    for agente in ("CIM", "PIM"):
        for modelo, fila in datos["agentes"][agente].items():
            c = fila["consistencia"]
            print(agente, modelo, "min", c["minimo"], c["peor_caso"], "med", c["mediana"], "max", c["maximo"], c["por_caso"])
    print({k: v for k, v in detalle.items() if k != "artefactos"})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
