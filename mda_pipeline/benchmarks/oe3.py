"""Metricas y regla de seleccion del OE3, version 2 (M6c, umbrales_v2.json).

Sin referencias manuales (descartadas el 16-oct): cada metrica se calcula sin juicio humano.

Por ensayo (`metricas_del_ensayo`):
    CIM   identificadores del glosario
    PIM   identificadores de las entidades, si la transformacion PIM -> PSM lo acepta y que
          fraccion de sus operaciones se deriva sin LLM
    CODE  aceptacion (criterios congelados del dueno cumplidos, con el agente de aceptacion
          fijo) y tasa semantica de las rutas cuyo cuerpo escribio el LLM

Por celda (agente, modelo), `resumir_celda_v2`: lo de `finops.resumir_celda` mas la media
de cada metrica sobre los ensayos validos y la consistencia entre repeticiones de un caso
(Jaccard medio entre pares, promediado sobre los casos).

`ReglaV2` aplica los umbrales preregistrados: validez y TODAS las metricas del agente. Una
metrica que no aplica a la celda (ninguna ruta con cuerpo del LLM: el motor derivo todo) no
la hace fallar; el informe lo dice.
"""

from __future__ import annotations

import itertools
import json
import statistics
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from benchmarks import finops

UMBRALES_V2 = Path(__file__).resolve().parent / "umbrales_v2.json"
# v3 (ADR-056): las mismas metricas mas el juez LLM; misma regla (ReglaV2) con otro documento.
UMBRALES_V3 = Path(__file__).resolve().parent / "umbrales_v3.json"
# Metricas que pueden no aplicar a una celda sin hacerla fallar: si el motor derivo todos
# los cuerpos, no hay rutas del LLM que medir.
PUEDEN_NO_APLICAR = {"tasa_semantica_llm"}


# --------------------------------------------------------------------------
# Por ensayo
# --------------------------------------------------------------------------


def _pim_completo(pim: dict[str, Any], cim: dict[str, Any]) -> dict[str, Any]:
    from services.transformaciones.cim_a_pim import ensamblar_pim

    return pim if pim.get("acceso") else ensamblar_pim(pim, cim)


def metricas_pim(pim: dict[str, Any], cim: dict[str, Any]) -> dict[str, Any]:
    from services.transformaciones.cuerpos import derivar_cuerpos
    from services.transformaciones.pim_a_psm import pim_a_psm

    datos: dict[str, Any] = {"entidades": sorted(e["identificador"] for e in pim.get("entidades", []))}
    try:
        completo = _pim_completo(pim, cim)
        psm, _ = pim_a_psm(completo)
    except Exception as exc:  # noqa: BLE001 - es justo lo que se mide
        return {**datos, "transformable": False, "derivacion_sin_llm": None, "error_psm": str(exc)[:300]}
    resumen = derivar_cuerpos(psm, completo).resumen()
    total = sum(resumen.values())
    sin_llm = (resumen.get("plantilla", 0) + resumen.get("ocl", 0)) / total if total else None
    return {**datos, "transformable": True, "derivacion_sin_llm": None if sin_llm is None else round(sin_llm, 4)}


def metricas_code(code: dict[str, Any], macro_qa: dict[str, Any] | None) -> dict[str, Any]:
    from schemas.layers.docker import ResultadoSonda, metricas_de

    con_llm = {c["operacion"] for c in code.get("cuerpos", []) if str(c.get("origen")) in ("llm", "OrigenCuerpo.LLM")}
    datos: dict[str, Any] = {
        "operaciones_llm": sorted(con_llm), "aceptacion": None, "aceptacion_llm": None, "tasa_semantica_llm": None,
    }
    if not macro_qa:
        return datos
    aceptacion = macro_qa.get("aceptacion") or {}
    if aceptacion.get("criterios"):
        criterios = aceptacion["criterios"]
        cumplidos = sum(1 for c in criterios if c.get("estado") == "cumple")
        datos["aceptacion"] = round(cumplidos / len(criterios), 4)
        # Atribuible al modelo: solo los criterios cuyo escenario pasa por un cuerpo que
        # escribio el LLM. Lo demas lo deciden el PIM congelado y el motor, no el modelo
        # (farmacia: el PIM hace imposible la compra, sea cual sea el modelo de codigo).
        propios = [c for c in criterios if {p.get("operacion") for p in c.get("pasos") or []} & con_llm]
        if propios:
            datos["aceptacion_llm"] = round(sum(1 for c in propios if c.get("estado") == "cumple") / len(propios), 4)
            datos["criterios_llm"] = len(propios)
    sondas = [ResultadoSonda.model_validate(s) for s in macro_qa.get("sondas", []) if s.get("origen_pim") in con_llm]
    if sondas:
        datos["tasa_semantica_llm"] = metricas_de(sondas).tasa_semantica
        datos["rutas_llm"] = len(sondas)
    datos["tasa_semantica"] = (macro_qa.get("metricas") or {}).get("tasa_semantica")
    return datos


def metricas_del_ensayo(ensayo: dict[str, Any], entradas: Any) -> dict[str, Any] | None:
    """Las metricas v2 de un ensayo valido, o None si no aplica."""
    artefacto = ensayo.get("artefacto")
    if ensayo.get("estado") != "valido" or not artefacto:
        return None
    agente = ensayo["agente"]
    if agente == "CIM":
        return {"glosario": sorted(t["identificador"] for t in artefacto.get("glosario", []))}
    if agente == "PIM":
        return metricas_pim(artefacto, entradas.cim)
    if agente == "CODE":
        return metricas_code(artefacto, ensayo.get("macro_qa"))
    return None


# --------------------------------------------------------------------------
# Por celda
# --------------------------------------------------------------------------


def jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a | b else 1.0


def consistencia(ensayos: list[dict[str, Any]], clave: str) -> float | None:
    """Jaccard medio entre pares de repeticiones de un caso, promediado sobre los casos."""
    por_caso: dict[str, list[set[str]]] = defaultdict(list)
    for e in ensayos:
        valores = (e.get("metricas_v2") or {}).get(clave)
        if valores is not None:
            por_caso[e["caso"]].append(set(valores))
    medias = []
    for conjuntos in por_caso.values():
        pares = [jaccard(a, b) for a, b in itertools.combinations(conjuntos, 2)]
        if pares:
            medias.append(statistics.fmean(pares))
    return round(statistics.fmean(medias), 4) if medias else None


def _media(ensayos: list[dict[str, Any]], clave: str, como: Any = float) -> float | None:
    valores = [como((e.get("metricas_v2") or {}).get(clave)) for e in ensayos
               if (e.get("metricas_v2") or {}).get(clave) is not None]
    return round(statistics.fmean(valores), 4) if valores else None


def dispersion(por_caso: dict[str, list[float]], umbral: float | None = None) -> dict[str, Any] | None:
    """Como se reparte una metrica entre los casos (R3-F3): la media sola esconde un caso malo.

    El intervalo es bootstrap sobre las medias por caso, no sobre los ensayos: los ensayos de
    un mismo caso no son independientes y daria un intervalo falsamente estrecho. Con
    `umbral`, cuenta ademas los ensayos que lo alcanzan uno por uno.
    """
    medias = {caso: statistics.fmean(v) for caso, v in sorted(por_caso.items()) if v}
    if not medias:
        return None
    valores = list(medias.values())
    _, inferior, superior = finops.bootstrap_media(valores)
    salida: dict[str, Any] = {
        "por_caso": {caso: round(m, 4) for caso, m in medias.items()},
        "minimo": round(min(valores), 4),
        "maximo": round(max(valores), 4),
        "mediana": round(statistics.median(valores), 4),
        "ic95_casos": [round(inferior, 4), round(superior, 4)],
        "peor_caso": min(medias, key=medias.__getitem__),
    }
    if umbral is not None:
        todos = [x for v in por_caso.values() for x in v]
        salida["ensayos_que_cumplen"] = [sum(1 for x in todos if x >= umbral), len(todos)]
    return salida


def _por_caso(ensayos: list[dict[str, Any]], valor: Any) -> dict[str, list[float]]:
    grupos: dict[str, list[float]] = defaultdict(list)
    for e in ensayos:
        v = valor(e)
        if v is not None:
            grupos[e["caso"]].append(float(v))
    return grupos


def aceptacion_relativa(aceptacion: float | None, ancla: float | None) -> float | None:
    """Aceptacion del ensayo frente al techo de su entrada (umbrales_v3, enmienda 2 del 3-nov-2026).

    El techo es la aceptacion del codigo de la ejecucion v5 aprobada en el mismo caso. El tope
    de 1,0 impide que un caso por encima de la ancla compense otro por debajo.
    """
    if aceptacion is None or not ancla:
        return None
    return round(min(1.0, aceptacion / ancla), 4)


def anclas_de_aceptacion(documento: dict[str, Any]) -> dict[str, float]:
    """{caso: aceptacion de la ejecucion v5 aprobada}, registrada en umbrales_v3 (CODE)."""
    anclas = ((documento.get("agentes") or {}).get("CODE") or {}).get("anclas_aceptacion") or {}
    return {caso: float(a["valor"]) for caso, a in anclas.items() if not caso.startswith("_")}


def resumir_celda_v2(
    ensayos: list[dict[str, Any]], umbrales: dict[str, float] | None = None,
    anclas_aceptacion: dict[str, float] | None = None,
) -> dict[str, Any]:
    fila = finops.resumir_celda(ensayos)
    validos = [e for e in ensayos if e.get("estado") == "valido"]
    if anclas_aceptacion:
        for e in validos:
            metricas = e.get("metricas_v2")
            if metricas is not None:
                metricas["aceptacion_relativa"] = aceptacion_relativa(
                    metricas.get("aceptacion"), anclas_aceptacion.get(e["caso"]))
    fila["metricas_v2"] = {
        "aceptacion_relativa": _media(validos, "aceptacion_relativa"),
        "consistencia_glosario": consistencia(validos, "glosario"),
        "consistencia_entidades": consistencia(validos, "entidades"),
        "transformable_a_psm": _media(validos, "transformable", lambda v: 1.0 if v else 0.0),
        "derivacion_sin_llm": _media(validos, "derivacion_sin_llm"),
        "aceptacion": _media(validos, "aceptacion"),
        "aceptacion_llm": _media(validos, "aceptacion_llm"),
        "tasa_semantica_llm": _media(validos, "tasa_semantica_llm"),
        "tasa_semantica": _media(validos, "tasa_semantica"),
    }
    # Solo se informa: la regla registrada sigue decidiendo con las medias.
    umbrales = umbrales or {}
    fila["dispersion"] = {
        "validez": dispersion(_por_caso(ensayos, lambda e: 1.0 if e.get("estado") == "valido" else 0.0)),
        **{
            clave: dispersion(_por_caso(validos, lambda e, c=clave: (e.get("metricas_v2") or {}).get(c)),
                              umbrales.get(clave))
            for clave in ("aceptacion", "aceptacion_relativa", "tasa_semantica_llm", "derivacion_sin_llm")
        },
        "transformable_a_psm": dispersion(_por_caso(
            validos, lambda e: None if (e.get("metricas_v2") or {}).get("transformable") is None
            else 1.0 if e["metricas_v2"]["transformable"] else 0.0)),
    }
    # Costo por ensayo, el que ordena la escalera (piloto) y el que estima el presupuesto.
    costos = [e.get("costo_usd") for e in ensayos if e.get("costo_usd") is not None]
    fila["costo_medio_ensayo_usd"] = round(statistics.fmean(costos), 6) if costos else None
    return fila


def agregar_juez(
    fila: dict[str, Any], juicios: list[dict[str, Any]], anclas: dict[str, float],
    umbrales: dict[str, float] | None = None,
) -> None:
    """Suma a la celda las metricas del juez (ADR-056): medias sobre los ensayos juzgados.

    `anclas` es la F1 que el juez dio, por caso, al artefacto aprobado por una persona;
    la relativa compara la F1 media del modelo con la media de las anclas de sus casos.
    """
    metricas = fila.setdefault("metricas_v2", {})

    def media(clave: str) -> float | None:
        valores = [j["puntaje"][clave] for j in juicios if (j.get("puntaje") or {}).get(clave) is not None]
        return round(statistics.fmean(valores), 4) if valores else None

    metricas["f1_juez"] = media("f1")
    metricas["cobertura_juez"] = media("cobertura")
    metricas["fidelidad_juez"] = media("fidelidad")
    metricas["cumplimiento_cuerpos_juez"] = media("cumplimiento_cuerpos")
    casos = {j["caso"] for j in juicios if (j.get("puntaje") or {}).get("f1") is not None}
    referencia = [anclas[c] for c in casos if anclas.get(c)]
    metricas["f1_juez_relativa"] = (
        round(metricas["f1_juez"] / statistics.fmean(referencia), 4)
        if metricas["f1_juez"] is not None and referencia else None
    )
    fila["juicios"] = len(juicios)
    umbrales = umbrales or {}
    dispersiones = fila.setdefault("dispersion", {})
    for clave, puntaje in (("f1_juez", "f1"), ("cumplimiento_cuerpos_juez", "cumplimiento_cuerpos")):
        dispersiones[clave] = dispersion(
            _por_caso(juicios, lambda j, p=puntaje: (j.get("puntaje") or {}).get(p)), umbrales.get(clave))


# --------------------------------------------------------------------------
# Regla
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class ReglaV2:
    """Umbrales preregistrados por agente: validez y cada metrica (umbrales_v2.json)."""

    validez: dict[str, float]
    metricas: dict[str, dict[str, float]]
    principal: dict[str, str]

    def cumple(self, agente: str, fila: dict[str, Any]) -> tuple[bool, str, list[str]]:
        """(cumple, motivo, metricas que no aplicaron)."""
        if agente not in self.validez:
            return False, f"sin umbral registrado para {agente}", []
        exito = fila.get("exito_final")
        if exito is None or exito < self.validez[agente]:
            return False, f"validez {exito} < {self.validez[agente]}", []
        no_aplican = []
        for nombre, umbral in self.metricas.get(agente, {}).items():
            valor = (fila.get("metricas_v2") or {}).get(nombre)
            if valor is None:
                if nombre not in PUEDEN_NO_APLICAR:
                    # Sin medicion (p. ej. el plan de aceptacion fallo en todos los ensayos):
                    # un modelo no cumple por lo que no se midio.
                    return False, f"{nombre} sin medicion", no_aplican
                no_aplican.append(nombre)
                continue
            if valor < umbral:
                return False, f"{nombre} {valor} < {umbral}", no_aplican
        return True, "cumple los umbrales", no_aplican


class UmbralesNoRegistrados(RuntimeError):
    """Los umbrales v2 siguen en estado 'propuesto'."""


def cargar_regla_v2(ruta: Path = UMBRALES_V2, exigir_registrados: bool = True) -> tuple[ReglaV2, dict[str, Any]]:
    documento = json.loads(Path(ruta).read_text(encoding="utf-8"))
    if exigir_registrados and documento.get("estado") != "registrado":
        raise UmbralesNoRegistrados(
            f"Los umbrales de {ruta} estan en estado '{documento.get('estado')}': el OE3 corre solo con "
            "umbrales registrados (estado 'registrado' y fecha_registro), antes de ver resultados (ADR-023)."
        )
    agentes = documento["agentes"]
    return ReglaV2(
        validez={a: float(u["validez"]) for a, u in agentes.items()},
        metricas={a: {m: float(d["umbral"]) for m, d in u.get("metricas", {}).items()} for a, u in agentes.items()},
        principal={
            a: next((m for m, d in u.get("metricas", {}).items() if d.get("principal")), "")
            for a, u in agentes.items()
        },
    ), documento


METRICAS_DEL_JUEZ = ("f1_juez", "f1_juez_relativa")


def regla_segun_acuerdo(
    regla: ReglaV2, acuerdo: dict[str, Any] | None, contingencia: dict[str, Any]
) -> tuple[ReglaV2, dict[str, Any]]:
    """Contingencia preregistrada del acuerdo autor-juez (umbrales_v3, enmienda del 3-nov-2026).

    El juez entra en la regla solo si el acuerdo con el autor quedo medido sobre al menos
    ``minimo_elementos`` y su kappa ponderada alcanza ``kappa_minima``. Si no, las metricas
    del juez salen de la regla (se siguen informando) y decide lo determinista; la metrica
    principal pasa a ser la primera determinista que quede.
    """
    kappa_minima = float(contingencia["kappa_minima"])
    minimo = int(contingencia["minimo_elementos"])
    par = (acuerdo or {}).get("autor_vs_principal") or {}
    kappa, n = par.get("kappa_ponderada"), int(par.get("n") or 0)
    estado = {"kappa_autor_juez": kappa, "elementos": n, "kappa_minima": kappa_minima, "minimo_elementos": minimo}
    if acuerdo is None:
        motivo = "acuerdo autor-juez sin medir"
    elif kappa is None or n < minimo:
        motivo = f"acuerdo medido sobre {n} elementos (< {minimo})"
    elif kappa < kappa_minima:
        motivo = f"kappa {kappa} < {kappa_minima}"
    else:
        return regla, {**estado, "juez_en_la_regla": True, "motivo": f"kappa {kappa} >= {kappa_minima} con {n} elementos"}
    metricas = {
        agente: {m: u for m, u in umbrales.items() if m not in METRICAS_DEL_JUEZ}
        for agente, umbrales in regla.metricas.items()
    }
    principal = {
        agente: p if p not in METRICAS_DEL_JUEZ else next(iter(metricas.get(agente, {})), "")
        for agente, p in regla.principal.items()
    }
    return (
        ReglaV2(validez=dict(regla.validez), metricas=metricas, principal=principal),
        {**estado, "juez_en_la_regla": False, "motivo": f"{motivo}: el juez solo se informa"},
    )


def orden_de_la_escalera(
    agente: str, modelos: list[str], costos_piloto: dict[str, dict[str, float]] | None, precio_de: Any, mezcla: float
) -> list[str]:
    """Del mas barato al mas caro POR AGENTE: con el costo medido en el piloto si lo hay.

    Los modelos que razonan gastan tokens de salida invisibles: el precio de lista no
    basta para ordenarlos (Haiku con thinking puede costar mas por ensayo que v4-pro).
    """
    medidos = (costos_piloto or {}).get(agente) or {}

    def clave(nombre: str) -> tuple[int, float, str]:
        if nombre in medidos:
            return 0, medidos[nombre], nombre
        try:
            precio = precio_de(nombre)
            return 1, precio.entrada * mezcla + precio.salida * (1 - mezcla), nombre
        except LookupError:
            return 2, float("inf"), nombre

    return sorted(modelos, key=clave)


def escalar_v2(agente: str, orden: list[str], evaluar: Any, regla: ReglaV2) -> dict[str, Any]:
    """Prueba los modelos en orden y se queda con el primero que cumple; si ninguno, el mejor."""
    ruta: list[dict[str, Any]] = []
    for modelo in orden:
        fila = evaluar(modelo)
        cumple, motivo, no_aplican = regla.cumple(agente, fila)
        ruta.append({
            "modelo": modelo,
            "cumple": cumple,
            "motivo": motivo,
            "no_aplican": no_aplican,
            "exito_final": fila.get("exito_final"),
            "metricas_v2": fila.get("metricas_v2"),
            "costo_total_usd": fila.get("costo_total_usd"),
            "costo_medio_ensayo_usd": fila.get("costo_medio_ensayo_usd"),
        })
        if cumple:
            return {"elegido": modelo, "conforme": True, "ruta": ruta}
    # Ninguno cumple: el de mayor validez y, a igualdad, mayor metrica principal (no conforme).
    principal = regla.principal.get(agente, "")

    def merito(paso: dict[str, Any]) -> tuple[float, float]:
        return (paso["exito_final"] or 0.0, (paso["metricas_v2"] or {}).get(principal) or 0.0)

    mejor = max(ruta, key=merito) if ruta else None
    return {"elegido": mejor["modelo"] if mejor else None, "conforme": False, "ruta": ruta}
