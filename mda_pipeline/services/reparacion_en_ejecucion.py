"""Reparacion en ejecucion: de la Macro-QA al agente de codigo (M4, ADR-042).

Si una ruta falla y su cuerpo lo escribio el LLM, el defecto se puede reparar: se devuelve al CODE
con lo que se envio y lo que respondio el sistema.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

# Marca de la retroalimentacion que viene de la Macro-QA y no del Micro-QA del CODE.
MARCA_EJECUCION = "[MACRO_QA]"

_REPARABLES = {"error_5xx", "rechazo_no_trazable", "codigo_inesperado"}
_NO_DEL_MODELO = {"derivado", "plantilla"}


@dataclass
class FallaEnEjecucion:
    """Una ruta cuyo cuerpo del LLM fallo en ejecucion."""

    operacion: str
    nombre: str
    metodo: str
    ruta: str
    codigo_esperado: int
    codigo_obtenido: int | None
    clasificacion: str
    peticion: dict[str, Any] | None = None
    respuesta: str = ""
    excepcion: str | None = None
    traza: str | None = None
    postcondiciones_incumplidas: list[str] = field(default_factory=list)

    def como_dict(self) -> dict[str, Any]:
        return {
            "operacion": self.operacion,
            "nombre": self.nombre,
            "ruta": f"{self.metodo} {self.ruta}",
            "codigo_esperado": self.codigo_esperado,
            "codigo_obtenido": self.codigo_obtenido,
            "clasificacion": self.clasificacion,
        }


def fallas_reparables(informe: dict[str, Any] | None, code: dict[str, Any] | None) -> list[FallaEnEjecucion]:
    """Las sondas que fallaron en un cuerpo escrito por el LLM, una por operacion."""
    cuerpos = {
        c["operacion"]: (c.get("nombre") or c["operacion"], c.get("origen"))
        for c in (code or {}).get("cuerpos", []) or []
        if c.get("operacion")
    }
    fallas: dict[str, FallaEnEjecucion] = {}
    for sonda in (informe or {}).get("sondas", []) or []:
        operacion = sonda.get("origen_pim")
        nombre, origen = cuerpos.get(operacion, (operacion, None))
        if origen != "llm" or operacion in fallas:
            continue
        clasificacion = sonda.get("clasificacion")
        incumplidas = [
            p.get("ocl") or p.get("texto") or ""
            for p in sonda.get("postcondiciones") or []
            if p.get("cumple") is False
        ]
        reparable = clasificacion in _REPARABLES or (clasificacion == "conforme" and incumplidas)
        if not reparable or sonda.get("atribucion") in _NO_DEL_MODELO:
            continue
        fallas[operacion] = FallaEnEjecucion(
            operacion=operacion,
            nombre=nombre,
            metodo=str(sonda.get("metodo")),
            ruta=str(sonda.get("ruta_invocada") or sonda.get("ruta")),
            codigo_esperado=int(sonda.get("codigo_esperado") or 0),
            codigo_obtenido=sonda.get("codigo_obtenido"),
            clasificacion=str(clasificacion),
            peticion=sonda.get("peticion"),
            respuesta=str(sonda.get("extracto") or "")[:600],
            excepcion=sonda.get("excepcion"),
            traza=sonda.get("traza"),
            postcondiciones_incumplidas=incumplidas,
        )
    return list(fallas.values())


def retroalimentacion(fallas: list[FallaEnEjecucion], ronda: int) -> str:
    """El rechazo que recibe el CODE: que se envio, que respondio y por que fallo.

    Nombra cada operacion por su identificador (`OP-03`).
    """
    bloques = []
    for falla in fallas:
        lineas = [
            f"- {falla.operacion} ({falla.nombre}), {falla.metodo} {falla.ruta}: se esperaba "
            f"{falla.codigo_esperado} y respondio {falla.codigo_obtenido or 'sin respuesta'}."
        ]
        if falla.peticion:
            lineas.append(f"  Peticion: {json.dumps(falla.peticion, ensure_ascii=False, default=str)}")
        if falla.respuesta:
            lineas.append(f"  Respuesta: {falla.respuesta}")
        if falla.traza:
            lineas.append("  Traza del servicio:\n" + "\n".join(f"    {l}" for l in falla.traza.splitlines()))
        elif falla.excepcion:
            lineas.append(f"  Excepcion: {falla.excepcion}")
        if falla.clasificacion == "rechazo_no_trazable":
            lineas.append(
                "  El 422 no corresponde a ninguna precondicion ni invariante del contrato: el cuerpo "
                "rechaza una peticion valida (un ValueError que el contrato no pide)."
            )
        if falla.postcondiciones_incumplidas:
            lineas.append(
                "  Respondio con exito, pero la base no quedo como dice el contrato. Incumple: "
                + "; ".join(falla.postcondiciones_incumplidas)
            )
        bloques.append("\n".join(lineas))
    return (
        f"{MARCA_EJECUCION} Ronda {ronda} de reparacion en ejecucion. El sistema generado se "
        "construyo y se levanto con su base de datos, y estas operaciones fallaron al sondearlas. "
        "Corrige solo sus cuerpos para que cumplan su contrato con esas mismas peticiones; las "
        "demas operaciones funcionan y se conservan.\n\n" + "\n\n".join(bloques)
    )


def ronda_por_revisar(rondas: list[dict[str, Any]] | None) -> dict[str, Any] | None:
    """La ultima ronda de la Macro-QA, si devolvio cuerpos al CODE: lo que el revisor vuelve a ver."""
    if not rondas:
        return None
    ultima = rondas[-1]
    reparables = ultima.get("reparables") or []
    if not reparables:
        return None
    return {
        "ronda": ultima.get("ronda"),
        "rutas": ultima.get("rutas"),
        "conformes": ultima.get("conformes"),
        "operaciones": [f"{r.get('operacion')} {r.get('nombre')}".strip() for r in reparables],
    }


def resumen_de_ronda(informe: dict[str, Any] | None, fallas: list[FallaEnEjecucion], ronda: int) -> dict[str, Any]:
    """Lo que se guarda de cada ronda de la Macro-QA, para medir lo que aporta reparar."""
    sondas = (informe or {}).get("sondas", []) or []
    conformes = sum(1 for s in sondas if s.get("clasificacion") == "conforme")
    return {
        "ronda": ronda,
        "rutas": len(sondas),
        "conformes": conformes,
        "tasa_real": round(conformes / len(sondas), 4) if sondas else None,
        "reparables": [f.como_dict() for f in fallas],
    }
