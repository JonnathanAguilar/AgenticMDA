"""Criterios de aceptacion congelados por caso: el instrumento fijo de la medicion (M5).

Antes el plan se armaba con los criterios de las historias del CIM de cada corrida, que escribe el
LLM, y el total cambiaba. Ahora cada caso trae sus criterios fijos, atados por hash.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, model_validator

from schemas.layers.aclaraciones import PreguntaAclaratoria

RAIZ_REPO = Path(__file__).resolve().parents[2]
DIRECTORIO = Path(__file__).resolve().parent.parent / "corpus" / "casos"
PATRON_CRITERIO_CONGELADO = r"^CA-\d{2}$"


class EstadoCriterios(str, Enum):
    BORRADOR = "borrador"
    CONGELADO = "congelado"


class CriterioCongelado(BaseModel):
    """Un criterio verificable desde fuera del sistema: que se hace y que se observa."""

    identificador: str = Field(pattern=PATRON_CRITERIO_CONGELADO)
    funcionalidad: str = Field(min_length=3, description="ventas, inventario, compras, facturacion o reportes.")
    texto: str = Field(min_length=15)
    origen: str = Field(min_length=3, description="La frase del texto del caso que respalda el criterio.")


class CriteriosAceptacion(BaseModel):
    """Los criterios de un caso, con su estado y su huella."""

    caso: str = Field(min_length=3)
    version: int = Field(ge=1)
    estado: EstadoCriterios = EstadoCriterios.BORRADOR
    texto: str = Field(min_length=3, description="Ruta de texto.md, relativa a la raiz del repo.")
    texto_sha256: str | None = None
    aclaraciones: str | None = Field(
        default=None, description="Ruta de aclaraciones.json, relativa a la raiz del repo, si el caso la tiene."
    )
    aclaraciones_sha256: str | None = None
    congelado_el: str | None = None
    sha256: str | None = None
    nota: str = ""
    criterios: list[CriterioCongelado] = Field(min_length=1)

    @model_validator(mode="after")
    def _coherentes(self) -> CriteriosAceptacion:
        identificadores = [c.identificador for c in self.criterios]
        repetidos = sorted({i for i in identificadores if identificadores.count(i) > 1})
        if repetidos:
            raise ValueError(f"Criterios con el identificador repetido: {repetidos}.")
        if self.estado is EstadoCriterios.CONGELADO:
            if not (self.texto_sha256 and self.congelado_el):
                raise ValueError(f"La hoja de '{self.caso}' dice congelado pero le falta texto_sha256 o congelado_el.")
            if self.aclaraciones and not self.aclaraciones_sha256:
                raise ValueError(f"La hoja de '{self.caso}' declara aclaraciones pero no su aclaraciones_sha256.")
            if self.sha256 != huella(self.criterios):
                raise ValueError(
                    f"Los criterios de '{self.caso}' cambiaron despues de congelarlos: su SHA-256 no "
                    f"coincide (esperado {self.sha256}, obtenido {huella(self.criterios)}). Vuelve a la "
                    "version congelada o congela una version nueva."
                )
        return self


class AclaracionesCongeladas(BaseModel):
    """Las preguntas del agente de requisitos sobre el texto de un caso y las respuestas de su autor.

    Cada pregunta es la misma metaclase que la del artefacto de REQUISITOS. Una
    respuesta `null` esta pendiente y no deja congelar; una vacia ("") es una pregunta
    que el autor omitio, como en la interfaz.
    """

    caso: str = Field(min_length=3)
    nota: str = ""
    preguntas: list[PreguntaAclaratoria] = Field(min_length=1)


def leer_aclaraciones(ruta: Path) -> AclaracionesCongeladas:
    return AclaracionesCongeladas.model_validate(json.loads(ruta.read_text(encoding="utf-8")))


def ruta_aclaraciones(criterios: CriteriosAceptacion) -> Path | None:
    """El `aclaraciones.json` que la hoja declara, o None si el caso no tiene."""
    return RAIZ_REPO / criterios.aclaraciones if criterios.aclaraciones else None


def huella(criterios: list[CriterioCongelado]) -> str:
    """SHA-256 del contenido de los criterios, independiente del formato del archivo."""
    canonico = json.dumps([c.model_dump(mode="json") for c in criterios], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


def huella_texto(ruta: Path) -> str:
    """SHA-256 de los bytes del archivo tal cual, sin normalizar."""
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def ruta_texto(criterios: CriteriosAceptacion) -> Path:
    """El `texto.md` que la hoja declara, resuelto desde la raiz del repo (o absoluto)."""
    return RAIZ_REPO / criterios.texto


def ruta_de(caso: str) -> Path:
    return DIRECTORIO / caso / "aceptacion.json"


def leer(ruta: Path) -> CriteriosAceptacion:
    return CriteriosAceptacion.model_validate(json.loads(ruta.read_text(encoding="utf-8")))


def congelados_de(caso: str) -> CriteriosAceptacion | None:
    """Los criterios congelados del caso, o None si no tiene o siguen en borrador."""
    ruta = ruta_de(caso)
    if not ruta.is_file():
        return None
    criterios = leer(ruta)
    return criterios if criterios.estado is EstadoCriterios.CONGELADO else None


def congelar(ruta: Path, hoy: date | None = None) -> CriteriosAceptacion:
    """Pasa un borrador a congelado: fecha, SHA-256 de sus criterios y SHA-256 de su texto."""
    criterios = leer(ruta)
    if criterios.estado is EstadoCriterios.CONGELADO:
        raise ValueError(f"'{criterios.caso}' ya esta congelado (version {criterios.version}).")
    archivo = ruta_texto(criterios)
    if not archivo.is_file():
        raise ValueError(f"La hoja de '{criterios.caso}' declara el texto {criterios.texto}, que no existe.")
    aclaraciones = ruta_aclaraciones(criterios)
    if aclaraciones is not None:
        if not aclaraciones.is_file():
            raise ValueError(f"La hoja de '{criterios.caso}' declara {criterios.aclaraciones}, que no existe.")
        pendientes = [p.identificador for p in leer_aclaraciones(aclaraciones).preguntas if p.respuesta is None]
        if pendientes:
            raise ValueError(
                f"Las aclaraciones de '{criterios.caso}' tienen preguntas sin responder: {pendientes}. "
                "El autor responde cada una (una respuesta vacia la omite) antes de congelar."
            )
    congelado = criterios.model_copy(
        update={
            "estado": EstadoCriterios.CONGELADO,
            "texto_sha256": huella_texto(archivo),
            "aclaraciones_sha256": huella_texto(aclaraciones) if aclaraciones is not None else None,
            "congelado_el": (hoy or date.today()).isoformat(),
            "sha256": huella(criterios.criterios),
        }
    )
    # En bytes, para que el archivo quede en LF tambien en Windows.
    ruta.write_bytes(
        (json.dumps(congelado.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    )
    return congelado


def verificar(criterios: CriteriosAceptacion, texto: Path, aclaraciones: Path | None = None) -> None:
    """Comprueba, antes de medir, que la hoja esta congelada y que ni ella ni lo que entra cambiaron."""
    if criterios.estado is not EstadoCriterios.CONGELADO:
        raise ValueError(
            f"La hoja de '{criterios.caso}' sigue en borrador: congelala con "
            "scripts/congelar_aceptacion.py antes de medir con ella."
        )
    obtenido = huella(criterios.criterios)
    if obtenido != criterios.sha256:
        raise ValueError(
            f"Los criterios de '{criterios.caso}' cambiaron despues de congelarlos: sha256 esperado "
            f"{criterios.sha256}, obtenido {obtenido}."
        )
    obtenido = huella_texto(texto)
    if obtenido != criterios.texto_sha256:
        raise ValueError(
            f"El texto {texto} no es el que se congelo con la hoja de '{criterios.caso}': "
            f"texto_sha256 esperado {criterios.texto_sha256}, obtenido {obtenido}."
        )
    if criterios.aclaraciones_sha256 is None:
        if aclaraciones is not None:
            raise ValueError(
                f"La hoja de '{criterios.caso}' se congelo sin aclaraciones y se quiere medir con {aclaraciones}."
            )
        return
    if aclaraciones is None:
        raise ValueError(f"La hoja de '{criterios.caso}' se congelo con aclaraciones y no se pasaron.")
    obtenido = huella_texto(aclaraciones)
    if obtenido != criterios.aclaraciones_sha256:
        raise ValueError(
            f"Las aclaraciones {aclaraciones} no son las que se congelaron con la hoja de '{criterios.caso}': "
            f"aclaraciones_sha256 esperado {criterios.aclaraciones_sha256}, obtenido {obtenido}."
        )


def como_historias(criterios: dict[str, Any]) -> list[dict[str, Any]]:
    """Cada criterio como una pseudo-historia con un unico criterio, para el agente de aceptacion."""
    return [
        {
            "identificador": c["identificador"],
            "necesidad": f"{c['funcionalidad']}: {c['texto']}",
            "criterios_aceptacion": [c["texto"]],
        }
        for c in criterios.get("criterios", [])
    ]


def referencia(criterios: dict[str, Any]) -> dict[str, Any]:
    """Lo que la ejecucion registra del instrumento: caso, version y hash."""
    return {
        "caso": criterios.get("caso"),
        "version": criterios.get("version"),
        "sha256": criterios.get("sha256"),
        "texto_sha256": criterios.get("texto_sha256"),
        "aclaraciones_sha256": criterios.get("aclaraciones_sha256"),
    }
