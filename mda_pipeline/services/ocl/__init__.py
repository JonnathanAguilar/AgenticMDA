"""Subconjunto de OCL para las restricciones del PIM (ADR-022).

`analizar` convierte una expresion en un arbol; `comprobar` verifica contra el PIM que
cada entidad, atributo, rol y variable que la expresion nombra existe. Los errores se
redactan como retroalimentacion de reparacion: dicen que falta y que hay disponible.
"""

from services.ocl.comprobador import (
    Contexto,
    contexto_de_invariante,
    contexto_de_operacion,
    comprobar,
    errores_de,
)
from services.ocl.sintaxis import ErrorOCL, analizar

__all__ = [
    "Contexto",
    "ErrorOCL",
    "analizar",
    "comprobar",
    "contexto_de_invariante",
    "contexto_de_operacion",
    "errores_de",
]
