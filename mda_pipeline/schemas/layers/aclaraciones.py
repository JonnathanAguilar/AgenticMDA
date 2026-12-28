"""Dudas sobre el texto del negocio y las respuestas del usuario (ADR-025, ADR-027).

El agente de requisitos propone las preguntas; las respuestas se agregan al texto que lee el agente
CIM.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

PATRON_PREGUNTA = r"^PA-\d{2}$"


class TemaPregunta(str, Enum):
    """Que parte del CIM aclara la pregunta. Orienta al revisor y a los agentes."""

    ALCANCE = "alcance"
    ACTORES = "actores"
    REGLAS = "reglas"
    DATOS = "datos"
    CALIDAD = "calidad"


class PreguntaAclaratoria(BaseModel):
    """Una duda concreta sobre el negocio, con respuestas sugeridas."""

    identificador: str = Field(
        pattern=PATRON_PREGUNTA, description="Identificador secuencial con formato 'PA-01'."
    )
    tema: TemaPregunta = Field(
        description=(
            "Que aclara: alcance (que entra y que no), actores (quien usa el sistema y "
            "que puede hacer), reglas (politicas del negocio), datos (que se registra) "
            "o calidad (cuantos usuarios, tiempos, seguridad, disponibilidad)."
        )
    )
    pregunta: str = Field(
        min_length=15,
        description="La pregunta, en espanol sencillo y dirigida al dueno del negocio.",
    )
    motivo: str = Field(
        min_length=15,
        description="Que ambiguedad del texto resuelve y por que importa para el sistema.",
    )
    opciones_sugeridas: list[str] = Field(
        default_factory=list,
        max_length=5,
        description="Respuestas probables para elegir con un clic. Puede quedar vacia.",
    )
    afecta: list[str] = Field(
        default_factory=list,
        description=(
            "Los requisitos de la lista que cambiarian segun la respuesta: funcionales (RF-01...), "
            "en su enunciado o sus criterios, o no funcionales (RNF-01...), en su enunciado o su "
            "criterio medible. Una duda que no cambia ningun requisito no se pregunta."
        ),
    )
    respuesta: str | None = Field(
        default=None,
        description=(
            "Respuesta del usuario. El agente la deja vacia (null): la completa el "
            "humano, o queda vacia si decide omitir la pregunta."
        ),
    )


def respondidas(aclaraciones: dict | None) -> list[dict]:
    """Preguntas respondidas de un artefacto con `preguntas`; las omitidas no llegan al CIM."""
    return [
        p
        for p in (aclaraciones or {}).get("preguntas", [])
        if str(p.get("respuesta") or "").strip()
    ]


def bloque_aclaraciones(aclaraciones: dict | None) -> str:
    """Las respuestas del usuario como un bloque de texto, para agregarlo al final del texto del negocio."""
    lineas = [
        f"- {p['pregunta'].strip()}\n  Respuesta: {str(p['respuesta']).strip()}"
        for p in respondidas(aclaraciones)
    ]
    if not lineas:
        return ""
    return (
        "Aclaraciones del usuario (respuestas a preguntas sobre el texto anterior; "
        "prevalecen sobre el si se contradicen):\n" + "\n".join(lineas)
    )


def texto_con_aclaraciones(texto: str, aclaraciones: dict | None) -> str:
    """El texto del negocio seguido del bloque de respuestas; sin respuestas, el texto."""
    texto = (texto or "").strip()
    bloque = bloque_aclaraciones(aclaraciones)
    return f"{texto}\n\n{bloque}" if bloque else texto
