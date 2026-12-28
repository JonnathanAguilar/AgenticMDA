"""Traza un rechazo de regla de negocio del sistema generado hasta la regla del PIM que lo causa (C1).

El servicio responde `422 regla_negocio` a cualquier `ValueError` y a toda restriccion violada de la
base; aqui se averigua cual regla o precondicion fue.
"""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any

# Similitud minima entre el mensaje y el texto del PIM: tolera puntuacion, tildes y
# un articulo de diferencia, no una parafrasis.
_SIMILITUD_MINIMA = 0.9
_REGLA = re.compile(r"\bRN-(\d+)\b", re.IGNORECASE)
_EXISTENCIA = re.compile(r"^No existe (\w+) con identificador\b")


def normalizar(texto: str) -> str:
    """Minusculas, sin tildes, sin puntuacion y con los espacios colapsados."""
    sin_tildes = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", sin_tildes.lower()).split())


def _coincide(mensaje: str, texto: str) -> bool:
    a, b = normalizar(mensaje), normalizar(texto)
    if not a or not b:
        return False
    # El mensaje puede anadir contexto al texto del PIM («...: quedan 3»).
    if b in a:
        return True
    return SequenceMatcher(None, a, b).ratio() >= _SIMILITUD_MINIMA


def _textos(condiciones: list[Any]) -> list[str]:
    return [c if isinstance(c, str) else (c or {}).get("texto", "") for c in condiciones or []]


def trazar_rechazo(
    contenido: Any,
    operacion: str,
    pim: dict[str, Any],
    psm: dict[str, Any] | None = None,
) -> str | None:
    """A que regla o precondicion del PIM corresponde un 422 de regla de negocio."""
    if not isinstance(contenido, dict):
        return None
    detalle = contenido.get("detail") if isinstance(contenido.get("detail"), str) else ""
    entidades = {e.get("identificador"): e for e in pim.get("entidades", [])}
    invariantes = [
        (entidad, i) for entidad, e in entidades.items() for i in e.get("invariantes", []) or []
    ]
    reglas = {i.get("origen_cim", "").upper(): entidad for entidad, i in invariantes if i.get("origen_cim")}

    # 1. La regla citada (por el CHECK o por el mensaje) es una invariante del PIM.
    citadas = [contenido.get("regla")] if isinstance(contenido.get("regla"), str) else []
    citadas += [f"RN-{n}" for n in _REGLA.findall(detalle)]
    for regla in citadas:
        clave = regla.upper()
        # El CHECK numera sin ceros a la izquierda segun el nombre de la restriccion.
        candidatas = {clave, re.sub(r"RN-0*(\d+)", lambda m: f"RN-{int(m.group(1)):02d}", clave)}
        for candidata in candidatas:
            if candidata in reglas:
                return f"{candidata}, invariante de {reglas[candidata]}"

    op = next((o for o in pim.get("operaciones", []) if o.get("identificador") == operacion), {})
    if detalle:
        # 2. El texto de una precondicion de la operacion sondeada.
        for indice, texto in enumerate(_textos(op.get("precondiciones", [])), start=1):
            if _coincide(detalle, texto):
                return f"{operacion}, precondicion {indice}"
        # 1b. El texto de una invariante de cualquier entidad.
        for entidad, invariante in invariantes:
            if _coincide(detalle, invariante.get("texto", "")):
                return f"{invariante.get('origen_cim') or 'invariante'}, invariante de {entidad}"
        # 4. La fila sobre la que opera no existe (mensaje del cuerpo derivado).
        existencia = _EXISTENCIA.match(detalle)
        if existencia and existencia.group(1) in entidades:
            return f"{operacion}, existencia de {existencia.group(1)}"

    # 3. Duplicado del identificador natural (UNIQUE derivado del PIM).
    restriccion = contenido.get("restriccion")
    if isinstance(restriccion, str) and psm:
        for tabla in psm.get("tablas", []):
            for r in tabla.get("restricciones", []) or []:
                if r.get("nombre") == restriccion and r.get("tipo") == "unica":
                    entidad = tabla.get("origen_pim")
                    natural = set((entidades.get(entidad) or {}).get("identificador_natural") or []) - {"id"}
                    columnas = {c.strip() for c in str(r.get("expresion", "")).split(",")}
                    # Un UNIQUE de una clave 1:1 no es el identificador natural.
                    if natural and columnas == natural:
                        return f"identificador natural de {entidad}"
    return None
