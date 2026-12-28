"""Etiquetas en el idioma del negocio para la pantalla y los mensajes (F13 de la primera corrida del OE4).

La interfaz generada mostraba los identificadores del PIM («Sale number», «Unit cost», «Tax id») y
los errores de la base citaban la restriccion («ck_suppliers_name_longitud»). Las palabras del
negocio ya estan en los modelos: el termino del glosario del CIM nombra cada entidad y la
descripcion del PIM de cada atributo empieza por su nombre comun («Precio de venta del
producto»). Aqui se derivan, sin LLM.
"""

from __future__ import annotations

import re
from typing import Any

_CORTES = re.compile(
    r"\s+(del|de\s+la|de\s+las|de\s+los|de\s+cada|que|cuando|para|segun|según|en\s+el|en\s+la|en\s+que|al|si|con)\s+",
    re.IGNORECASE,
)
_FIN = re.compile(r"[.:;,(]")
LONGITUD_MAXIMA = 40


def desde_descripcion(descripcion: str | None) -> str | None:
    """«Precio de venta del producto.» -> «Precio de venta»; None si no sirve."""
    texto = (descripcion or "").strip()
    if not texto:
        return None
    texto = _FIN.split(texto, maxsplit=1)[0].strip()
    partes = _CORTES.split(texto, maxsplit=1)
    corto = partes[0].strip()
    if len(corto.split()) == 1 and len(partes) == 3 and partes[1].lower() in ("del", "de la", "de las", "de los"):
        # «Nombre» solo no dice de quien: «Nombre del cliente».
        siguiente = _CORTES.split(partes[2], maxsplit=1)[0].strip().split()
        if siguiente:
            corto = f"{corto} {partes[1].lower()} {siguiente[0]}"
    texto = corto
    if not texto or len(texto) > LONGITUD_MAXIMA or texto.lower().startswith(("identificador", "referencia")):
        return None
    return texto[:1].upper() + texto[1:]


def terminos_de(cim: dict[str, Any] | None, pim: dict[str, Any] | None = None) -> dict[str, str]:
    """entidad -> termino del glosario."""
    terminos = dict((pim or {}).get("terminos") or {})
    for termino in (cim or {}).get("glosario", []) or []:
        if termino.get("identificador") and termino.get("termino"):
            terminos.setdefault(termino["identificador"], termino["termino"])
    return terminos


def etiqueta_de_campo(
    nombre: str,
    descripcion: str | None,
    terminos: dict[str, str],
) -> str:
    """La etiqueta de un campo: el termino de la entidad que referencia, o el inicio de su descripcion."""
    if nombre == "id":
        return "Código"
    if nombre.endswith("_id") and nombre[:-3] in terminos:
        return _capital(terminos[nombre[:-3]])
    if nombre in terminos:
        return _capital(terminos[nombre])
    return desde_descripcion(descripcion) or _capital(nombre.replace("_", " "))


def etiquetas_de_entidad(entidad: dict[str, Any], terminos: dict[str, str]) -> dict[str, str]:
    """atributo -> etiqueta, de una entidad del PIM."""
    return {
        a["nombre"]: etiqueta_de_campo(a["nombre"], a.get("descripcion"), terminos)
        for a in entidad.get("atributos", []) or []
    }


def _capital(texto: str) -> str:
    texto = texto.strip()
    return texto[:1].upper() + texto[1:]
