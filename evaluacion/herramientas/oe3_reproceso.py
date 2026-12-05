"""OE3: reprocesamiento de oe3-v3 desde los registros, sin llamadas a modelos y sin Atlas."""

from __future__ import annotations

import hashlib
import itertools
import json
import math
import random
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
PIPELINE = RAIZ / "mda_pipeline"
sys.path.insert(0, str(PIPELINE))

RESULTADOS = PIPELINE / "benchmarks" / "resultados"
JUICIOS = RESULTADOS / "juicios"
REFERENCIAS = PIPELINE / "benchmarks" / "referencias"
DESTINO = RAIZ / "evaluacion" / "oe3"
EXPERIMENTO = "oe3-v3"
AGENTES = ("CIM", "PIM", "CODE")
MODELOS = ("gpt-6-luna", "deepseek-flash", "deepseek-v4-pro", "gpt-6.1-sol")
CASOS = ("simple_tienda_barrio", "tienda_mascotas", "facturacion_tienda",
         "kardex_llantas", "inventario_proveedores", "farmacia")
REPETICIONES = (1, 2, 3)
LOGS_GENERACION = ("oe3-v3-generar-cim-pim.log", "oe3-v3-generar-code.log")
LOG_MEDICION = "oe3-v3-medir-code.log"
CONSISTENCIA = {"CIM": "consistencia_glosario", "PIM": "consistencia_entidades"}
DERIVADA = "patron P1, derivada"  # prefijo de las operaciones que agrega crud.py
PALABRAS_ACCESO = ("rol", "dueño", "dueno", "login", "ingreso", "clave", "credencial", "permis", "usuario")
SEMILLA = 20261108
REMUESTREOS = 10_000

_ENSAYO = re.compile(
    r"\]\s+(CIM|PIM|CODE)\s+(\S+)\s+(\S+)\s+r(\d+)\s+->\s+(\w+)\s+\((\d+) int\., (\d+) tok, ([^ ]+) USD\)")
_ANCLA = re.compile(r"\[ancla\] (\S+): plan de \d+ escenarios, aceptacion ([\d.]+)")
_ACEPTACION = re.compile(r"^\s+(\S+)\s+r(\d+) -> aceptacion ([\d.]+)")


# --------------------------------------------------------------------------
# Lectura
# --------------------------------------------------------------------------


def _leer(ruta: Path):
    return json.loads(ruta.read_text(encoding="utf-8"))


def _huella(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def _lineas(ruta: Path):
    return ruta.read_text(encoding="utf-8", errors="replace").splitlines()


def ensayos_de_los_logs() -> dict[tuple, dict]:
    """(agente, modelo, caso, repeticion) -> estado, intentos, tokens y costo. Gana la ultima linea."""
    ensayos: dict[tuple, dict] = {}
    for nombre in LOGS_GENERACION:
        for linea in _lineas(RESULTADOS / nombre):
            m = _ENSAYO.search(linea)
            if not m:
                continue
            agente, modelo, caso, rep, estado, intentos, tokens, costo = m.groups()
            ensayos[(agente, modelo, caso, int(rep))] = {
                "estado": estado, "intentos": int(intentos), "tokens": int(tokens),
                "costo_usd": None if costo == "None" else float(costo)}
    return ensayos


def aceptacion_de_los_logs() -> tuple[dict[tuple, float], dict[str, float]]:
    """Aceptacion por ensayo de CODE y de la ancla de cada caso (plan unico del 4-nov)."""
    por_ensayo: dict[tuple, float] = {}
    anclas: dict[str, float] = {}
    caso = None
    for linea in _lineas(RESULTADOS / LOG_MEDICION):
        m = _ANCLA.match(linea)
        if m:
            caso = m.group(1)
            anclas[caso] = float(m.group(2))
            continue
        m = _ACEPTACION.match(linea)
        if m and caso:
            por_ensayo[("CODE", m.group(1), caso, int(m.group(2)))] = float(m.group(3))
    return por_ensayo, anclas


def comprobar_contra_el_informe(ensayos: dict[tuple, dict], informe: dict) -> list[str]:
    """Los intentos que salen de los logs deben coincidir con las celdas oficiales."""
    diferencias = []
    for agente in AGENTES:
        for modelo in MODELOS:
            celda = informe["celdas"][agente][modelo]
            de_logs = Counter(str(e["intentos"]) for k, e in ensayos.items() if k[:2] == (agente, modelo))
            oficial = Counter({k: v for k, v in celda["intentos_distribucion"].items()})
            if de_logs != oficial:
                diferencias.append(f"{agente}/{modelo}: logs {dict(de_logs)} != informe {dict(oficial)}")
            validos = sum(1 for k, e in ensayos.items() if k[:2] == (agente, modelo) and e["estado"] == "valido")
            if validos != celda["validos"]:
                diferencias.append(f"{agente}/{modelo}: validos logs {validos} != informe {celda['validos']}")
    return diferencias


# --------------------------------------------------------------------------
# Estadistica
# --------------------------------------------------------------------------


def wilson(k: int, n: int, z: float = 1.959964) -> list[float] | None:
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    centro = (p + z * z / (2 * n)) / d
    margen = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0.0, centro - margen), 4), round(min(1.0, centro + margen), 4)]


def binomial_bilateral(a: int, b: int) -> float:
    """Prueba exacta bilateral con p = 0,5 sobre a exitos de a + b (McNemar exacta, signo)."""
    n = a + b
    if n == 0:
        return 1.0
    cola = sum(math.comb(n, i) for i in range(min(a, b) + 1)) / 2**n
    return round(min(1.0, 2 * cola), 4)


def holm(valores: dict[str, float]) -> dict[str, float]:
    orden = sorted(valores, key=valores.__getitem__)
    m = len(orden)
    ajustados, previo = {}, 0.0
    for i, clave in enumerate(orden):
        previo = max(previo, min(1.0, (m - i) * valores[clave]))
        ajustados[clave] = round(previo, 4)
    return ajustados


def bootstrap_casos(por_caso: dict[str, list[int]], rng: random.Random) -> list[float]:
    """IC95 percentil remuestreando casos completos (las repeticiones de un caso van juntas)."""
    casos = list(por_caso)
    medias = []
    for _ in range(REMUESTREOS):
        elegidos = [rng.choice(casos) for _ in casos]
        valores = [v for c in elegidos for v in por_caso[c]]
        medias.append(sum(valores) / len(valores))
    medias.sort()
    return [round(medias[int(0.025 * REMUESTREOS)], 4), round(medias[int(0.975 * REMUESTREOS) - 1], 4)]


def kappa_binaria(pares: list[tuple[int, int]]) -> float | None:
    n = len(pares)
    if not n:
        return None
    po = sum(a == b for a, b in pares) / n
    pa, pb = sum(a for a, _ in pares) / n, sum(b for _, b in pares) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    return None if pe == 1 else round((po - pe) / (1 - pe), 4)


def ac1_binaria(pares: list[tuple[int, int]]) -> float | None:
    """AC1 de Gwet (2008), dos categorias. Informativo: la metrica registrada es la kappa ponderada."""
    n = len(pares)
    if not n:
        return None
    po = sum(a == b for a, b in pares) / n
    pi = (sum(a for a, _ in pares) + sum(b for _, b in pares)) / (2 * n)
    pe = 2 * pi * (1 - pi)
    return None if pe == 1 else round((po - pe) / (1 - pe), 4)


# --------------------------------------------------------------------------
# 1 y 2. Exactitud al primer intento, pruebas y Pareto
# --------------------------------------------------------------------------


def correcto_al_primer_intento(clave: tuple, ensayos: dict, aceptacion: dict, anclas: dict) -> int:
    e = ensayos[clave]
    if e["estado"] != "valido" or e["intentos"] != 1:
        return 0
    if clave[0] == "CODE":
        valor = aceptacion.get(clave)
        return int(valor is not None and valor >= anclas[clave[2]] - 1e-9)
    return 1


def exactitud(ensayos: dict, aceptacion: dict, anclas: dict, informe: dict) -> dict:
    rng = random.Random(SEMILLA)
    salida: dict = {}
    for agente in AGENTES:
        filas: dict = {}
        exito: dict[str, dict[tuple, int]] = {}
        for modelo in MODELOS:
            claves = [(agente, modelo, c, r) for c in CASOS for r in REPETICIONES]
            faltan = [k for k in claves if k not in ensayos]
            if faltan:
                raise SystemExit(f"Faltan ensayos en los logs: {faltan[:3]}")
            exito[modelo] = {k: correcto_al_primer_intento(k, ensayos, aceptacion, anclas) for k in claves}
            por_caso = {c: [exito[modelo][(agente, modelo, c, r)] for r in REPETICIONES] for c in CASOS}
            k, n = sum(exito[modelo].values()), len(claves)
            costos = [ensayos[c]["costo_usd"] for c in claves if ensayos[c]["costo_usd"] is not None]
            celda = informe["celdas"][agente][modelo]
            fila = {
                "correctos": k, "ensayos": n, "accuracy_1": round(k / n, 4),
                "ic95_wilson": wilson(k, n), "ic95_bootstrap_casos": bootstrap_casos(por_caso, rng),
                "por_caso": {c: sum(v) for c, v in por_caso.items()},
                "validez_final": celda["exito_final"],
                "costo_medio_usd": round(statistics.fmean(costos), 6) if costos else None,
                "costo_total_usd": round(sum(costos), 6) if costos else None,
                "latencia_p50_s": celda["latencia_p50_s"], "latencia_p95_s": celda["latencia_p95_s"],
            }
            if agente in CONSISTENCIA:
                metrica = CONSISTENCIA[agente]
                umbral = informe["umbrales"]["agentes"][agente]["metricas"][metrica]["umbral"]
                valor = celda["metricas_v2"][metrica]
                fila["consistencia"] = {"metrica": metrica, "valor": valor, "umbral": umbral,
                                        "cumple": valor is not None and valor >= umbral}
            if agente == "CODE":
                fila["criterio"] = "valido en el intento 1 y aceptacion >= ancla del caso"
            else:
                fila["criterio"] = "valido en el intento 1 (Micro-QA)"
            filas[modelo] = fila

        pruebas, crudas = {}, {}
        for a, b in itertools.combinations(MODELOS, 2):
            ka = [exito[a][(agente, a, c, r)] for c in CASOS for r in REPETICIONES]
            kb = [exito[b][(agente, b, c, r)] for c in CASOS for r in REPETICIONES]
            gana_a = sum(x > y for x, y in zip(ka, kb))
            gana_b = sum(x < y for x, y in zip(ka, kb))
            caso_a = sum(filas[a]["por_caso"][c] > filas[b]["por_caso"][c] for c in CASOS)
            caso_b = sum(filas[a]["por_caso"][c] < filas[b]["por_caso"][c] for c in CASOS)
            clave = f"{a} vs {b}"
            crudas[clave] = binomial_bilateral(gana_a, gana_b)
            pruebas[clave] = {
                "discordantes": [gana_a, gana_b], "mcnemar_exacta_p": crudas[clave],
                "casos_a_favor": [caso_a, caso_b], "signo_por_caso_p": binomial_bilateral(caso_a, caso_b),
            }
        for clave, p in holm(crudas).items():
            pruebas[clave]["mcnemar_holm_p"] = p
        salida[agente] = {"modelos": filas, "pruebas": pruebas, "pareto": pareto(filas)}
    return salida


def pareto(filas: dict) -> list[str]:
    """Modelos no dominados en (accuracy_1 mayor, costo medio menor)."""
    frente = []
    for m, f in filas.items():
        dominado = any(
            g["accuracy_1"] >= f["accuracy_1"] and g["costo_medio_usd"] <= f["costo_medio_usd"]
            and (g["accuracy_1"] > f["accuracy_1"] or g["costo_medio_usd"] < f["costo_medio_usd"])
            for o, g in filas.items() if o != m)
        if not dominado:
            frente.append(m)
    return frente


def sensibilidad_presupuesto(exact: dict, exigir_consistencia: bool) -> list[dict]:
    """Cortes de presupuesto por ejecucion (CIM + PIM + CODE) donde cambia la mejor combinacion."""
    opciones = {}
    for agente in AGENTES:
        opciones[agente] = [
            m for m, f in exact[agente]["modelos"].items()
            if not exigir_consistencia or f.get("consistencia", {}).get("cumple", True)]
    combinaciones = []
    for combo in itertools.product(*(opciones[a] for a in AGENTES)):
        filas = [exact[a]["modelos"][m] for a, m in zip(AGENTES, combo)]
        combinaciones.append({
            "combinacion": dict(zip(AGENTES, combo)),
            "costo_usd": round(sum(f["costo_medio_usd"] for f in filas), 6),
            "accuracy_1": {a: f["accuracy_1"] for a, f in zip(AGENTES, filas)},
            "suma_accuracy_1": round(sum(f["accuracy_1"] for f in filas), 4),
            "latencia_p50_s": round(sum(f["latencia_p50_s"] for f in filas), 2),
        })
    cortes, mejor_actual = [], None
    for c in sorted(combinaciones, key=lambda x: x["costo_usd"]):
        candidatas = [x for x in combinaciones if x["costo_usd"] <= c["costo_usd"]]
        mejor = max(candidatas, key=lambda x: (x["suma_accuracy_1"], -x["costo_usd"], -x["latencia_p50_s"]))
        if mejor_actual is None or mejor["combinacion"] != mejor_actual["combinacion"]:
            cortes.append({"desde_presupuesto_usd": c["costo_usd"], **mejor})
            mejor_actual = mejor
    return cortes


# --------------------------------------------------------------------------
# 3 y 4. Juez: cobertura por tipo y anclas del PIM
# --------------------------------------------------------------------------

_VALOR_COB = {"cubierto": 1.0, "parcial": 0.5, "ausente": 0.0}


def _estado(v: dict) -> str:
    return str(v.get("estado", "")).split(".")[-1].lower()


def _f1(c: float | None, f: float | None) -> float | None:
    if c is None or f is None:
        return None
    return 0.0 if c + f == 0 else 2 * c * f / (c + f)


def _cobertura(veredictos: list[dict], prefijo: str) -> float | None:
    valores = [_VALOR_COB[_estado(v)] for v in veredictos
               if v.get("identificador", "").startswith(prefijo + "-") and _estado(v) in _VALOR_COB]
    return sum(valores) / len(valores) if valores else None


def juez_por_tipo(juicios: list[dict]) -> dict:
    conteo: dict = defaultdict(Counter)
    por_modelo: dict = defaultdict(lambda: defaultdict(list))
    acceso = Counter()
    for j in juicios:
        agente = j["agente"]
        if agente not in ("CIM", "PIM"):
            continue
        for v in j["juicio"].get("cobertura", []):
            tipo = v.get("identificador", "").split("-")[0]
            conteo[f"{agente}/{tipo}"][_estado(v)] += 1
            if agente == "PIM" and _estado(v) in ("ausente", "parcial"):
                texto = (v.get("justificacion") or "").lower()
                acceso["menciona_acceso" if any(p in texto for p in PALABRAS_ACCESO) else "otro"] += 1
        if agente == "CIM":
            fid = j["puntaje"]["fidelidad"]
            rf = _cobertura(j["juicio"]["cobertura"], "RF")
            rnf = _cobertura(j["juicio"]["cobertura"], "RNF")
            fila = por_modelo[j["modelo"]]
            fila["f1_oficial"].append(j["puntaje"]["f1"])
            fila["f1_solo_rf"].append(_f1(rf, fid))
            fila["cobertura_rf"].append(rf)
            if rnf is not None:
                fila["cobertura_rnf"].append(rnf)
    media = lambda xs: round(statistics.fmean([x for x in xs if x is not None]), 4) if xs else None  # noqa: E731
    return {
        "veredictos_de_cobertura": {k: dict(v) for k, v in sorted(conteo.items())},
        "cim_f1_por_modelo": {m: {k: media(v) for k, v in f.items()} | {"artefactos": len(f["f1_oficial"])}
                              for m, f in sorted(por_modelo.items())},
        "pim_no_cubiertos_y_acceso": {
            **dict(acceso),
            "nota": "Heuristica por palabras en la justificacion; senala candidatos a falso negativo por "
                    "falta de acceso.permisos en la tarea del juez, no los confirma."},
    }


def anclas_pim_sin_derivadas(juicios: list[dict]) -> dict:
    salida = {}
    for j in juicios:
        if j["agente"] != "PIM" or j["modelo"] != "ancla":
            continue
        pim = _leer(REFERENCIAS / j["caso"] / "v5" / "pim.json")
        derivadas = {o["identificador"] for o in pim.get("operaciones", [])
                     if DERIVADA in (o.get("descripcion") or "")}
        trazas = [_estado(v) for v in j["juicio"].get("fidelidad", [])
                  if v.get("identificador") not in derivadas and _estado(v) != "abstencion"]
        fid = 1 - sum(e in ("inventado", "contradice") for e in trazas) / len(trazas) if trazas else None
        cob = j["puntaje"]["cobertura"]
        salida[j["caso"]] = {
            "operaciones": len(pim.get("operaciones", [])), "derivadas": sorted(derivadas),
            "derivadas_marcadas_por_el_juez": sorted(set(j["puntaje"]["inventados"]) & derivadas),
            "f1_oficial": j["puntaje"]["f1"], "f1_sin_derivadas": None if fid is None else round(_f1(cob, fid), 4),
        }
    return dict(sorted(salida.items()))


# --------------------------------------------------------------------------
# 5. Acuerdo autor-juez desagregado
# --------------------------------------------------------------------------

DEFECTO = {"parcial", "ausente", "inventado", "contradice", "no_cumple"}
FAVORABLE = {"cubierto", "trazado", "cumple"}


def acuerdo_desagregado(juicios: list[dict]) -> dict:
    from benchmarks import juez

    muestra = _leer(JUICIOS / f"muestra-{EXPERIMENTO}.json")
    etiquetas = _leer(JUICIOS / f"etiquetas-{EXPERIMENTO}.json")["etiquetas"]
    secundarios = [r for r in _leer(JUICIOS / f"{EXPERIMENTO}--secundario.json") if r.get("pasada", 1) == 1]

    def indice(registros):
        return {(r["agente"], r["modelo"], r["caso"], r["repeticion"]): r for r in registros}

    principal, secundario = indice(juicios), indice(secundarios)
    filas = []
    for a in muestra["artefactos"]:
        clave = tuple(a["clave"])
        jp = principal[clave]["juicio"]
        js = secundario.get(clave, {}).get("juicio", {})
        veredicto = {v["identificador"]: (seccion, v) for seccion in ("cobertura", "fidelidad")
                     for v in jp.get(seccion, [])}
        segundo = {v["identificador"]: _estado(v) for seccion in ("cobertura", "fidelidad")
                   for v in js.get(seccion, [])}
        for elemento, autor in etiquetas[a["id"]].items():
            seccion, v = veredicto[elemento]
            filas.append({
                "artefacto": a["id"], "agente": clave[0], "modelo": clave[1], "caso": clave[2],
                "repeticion": clave[3], "elemento": elemento, "tipo": seccion, "autor": autor,
                "juez": _estado(v), "segundo_juez": segundo.get(elemento),
                "evidencia_juez": v.get("evidencia") or v.get("origen") or [],
                "justificacion_juez": v.get("justificacion", ""),
            })

    grupos = {"total": filas}
    for agente in ("CIM", "PIM"):
        for tipo in ("cobertura", "fidelidad"):
            grupos[f"{agente}/{tipo}"] = [f for f in filas if f["agente"] == agente and f["tipo"] == tipo]
    resumen = {}
    for nombre, grupo in grupos.items():
        pares = [(int(f["autor"] in DEFECTO), int(f["juez"] in DEFECTO)) for f in grupo
                 if f["autor"] in DEFECTO | FAVORABLE and f["juez"] in DEFECTO | FAVORABLE]
        vp = sum(a and b for a, b in pares)
        fp = sum((not a) and b for a, b in pares)
        fn = sum(a and (not b) for a, b in pares)
        vn = sum((not a) and (not b) for a, b in pares)
        precision = vp / (vp + fp) if vp + fp else None
        recall = vp / (vp + fn) if vp + fn else None
        resumen[nombre] = {
            "n": len(pares),
            "matriz_etiquetas": {f"{x}->{y}": c for (x, y), c in sorted(Counter((f["autor"], f["juez"]) for f in grupo).items())},
            "acuerdo_exacto_etiqueta": round(sum(f["autor"] == f["juez"] for f in grupo) / len(grupo), 4),
            "kappa_ponderada_registrada": juez.kappa_ponderada([(f["autor"], f["juez"]) for f in grupo]),
            "defecto": {"vp": vp, "fp": fp, "fn": fn, "vn": vn,
                        "precision": None if precision is None else round(precision, 4),
                        "recall": None if recall is None else round(recall, 4),
                        "f1": None if not precision or not recall else round(2 * precision * recall / (precision + recall), 4),
                        "acuerdo": round((vp + vn) / len(pares), 4) if pares else None,
                        "kappa_binaria": kappa_binaria(pares), "ac1_gwet_informativo": ac1_binaria(pares),
                        "prevalencia_autor": round(sum(a for a, _ in pares) / len(pares), 4) if pares else None},
        }
    return {
        "clase_positiva": "defecto: parcial, ausente, inventado o contradice",
        "referencia": "El autor se toma como referencia provisional, no como verdad: un solo evaluador, "
                      "sin justificacion escrita y con una hoja que no mostraba la rubrica del juez.",
        "resumen": resumen,
        "discrepancias": [f for f in filas if f["autor"] != f["juez"]],
    }


# --------------------------------------------------------------------------
# Informe
# --------------------------------------------------------------------------


def _pct(x, decimales: int = 3):
    return "–" if x is None else f"{x:.{decimales}f}".replace(".", ",")


def markdown(datos: dict) -> str:
    lineas = [
        "# OE3 (oe3-v3): reprocesamiento desde los registros",
        "",
        "Generado por `evaluacion/herramientas/oe3_reproceso.py`, sin llamadas a modelos. Analisis posterior a la "
        "corrida: no cambia la regla, los umbrales ni la seleccion oficial.",
        "",
        "## Exactitud al primer intento",
        "",
        "| Agente | Modelo | Correctos | Acc@1 | IC95 Wilson | IC95 casos | Validez final | USD/ensayo | p50 s | Consistencia |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for agente, bloque in datos["exactitud"].items():
        for modelo, f in bloque["modelos"].items():
            cons = f.get("consistencia")
            cons_txt = "–" if not cons else f"{_pct(cons['valor'])}{'' if cons['cumple'] else ' (bajo umbral)'}"
            lineas.append(
                f"| {agente} | {modelo} | {f['correctos']}/{f['ensayos']} | {_pct(f['accuracy_1'])} | "
                f"{_pct(f['ic95_wilson'][0])}–{_pct(f['ic95_wilson'][1])} | "
                f"{_pct(f['ic95_bootstrap_casos'][0])}–{_pct(f['ic95_bootstrap_casos'][1])} | "
                f"{_pct(f['validez_final'])} | {_pct(f['costo_medio_usd'], 4)} | {_pct(f['latencia_p50_s'], 1)} | {cons_txt} |")
    lineas += ["", "## Pruebas emparejadas", "",
               "| Agente | Comparacion | Discordantes | McNemar p | Holm p | Casos a favor | Signo por caso p |",
               "|---|---|---|---|---|---|---|"]
    for agente, bloque in datos["exactitud"].items():
        for clave, p in bloque["pruebas"].items():
            lineas.append(f"| {agente} | {clave} | {p['discordantes'][0]} a {p['discordantes'][1]} | "
                          f"{_pct(p['mcnemar_exacta_p'])} | {_pct(p['mcnemar_holm_p'])} | "
                          f"{p['casos_a_favor'][0]} a {p['casos_a_favor'][1]} | {_pct(p['signo_por_caso_p'])} |")
    lineas += ["", "Frente de Pareto (Acc@1 frente a costo): " + "; ".join(
        f"{a}: {', '.join(b['pareto'])}" for a, b in datos["exactitud"].items()), ""]
    for titulo, clave in (("con la consistencia del OE3 como restriccion", "con_consistencia"),
                          ("sin restriccion de consistencia", "sin_consistencia")):
        lineas += [f"## Sensibilidad al presupuesto por ejecucion, {titulo}", "",
                   "| Desde (USD por ejecucion) | CIM | PIM | CODE | Costo | Acc@1 CIM / PIM / CODE |",
                   "|---|---|---|---|---|---|"]
        for c in datos["sensibilidad_presupuesto"][clave]:
            acc = " / ".join(_pct(c["accuracy_1"][a]) for a in AGENTES)
            lineas.append(f"| {_pct(c['desde_presupuesto_usd'], 4)} | {c['combinacion']['CIM']} | {c['combinacion']['PIM']} | "
                          f"{c['combinacion']['CODE']} | {_pct(c['costo_usd'], 4)} | {acc} |")
        lineas.append("")
    lineas += ["## Juez: cobertura del CIM por tipo de requisito", "",
               "| Modelo | F1 oficial | F1 solo RF | Cobertura RF | Cobertura RNF |", "|---|---|---|---|---|"]
    for modelo, f in datos["juez"]["cim_f1_por_modelo"].items():
        lineas.append(f"| {modelo} | {_pct(f['f1_oficial'])} | {_pct(f['f1_solo_rf'])} | "
                      f"{_pct(f['cobertura_rf'])} | {_pct(f.get('cobertura_rnf'))} |")
    lineas += ["", "Veredictos de cobertura por tipo: " + "; ".join(
        f"{k} {v}" for k, v in datos["juez"]["veredictos_de_cobertura"].items()), "",
        "PIM, no cubiertos cuya justificacion menciona el acceso (heuristica): "
        f"{datos['juez']['pim_no_cubiertos_y_acceso'].get('menciona_acceso', 0)} de "
        f"{datos['juez']['pim_no_cubiertos_y_acceso'].get('menciona_acceso', 0) + datos['juez']['pim_no_cubiertos_y_acceso'].get('otro', 0)}.",
        "", "## Anclas del PIM sin operaciones derivadas", "",
        "| Caso | Derivadas | Marcadas por el juez | F1 oficial | F1 sin derivadas |", "|---|---|---|---|---|"]
    for caso, f in datos["anclas_pim"].items():
        lineas.append(f"| {caso} | {len(f['derivadas'])} | {', '.join(f['derivadas_marcadas_por_el_juez']) or '–'} | "
                      f"{_pct(f['f1_oficial'])} | {_pct(f['f1_sin_derivadas'])} |")
    lineas += ["", "## Acuerdo autor-juez desagregado (muestra oe3-v3)", "",
               f"Clase positiva: {datos['acuerdo']['clase_positiva']}. {datos['acuerdo']['referencia']}", "",
               "| Conjunto | n | Kappa ponderada | VP | FP | FN | VN | Precision | Recall | F1 | Kappa binaria | AC1 |",
               "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for nombre, r in datos["acuerdo"]["resumen"].items():
        d = r["defecto"]
        lineas.append(f"| {nombre} | {r['n']} | {_pct(r['kappa_ponderada_registrada'])} | {d['vp']} | {d['fp']} | "
                      f"{d['fn']} | {d['vn']} | {_pct(d['precision'])} | {_pct(d['recall'])} | {_pct(d['f1'])} | "
                      f"{_pct(d['kappa_binaria'])} | {_pct(d['ac1_gwet_informativo'])} |")
    lineas += ["", "### Discrepancias", "", "| Artefacto | Agente | Modelo | Elemento | Autor | Juez | Segundo juez | Justificacion del juez |",
               "|---|---|---|---|---|---|---|---|"]
    for f in datos["acuerdo"]["discrepancias"]:
        texto = f["justificacion_juez"].replace("|", "/").replace("\n", " ")
        lineas.append(f"| {f['artefacto']} | {f['agente']} | {f['modelo']} | {f['elemento']} | {f['autor']} | "
                      f"{f['juez']} | {f['segundo_juez'] or '–'} | {texto} |")
    lineas += ["", "## Fuentes", ""] + [f"- `{k}` {v}" for k, v in datos["fuentes"].items()]
    return "\n".join(lineas) + "\n"


def main() -> int:
    informe = _leer(RESULTADOS / f"{EXPERIMENTO}.json")
    ensayos = ensayos_de_los_logs()
    diferencias = comprobar_contra_el_informe(ensayos, informe)
    if diferencias:
        print("Los logs no coinciden con el informe oficial:\n  " + "\n  ".join(diferencias))
        return 1
    aceptacion, anclas = aceptacion_de_los_logs()
    faltan = [k for k in ensayos if k[0] == "CODE" and k not in aceptacion]
    if faltan:
        print(f"Faltan aceptaciones de CODE en {LOG_MEDICION}: {faltan[:3]}")
        return 1
    juicios = [r for r in _leer(JUICIOS / f"{EXPERIMENTO}--principal.json") if r.get("pasada", 1) == 1]

    exact = exactitud(ensayos, aceptacion, anclas, informe)
    fuentes = [RESULTADOS / n for n in (*LOGS_GENERACION, LOG_MEDICION, f"{EXPERIMENTO}.json")] + [
        JUICIOS / f"{EXPERIMENTO}--principal.json", JUICIOS / f"{EXPERIMENTO}--secundario.json",
        JUICIOS / f"muestra-{EXPERIMENTO}.json", JUICIOS / f"etiquetas-{EXPERIMENTO}.json"]
    datos = {
        "experimento": EXPERIMENTO,
        "naturaleza": "analisis posterior, informativo; no cambia la regla registrada ni la seleccion",
        "comprobacion": "intentos y validos de los logs coinciden con oe3-v3.json en las 12 celdas",
        "anclas_aceptacion": anclas,
        "exactitud": exact,
        "sensibilidad_presupuesto": {
            "con_consistencia": sensibilidad_presupuesto(exact, exigir_consistencia=True),
            "sin_consistencia": sensibilidad_presupuesto(exact, exigir_consistencia=False),
        },
        "juez": juez_por_tipo(juicios),
        "anclas_pim": anclas_pim_sin_derivadas(juicios),
        "acuerdo": acuerdo_desagregado(juicios),
        "fuentes": {str(p.relative_to(RAIZ)).replace("\\", "/"): _huella(p) for p in fuentes},
    }
    DESTINO.mkdir(parents=True, exist_ok=True)
    (DESTINO / "reproceso.json").write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    (DESTINO / "reproceso.md").write_text(markdown(datos), encoding="utf-8")
    print(f"Escrito {DESTINO / 'reproceso.json'} y {DESTINO / 'reproceso.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
