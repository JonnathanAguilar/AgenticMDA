"""Errores de reglas de negocio."""

from __future__ import annotations

from fastapi import HTTPException


class ErrorNegocio(HTTPException):
    """Error controlado de una regla del negocio.

    Siempre se responde con un código 4xx y un mensaje claro en español,
    nunca con un error 500.
    """

    def __init__(self, mensaje: str, status_code: int = 409) -> None:
        super().__init__(status_code=status_code, detail=mensaje)
