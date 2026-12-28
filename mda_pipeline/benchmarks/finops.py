"""Agregacion de ensayos: fiabilidad, calidad, costo y seleccion por agente (OE2, OE3).

Entrada: los documentos de la coleccion `ensayos` (ver `benchmarks/arnes.py`), ya
enriquecidos con su calidad (`calidad.f1`). Salida: una fila por (agente, modelo)
con las metricas del catalogo del plan, y la decision de que modelo
asignar a cada agente.

Estadistica
-----------
Con pocas repeticiones por celda, una tasa puntual engana. Las tasas llevan su
intervalo de Wilson al 95 % —que se comporta bien cerca de 0 y de 1, donde el
intervalo normal falla— y las medias de costo y de F1 un intervalo *bootstrap*
percentil con semilla fija, para que el informe sea reproducible.

Costo por artefacto valido (CPAV)
---------------------------------
La metrica central de FinOps no es el costo por llamada sino el costo de obtener un
artefacto que el pipeline pueda usar: el costo de TODOS los ensayos de la celda
—incluidas las reparaciones y los que agotaron la cota— dividido por los
artefactos validos. Un modelo barato que falla mucho puede salir caro.
"""

from __future__ import annotations

import math
import random
import statistics
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

Z95 = 1.959963984540054


# --------------------------------------------------------------------------
# Estadistica
# --------------------------------------------------------------------------


def wilson(exitos: int, n: int, z: float = Z95) -> tuple[float, float]:
    """Intervalo de Wilson para una proporcion."""
    if n == 0:
        return (0.0, 1.0)
    p = exitos / n
    denominador = 1 + z * z / n
    centro = (p + z * z / (2 * n)) / denominador
    margen = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denominador
    return (max(0.0, centro - margen), min(1.0, centro + margen))


def bootstrap_media(
    valores: list[float], repeticiones: int = 2000, semilla: int = 20260922
) -> tuple[float, float, float] | None:
    """Media e intervalo bootstrap percentil al 95 %."""
    if not valores:
        return None
    if len(valores) == 1:
        return (valores[0], valores[0], valores[0])
    azar = random.Random(semilla)
    medias = sorted(
        statistics.fmean(azar.choices(valores, k=len(valores))) for _ in range(repeticiones)
    )
    return (
        statistics.fmean(valores),
        medias[int(0.025 * repeticiones)],
        medias[int(0.975 * repeticiones) - 1],
    )


def percentil(valores: list[float], q: float) -> float | None:
    """Percentil por interpolacion lineal (q en [0, 1])."""
    if not valores:
        return None
    ordenados = sorted(valores)
    posicion = (len(ordenados) - 1) * q
    bajo, alto = math.floor(posicion), math.ceil(posicion)
    return ordenados[bajo] + (ordenados[alto] - ordenados[bajo]) * (posicion - bajo)


# --------------------------------------------------------------------------
# Taxonomia de rechazos
# --------------------------------------------------------------------------


def clasificar_rechazo(retroalimentacion: str) -> str:
    """`forma` si solo viola el esquema (tipo, campo, patron); `regla` si dispara
    una regla de coherencia (un `model_validator`)."""
    return "regla" if "Value error" in retroalimentacion else "forma"


def taxonomia(ensayos: Iterable[dict[str, Any]]) -> dict[str, int]:
    """Cuenta de intentos fallidos por clase: forma, regla, sin_candidato, transporte."""
    cuenta: dict[str, int] = defaultdict(int)
    for ensayo in ensayos:
        for intento in ensayo.get("detalle_intentos", []):
            desenlace = intento["desenlace"]
            if desenlace == "valido":
                continue
            if desenlace == "rechazado":
                cuenta[clasificar_rechazo(intento.get("retroalimentacion", ""))] += 1
            else:
                cuenta[desenlace] += 1
    return dict(cuenta)


# --------------------------------------------------------------------------
# Resumen de una celda
# --------------------------------------------------------------------------


def _primer_intento_valido(ensayo: dict[str, Any]) -> bool:
    detalle = ensayo.get("detalle_intentos") or []
    return bool(detalle) and detalle[0]["desenlace"] == "valido"


def _costo_reparacion(ensayo: dict[str, Any]) -> float | None:
    costos = [i.get("costo_usd") for i in ensayo.get("detalle_intentos", [])[1:]]
    if any(c is None for c in costos):
        return None
    return sum(costos)


def _suma_o_nada(valores: list[float | None]) -> float | None:
    return None if any(v is None for v in valores) else sum(v for v in valores if v is not None)


def resumir_celda(ensayos: list[dict[str, Any]]) -> dict[str, Any]:
    """Todas las metricas de fiabilidad, calidad y costo de un grupo de ensayos."""
    n = len(ensayos)
    validos = [e for e in ensayos if e["estado"] == "valido"]
    primer = sum(_primer_intento_valido(e) for e in ensayos)
    fallaron_primero = n - primer
    reparados = sum(1 for e in validos if not _primer_intento_valido(e))
    agotados = sum(1 for e in ensayos if e["estado"] == "agotado")
    errores = sum(1 for e in ensayos if e["estado"] == "error")
    con_transporte = sum(
        1 for e in ensayos if any(i["desenlace"] == "transporte" for i in e.get("detalle_intentos", []))
    )

    costo_total = _suma_o_nada([e.get("costo_usd") for e in ensayos])
    costo_reparacion = _suma_o_nada([_costo_reparacion(e) for e in ensayos])
    costo_perdido = _suma_o_nada([e.get("costo_usd") for e in ensayos if e["estado"] != "valido"])
    f1 = [e["calidad"]["f1"] for e in validos if e.get("calidad", {}).get("f1") is not None]
    f1_ic = bootstrap_media(f1)
    cpav = costo_total / len(validos) if costo_total is not None and validos else None
    segundos_validos = [e["segundos"] for e in validos]

    return {
        "ensayos": n,
        "validos": len(validos),
        "exito_final": round(len(validos) / n, 4) if n else None,
        "exito_final_ic95": [round(x, 4) for x in wilson(len(validos), n)],
        "exito_primer_intento": round(primer / n, 4) if n else None,
        "exito_primer_intento_ic95": [round(x, 4) for x in wilson(primer, n)],
        # Contrafactual del OE2: lo que el bucle aporta sobre un unico intento.
        "ganancia_del_bucle": round((len(validos) - primer) / n, 4) if n else None,
        "tasa_reparacion": round(reparados / fallaron_primero, 4) if fallaron_primero else None,
        "agotamiento": round(agotados / n, 4) if n else None,
        "errores": errores,
        "ensayos_con_fallo_de_transporte": con_transporte,
        "intentos_media": round(statistics.fmean(e["intentos"] for e in ensayos), 3) if n else None,
        "intentos_distribucion": dict(sorted(_contar(e["intentos"] for e in ensayos).items())),
        "taxonomia_rechazos": taxonomia(ensayos),
        "tokens_totales": sum(int(e.get("tokens", {}).get("total", 0)) for e in ensayos),
        "tokens_reparacion": sum(
            int(i["tokens"].get("total", 0))
            for e in ensayos
            for i in e.get("detalle_intentos", [])[1:]
        ),
        "costo_total_usd": _redondear(costo_total),
        "cpav_usd": _redondear(cpav),
        "cpav_ajustado_calidad_usd": _redondear(cpav / f1_ic[0]) if cpav is not None and f1_ic and f1_ic[0] else None,
        "sobrecosto_reparacion": _proporcion(costo_reparacion, costo_total),
        "desperdicio": _proporcion(costo_perdido, costo_total),
        "latencia_p50_s": _redondear(percentil(segundos_validos, 0.5), 2),
        "latencia_p95_s": _redondear(percentil(segundos_validos, 0.95), 2),
        "f1_media": _redondear(f1_ic[0], 4) if f1_ic else None,
        "f1_ic95": [_redondear(f1_ic[1], 4), _redondear(f1_ic[2], 4)] if f1_ic else None,
        "estabilidad_f1_desviacion": _estabilidad(validos),
        "macro_qa": _macro_qa(validos),
    }


def _contar(valores: Iterable[int]) -> dict[int, int]:
    cuenta: dict[int, int] = defaultdict(int)
    for v in valores:
        cuenta[v] += 1
    return dict(cuenta)


def _redondear(valor: float | None, digitos: int = 6) -> float | None:
    return None if valor is None else round(valor, digitos)


def _proporcion(parte: float | None, total: float | None) -> float | None:
    if parte is None or not total:
        return None
    return round(parte / total, 4)


def _estabilidad(validos: list[dict[str, Any]]) -> float | None:
    """Desviacion tipica de la F1 entre repeticiones del mismo caso, promediada."""
    por_caso: dict[str, list[float]] = defaultdict(list)
    for e in validos:
        if e.get("calidad", {}).get("f1") is not None:
            por_caso[e["caso"]].append(e["calidad"]["f1"])
    desviaciones = [statistics.pstdev(v) for v in por_caso.values() if len(v) > 1]
    return round(statistics.fmean(desviaciones), 4) if desviaciones else None


def _macro_qa(validos: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Solo para el CODE: nivel, conformidad y 5xx atribuidos al modelo."""
    informes = [e["macro_qa"] for e in validos if e.get("macro_qa")]
    if not informes:
        return None
    evaluados = [i for i in informes if i.get("veredicto") == "evaluado" or i.get("nivel_alcanzado")]
    conformidad = [
        i["metricas"]["tasa_conformidad"] for i in evaluados if i.get("metricas", {}).get("tasa_conformidad") is not None
    ]
    return {
        "informes": len(informes),
        "nivel_medio": round(statistics.fmean(i.get("nivel_alcanzado", 0) for i in informes), 3),
        "nivel_4": sum(1 for i in informes if i.get("nivel_alcanzado") == 4),
        "conformidad_media": round(statistics.fmean(conformidad), 4) if conformidad else None,
        "errores_5xx_del_modelo": sum(i.get("metricas", {}).get("errores_5xx_del_modelo", 0) for i in informes),
    }


def resumir(ensayos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Una fila por (agente, modelo)."""
    grupos: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for e in ensayos:
        grupos[(e["agente"], e["modelo"])].append(e)
    return [
        {"agente": a, "modelo": m, **resumir_celda(grupo)}
        for (a, m), grupo in sorted(grupos.items())
    ]


# --------------------------------------------------------------------------
# Seleccion por agente (registrada antes de correr)
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class ReglaSeleccion:
    """Umbrales fijados por escrito ANTES del experimento (registro previo).

    El umbral se aplica a la **tasa observada** de exito final, y el intervalo de
    Wilson se reporta al lado sin filtrar. La version original de esta regla lo
    aplicaba al limite inferior del intervalo, y el piloto de la Fase 9a demostro
    que asi era inalcanzable: incluso con el 100 % de exito hacen falta 36 ensayos
    por celda para que ese limite llegue a 0,90, es decir, N = 12 y 864 ensayos.
    La enmienda esta fechada y razonada en `docs/fases/fase-09a-oe3-piloto.md`; se
    hizo con los datos del piloto a la vista y antes de la corrida definitiva, que
    es la que decide.
    """

    umbral_fiabilidad: float = 0.90  # tasa observada de exito final
    tolerancia_f1: float = 0.05  # distancia maxima a la mejor F1 del agente

    def a_dict(self) -> dict[str, float]:
        return {"umbral_fiabilidad": self.umbral_fiabilidad, "tolerancia_f1": self.tolerancia_f1}


def _calidad_de(fila: dict[str, Any]) -> float | None:
    """La F1 para CIM/PIM/PSM; la conformidad de la Macro-QA para el CODE."""
    if fila["agente"] == "CODE":
        return (fila.get("macro_qa") or {}).get("conformidad_media")
    return fila.get("f1_media")


def frontera_de_pareto(filas: list[dict[str, Any]]) -> list[str]:
    """Modelos no dominados en (calidad mayor, CPAV menor)."""
    puntos = [
        (f["modelo"], _calidad_de(f), f["cpav_usd"])
        for f in filas
        if _calidad_de(f) is not None and f["cpav_usd"] is not None
    ]
    return sorted(
        m for m, q, c in puntos
        if not any((q2 >= q and c2 <= c) and (q2 > q or c2 < c) for _, q2, c2 in puntos)
    )


def seleccionar(filas: list[dict[str, Any]], regla: ReglaSeleccion | None = None) -> dict[str, Any]:
    """Aplica la regla a cada agente.

    1. Fiabilidad: tasa observada de exito final >= umbral (el IC se informa).
    2. Calidad: calidad >= mejor calidad del agente - tolerancia.
    3. Menor CPAV; desempata la latencia p95.

    Devuelve, por agente, el ganador y el motivo de cada descarte, para que la
    decision se pueda auditar en el informe.
    """
    regla = regla or ReglaSeleccion()
    decision: dict[str, Any] = {"regla": regla.a_dict(), "agentes": {}}
    for agente in sorted({f["agente"] for f in filas}):
        candidatas = [f for f in filas if f["agente"] == agente]
        descartes: dict[str, str] = {}

        fiables = []
        for f in candidatas:
            exito = f["exito_final"]
            if exito is not None and exito >= regla.umbral_fiabilidad:
                fiables.append(f)
            else:
                ic = f["exito_final_ic95"]
                descartes[f["modelo"]] = (
                    f"fiabilidad: exito {exito if exito is None else round(exito, 2)} "
                    f"< {regla.umbral_fiabilidad:.2f} (IC95 [{ic[0]:.2f}, {ic[1]:.2f}])"
                )

        calidades = [q for q in (_calidad_de(f) for f in fiables) if q is not None]
        mejor = max(calidades) if calidades else None
        suficientes = []
        for f in fiables:
            q = _calidad_de(f)
            if mejor is None or (q is not None and q >= mejor - regla.tolerancia_f1):
                suficientes.append(f)
            else:
                descartes[f["modelo"]] = f"calidad: {q} < {mejor:.3f} - {regla.tolerancia_f1}"

        costeables = [f for f in suficientes if f["cpav_usd"] is not None]
        sin_precio = [f["modelo"] for f in suficientes if f["cpav_usd"] is None]
        for modelo in sin_precio:
            descartes[modelo] = "sin precio: no se puede costear"

        ganador = min(
            costeables,
            key=lambda f: (f["cpav_usd"], f["latencia_p95_s"] or math.inf),
            default=None,
        )
        decision["agentes"][agente] = {
            "ganador": ganador["modelo"] if ganador else None,
            "cpav_usd": ganador["cpav_usd"] if ganador else None,
            "calidad": _calidad_de(ganador) if ganador else None,
            # El intervalo del ganador viaja con la decision: el umbral mira la tasa
            # observada, y quien lea el informe debe ver con cuanta incertidumbre.
            "exito_final": ganador["exito_final"] if ganador else None,
            "exito_final_ic95": ganador["exito_final_ic95"] if ganador else None,
            "frontera_pareto": frontera_de_pareto(candidatas),
            "descartes": descartes,
        }
    return decision


def economia_unitaria(filas: list[dict[str, Any]], decision: dict[str, Any]) -> dict[str, Any]:
    """Costo esperado de un proyecto con la asignacion elegida, frente a usar un solo
    modelo en todos los agentes.

    El costo esperado de un agente es su CPAV: ya incluye reparaciones y fracasos.
    """
    por_celda = {(f["agente"], f["modelo"]): f for f in filas}
    agentes = sorted(decision["agentes"])
    ganadores = {a: decision["agentes"][a]["ganador"] for a in agentes}

    def costo(asignacion: dict[str, str | None]) -> float | None:
        valores = [por_celda.get((a, m), {}).get("cpav_usd") if m else None for a, m in asignacion.items()]
        return None if any(v is None for v in valores) else sum(valores)

    combinada = costo(ganadores)
    homogeneas = {
        m: costo({a: m for a in agentes})
        for m in sorted({m for (_, m) in por_celda})
    }
    costeables = {m: c for m, c in homogeneas.items() if c is not None}
    mas_barata = min(costeables, key=costeables.get) if costeables else None
    return {
        "asignacion": ganadores,
        "costo_por_proyecto_usd": _redondear(combinada),
        "costo_100_proyectos_usd": _redondear(combinada * 100) if combinada is not None else None,
        "costo_1000_proyectos_usd": _redondear(combinada * 1000) if combinada is not None else None,
        "homogeneas_por_proyecto_usd": {m: _redondear(c) for m, c in homogeneas.items()},
        "homogenea_mas_barata": mas_barata,
    }


# --------------------------------------------------------------------------
# Seleccion jerarquica: del modelo mas barato hacia arriba (ADR-023)
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Umbral:
    """Lo minimo que un agente necesita, en terminos absolutos y preregistrados.

    `calidad` es la F1 frente a la referencia (CIM, PIM, PSM) o la conformidad de
    rutas de la Macro-QA (CODE). `None` cuando el agente aun no tiene metrica de
    calidad: solo se exige la validez.
    """

    validez: float
    calidad: float | None = None


@dataclass(frozen=True)
class ReglaEscalado:
    """Umbrales absolutos por agente y mezcla de tokens para estimar el costo.

    A diferencia de `ReglaSeleccion`, no compara modelos entre si: un modelo basta o
    no basta por lo que el agente necesita, no por lo que hicieron los demas.
    """

    umbrales: dict[str, Umbral]
    mezcla_entrada: float = 0.8

    def cumple(self, fila: dict[str, Any]) -> tuple[bool, str]:
        """Si la celda (agente, modelo) alcanza los umbrales, y por que no si no."""
        umbral = self.umbrales.get(fila["agente"])
        if umbral is None:
            return False, f"sin umbral registrado para {fila['agente']}"
        exito = fila.get("exito_final")
        if exito is None or exito < umbral.validez:
            return False, f"validez {_redondear(exito, 3)} < {umbral.validez}"
        if umbral.calidad is not None:
            calidad = _calidad_de(fila)
            if calidad is None or calidad < umbral.calidad:
                return False, f"calidad {_redondear(calidad, 3)} < {umbral.calidad}"
        return True, "cumple los umbrales"

    def costo_estimado(self, precio: Any) -> float:
        """USD por millon de tokens con la mezcla entrada/salida registrada."""
        return precio.entrada * self.mezcla_entrada + precio.salida * (1 - self.mezcla_entrada)


def orden_por_costo(modelos: Iterable[str], precio_de: Any, regla: ReglaEscalado) -> list[str]:
    """Los modelos del mas barato al mas caro; los que no tienen precio, al final.

    `precio_de(nombre)` devuelve un `Precio` o lanza `PrecioNoDisponible`. A igual
    costo desempata el nombre, para que el orden sea reproducible.
    """
    def clave(nombre: str) -> tuple[float, str]:
        try:
            return regla.costo_estimado(precio_de(nombre)), nombre
        except LookupError:
            return math.inf, nombre

    return sorted(modelos, key=clave)


def escalar(
    agente: str,
    orden: list[str],
    evaluar: Any,
    regla: ReglaEscalado,
) -> dict[str, Any]:
    """Prueba los modelos en orden y se detiene en el primero que cumple.

    `evaluar(modelo)` ejecuta (o recupera) los ensayos de ese modelo para el agente y
    devuelve su fila de `resumir_celda`. Solo se evaluan los modelos necesarios: es
    lo que hace la seleccion barata.

    Returns:
        El modelo elegido (o None si ninguno cumple) y la ruta de escalado: que se
        probo, con que resultado y por que se paso al siguiente.
    """
    ruta: list[dict[str, Any]] = []
    for modelo in orden:
        fila = {"agente": agente, "modelo": modelo, **evaluar(modelo)}
        cumple, motivo = regla.cumple(fila)
        ruta.append(
            {
                "modelo": modelo,
                "cumple": cumple,
                "motivo": motivo,
                "exito_final": fila.get("exito_final"),
                "calidad": _calidad_de(fila),
                "cpav_usd": fila.get("cpav_usd"),
                "costo_total_usd": fila.get("costo_total_usd"),
            }
        )
        if cumple:
            return {"elegido": modelo, "ruta": ruta}
    return {"elegido": None, "ruta": ruta}


class UmbralesNoRegistrados(RuntimeError):
    """Los umbrales siguen en estado 'propuesto': no se puede escalar con ellos."""


def cargar_regla_escalado(ruta: Any, exigir_registrados: bool = True) -> tuple[ReglaEscalado, dict[str, Any]]:
    """La regla de `benchmarks/umbrales.json` y su documento, para el informe.

    Raises:
        UmbralesNoRegistrados: si se exige y el autor aun no los registro. Es el
            equivalente del borrador de prompts: un experimento no corre con umbrales
            que todavia pueden cambiar despues de ver los datos.
    """
    import json
    from pathlib import Path

    documento = json.loads(Path(ruta).read_text(encoding="utf-8"))
    if exigir_registrados and documento.get("estado") != "registrado":
        raise UmbralesNoRegistrados(
            f"Los umbrales de {ruta} estan en estado '{documento.get('estado')}'. Revisalos, "
            "cambia el estado a 'registrado' y fija 'fecha_registro' antes de la corrida: "
            "la seleccion jerarquica exige umbrales preregistrados (ADR-023)."
        )
    regla = ReglaEscalado(
        umbrales={
            agente: Umbral(validez=float(u["validez"]), calidad=u.get("calidad"))
            for agente, u in documento["agentes"].items()
        },
        mezcla_entrada=float(documento.get("mezcla_entrada", 0.8)),
    )
    return regla, documento
