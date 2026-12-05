"""OE3: causa de cada fallo del agente CODE en la corrida formal oe3-v3 (Cap. 6, Tabla 6.9)."""

from __future__ import annotations

import json
import re
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
PIPELINE = RAIZ / "mda_pipeline"
sys.path.insert(0, str(PIPELINE))

DESTINO = RAIZ / "evaluacion" / "oe3"
EXPERIMENTO = "oe3-v3"
MODELOS = ("gpt-6-luna", "deepseek-flash", "deepseek-v4-pro", "gpt-6.1-sol")
CASOS = ("simple_tienda_barrio", "tienda_mascotas", "facturacion_tienda",
         "kardex_llantas", "inventario_proveedores", "farmacia")
CAUSAS = ("modelo_arranque", "modelo", "indeterminado", "plan", "compartido", "entrada", "infraestructura")
ATRIBUIBLES = ("modelo_arranque", "modelo")


def _norm(texto: str) -> str:
    return re.sub(r"\s+", " ", str(texto or "")).strip().lower()


def _cargar_anclas() -> tuple[dict[str, dict], dict[str, set[str]]]:
    documento = json.loads((PIPELINE / "benchmarks" / "umbrales_v3.json").read_text(encoding="utf-8"))
    anclas = documento["agentes"]["CODE"]["anclas_aceptacion"]
    informes, precondiciones = {}, {}
    for caso in CASOS:
        informes[caso] = json.loads((RAIZ / anclas[caso]["informe"].replace("diagnostico/", "evaluacion/", 1)).read_text(encoding="utf-8"))
        pim = json.loads((PIPELINE / "benchmarks" / "referencias" / caso / "v5" / "pim.json")
                         .read_text(encoding="utf-8"))
        textos = set()
        for op in pim.get("operaciones", []):
            for pre in op.get("precondiciones") or []:
                textos.add(_norm(pre.get("texto") if isinstance(pre, dict) else pre))
        precondiciones[caso] = textos
    return informes, precondiciones


def _clave_criterio(c: dict) -> str:
    return f"{c.get('historia')}#{c.get('criterio')}"


def _falla_criterio(c: dict) -> bool:
    return c.get("estado") != "cumple"


def _falla_sonda(s: dict) -> bool:
    return s.get("clasificacion") != "conforme" or any(
        p.get("cumple") is False for p in s.get("postcondiciones") or [])


def _paso_fallido(c: dict) -> dict | None:
    return next((p for p in c.get("pasos") or [] if not p.get("correcto", True)), None)


def _plan_omite_creacion(c: dict, ancla: dict | None) -> bool:
    """El plan de la ancla crea antes del paso que falla algo (POST) que este plan no crea."""
    if not ancla or _falla_criterio(ancla):
        return False
    pasos = c.get("pasos") or []
    i = next((n for n, p in enumerate(pasos) if not p.get("correcto", True)), None)
    if i is None:
        return False
    operacion = pasos[i].get("operacion")
    previos = {p.get("ruta") for p in pasos[:i] if p.get("metodo") == "POST"}
    j = next((n for n, p in enumerate(ancla.get("pasos") or []) if p.get("operacion") == operacion), None)
    if j is None:
        return False
    de_la_ancla = {p.get("ruta") for p in (ancla.get("pasos") or [])[:j] if p.get("metodo") == "POST"}
    return bool(de_la_ancla - previos)


def _plan_usa_id_rechazado(c: dict) -> bool:
    """«la respuesta del paso N no trae 'id'» y el paso N fue un rechazo correcto (4xx esperado)."""
    m = re.search(r"paso (\d+) no trae 'id'", str(c.get("motivo") or ""))
    if not m:
        return False
    n = int(m.group(1))
    pasos = c.get("pasos") or []
    return 0 < n <= len(pasos) and 400 <= int(pasos[n - 1].get("codigo") or 0) < 500 and pasos[n - 1].get("correcto")


def _unidades(ensayo: dict) -> tuple[list[tuple[str, str, dict]], bool]:
    """(tipo, clave, dato) de cada unidad evaluada y si la app arranco por culpa del modelo."""
    mq = ensayo.get("macro_qa") or {}
    no_arranco = mq.get("veredicto") == "arranque_fallido" and mq.get("atribucion_arranque") == "modelo"
    llm = {c["operacion"] for c in (ensayo.get("artefacto") or {}).get("cuerpos", [])
           if "llm" in str(c.get("origen")).lower()}
    unidades = [("criterio", _clave_criterio(c), c) for c in (mq.get("aceptacion") or {}).get("criterios") or []]
    unidades += [("sonda", s["origen_pim"], s) for s in mq.get("sondas") or [] if s.get("origen_pim") in llm]
    return unidades, no_arranco


def main() -> int:
    from services import ensayos_repository

    informes, precondiciones = _cargar_anclas()
    falla_en_ancla: dict[tuple[str, str, str], bool] = {}
    criterio_ancla: dict[tuple[str, str], dict] = {}
    for caso, inf in informes.items():
        for c in (inf.get("aceptacion") or {}).get("criterios") or []:
            falla_en_ancla[(caso, "criterio", _clave_criterio(c))] = _falla_criterio(c)
            criterio_ancla[(caso, _clave_criterio(c))] = c
        for s in inf.get("sondas") or []:
            clave = (caso, "sonda", s.get("origen_pim"))
            falla_en_ancla[clave] = falla_en_ancla.get(clave, False) or _falla_sonda(s)

    ensayos = [e for e in ensayos_repository.listar(EXPERIMENTO, sin_artefacto=False) if e["agente"] == "CODE"]
    # Fallos por (caso, tipo, clave) y modelo, para la regla del fallo compartido.
    fallos: dict[tuple, Counter] = defaultdict(Counter)
    ejecutados: dict[tuple, Counter] = defaultdict(Counter)
    por_ensayo = []
    for e in ensayos:
        unidades, no_arranco = _unidades(e)
        por_ensayo.append((e, unidades, no_arranco))
        if no_arranco:
            continue
        for tipo, clave, dato in unidades:
            k = (e["caso"], tipo, clave)
            ejecutados[k][e["modelo"]] += 1
            falla = _falla_criterio(dato) if tipo == "criterio" else _falla_sonda(dato)
            if falla:
                fallos[k][e["modelo"]] += 1

    def compartido(k: tuple) -> bool:
        modelos = [m for m in ejecutados[k] if ejecutados[k][m]]
        return len(modelos) >= 3 and all(fallos[k][m] >= min(2, ejecutados[k][m]) for m in modelos)

    filas = []
    for e, unidades, no_arranco in por_ensayo:
        for tipo, clave, dato in unidades:
            falla = _falla_criterio(dato) if tipo == "criterio" else _falla_sonda(dato)
            if not falla:
                continue
            k = (e["caso"], tipo, clave)
            paso = _paso_fallido(dato) if tipo == "criterio" else None
            detalle = str((paso or {}).get("detalle") or dato.get("motivo") or dato.get("motivo_rechazo") or "")
            ancla = criterio_ancla.get((e["caso"], clave)) if tipo == "criterio" else None
            if no_arranco:
                causa = "modelo_arranque"
            elif "docker no respond" in _norm(detalle) or "no se pudo limpiar" in _norm(detalle):
                causa = "infraestructura"
            elif falla_en_ancla.get(k):
                causa = "entrada"
            elif compartido(k):
                causa = "compartido"
            elif tipo == "criterio" and ancla is not None and not _falla_criterio(ancla) and (
                    (paso and paso.get("codigo") == 422 and "regla_negocio" in detalle and any(
                        pre and pre in _norm(detalle) for pre in precondiciones[e["caso"]]))
                    or _plan_omite_creacion(dato, ancla)
                    or _plan_usa_id_rechazado(dato)):
                causa = "plan"
            elif "restriccion" in _norm(detalle) or "restricción" in _norm(detalle):
                causa = "indeterminado"
            else:
                causa = "modelo"
            filas.append({
                "modelo": e["modelo"], "caso": e["caso"], "repeticion": e["repeticion"], "tipo": tipo,
                "clave": clave, "causa": causa, "detalle": detalle[:240],
            })

    # Metricas por ensayo: evaluables = unidades del ensayo; atribuibles = fallos de causa modelo.
    resumen: dict[str, dict] = {}
    for modelo in MODELOS:
        por_caso: dict[str, list[float]] = defaultdict(list)
        por_caso_pesimista: dict[str, list[float]] = defaultdict(list)
        causas = Counter()
        for e, unidades, _ in por_ensayo:
            if e["modelo"] != modelo:
                continue
            criterios = [u for u in unidades if u[0] == "criterio"]
            propias = [f for f in filas if f["modelo"] == modelo and f["caso"] == e["caso"]
                       and f["repeticion"] == e["repeticion"]]
            causas.update((f["tipo"], f["causa"]) for f in propias)
            if criterios:
                malos = sum(1 for f in propias if f["tipo"] == "criterio" and f["causa"] in ATRIBUIBLES)
                dudosos = sum(1 for f in propias if f["tipo"] == "criterio" and f["causa"] == "indeterminado")
                por_caso[e["caso"]].append(1 - malos / len(criterios))
                por_caso_pesimista[e["caso"]].append(1 - (malos + dudosos) / len(criterios))
        medias = {c: round(statistics.fmean(v), 4) for c, v in sorted(por_caso.items(), key=lambda x: CASOS.index(x[0]))}
        pesimistas = {c: round(statistics.fmean(v), 4) for c, v in por_caso_pesimista.items()}
        resumen[modelo] = {
            "aceptacion_atribuible_por_caso": medias,
            "aceptacion_atribuible": round(statistics.fmean(medias.values()), 4) if medias else None,
            "aceptacion_atribuible_pesimista": round(statistics.fmean(pesimistas.values()), 4) if pesimistas else None,
            "peor_caso": min(medias, key=medias.__getitem__) if medias else None,
            "fallos_por_causa": {f"{t}/{c}": n for (t, c), n in sorted(causas.items())},
        }

    DESTINO.mkdir(parents=True, exist_ok=True)
    documento = {
        "experimento": EXPERIMENTO,
        "generado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "naturaleza": "Analisis posterior a la corrida, declarado; no cambia la regla registrada (umbrales_v3).",
        "reglas": __doc__.split("Escribe")[0].strip(),
        "resumen": resumen,
        "fallos": filas,
    }
    (DESTINO / "code_por_causa.json").write_text(json.dumps(documento, ensure_ascii=False, indent=1), encoding="utf-8")

    lineas = ["# CODE por causa (oe3-v3)", "", "Fallos (criterios y sondas de rutas LLM) por causa:", "",
              "| Modelo | " + " | ".join(CAUSAS) + " | Atribuible | Pesimista | Peor caso |",
              "|---|" + "---|" * (len(CAUSAS) + 3)]
    for modelo, r in resumen.items():
        cuenta = Counter()
        for clave, n in r["fallos_por_causa"].items():
            cuenta[clave.split("/")[1]] += n
        lineas.append(f"| {modelo} | " + " | ".join(str(cuenta[c]) for c in CAUSAS)
                      + f" | {r['aceptacion_atribuible']} | {r['aceptacion_atribuible_pesimista']} | {r['peor_caso']} |")
    lineas += ["", "Aceptacion atribuible al modelo por caso:", "",
               "| Modelo | " + " | ".join(CASOS) + " |", "|---|" + "---|" * len(CASOS)]
    for modelo, r in resumen.items():
        lineas.append(f"| {modelo} | " + " | ".join(str(r["aceptacion_atribuible_por_caso"].get(c, "-")) for c in CASOS) + " |")
    lineas += ["", "Fallos atribuidos al modelo o indeterminados (para revisar a mano):", ""]
    for f in filas:
        if f["causa"] in ("modelo", "indeterminado"):
            lineas.append(f"- {f['modelo']} · {f['caso']} r{f['repeticion']} · {f['tipo']} {f['clave']} · "
                          f"{f['causa']} · {f['detalle'][:160]}")
    (DESTINO / "code_por_causa.md").write_text("\n".join(lineas) + "\n", encoding="utf-8")
    print("\n".join(lineas))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
