"""Dobles de prueba compartidos por las pruebas de agentes y de grafo."""

from __future__ import annotations

import copy
from typing import Any

from langchain_core.messages import AIMessage
from pydantic import BaseModel, ValidationError

TOKENS_POR_INTENTO = {"input": 100, "output": 50, "total": 150}


class EstructuradoSimulado:
    """Imita el runnable que devuelve `with_structured_output(include_raw=True)`."""

    def __init__(self, esquema: type[BaseModel], respuestas: list[dict[str, Any]]):
        self.esquema = esquema
        self.respuestas = respuestas
        self.invocaciones: list[list[Any]] = []

    def invoke(self, mensajes: list[Any], *args: Any, **kwargs: Any) -> dict[str, Any]:
        self.invocaciones.append(mensajes)
        # Tras agotar la secuencia se repite la ultima respuesta, de modo que una
        # lista de un solo elemento invalido sirva para probar el agotamiento.
        indice = min(len(self.invocaciones) - 1, len(self.respuestas) - 1)
        payload = self.respuestas[indice]
        if self.esquema.__name__ == "ModeloNegocio" and "requisitos_funcionales" in payload:
            # Un CIM completo hace las veces del modelo del negocio (ADR-027).
            payload = _negocio_de(payload)

        cruda = AIMessage(
            content="",
            tool_calls=[
                {
                    "name": self.esquema.__name__,
                    "args": payload,
                    "id": f"call_{len(self.invocaciones)}",
                    "type": "tool_call",
                }
            ],
            usage_metadata={
                "input_tokens": TOKENS_POR_INTENTO["input"],
                "output_tokens": TOKENS_POR_INTENTO["output"],
                "total_tokens": TOKENS_POR_INTENTO["total"],
            },
        )

        try:
            return {
                "raw": cruda,
                "parsed": self.esquema.model_validate(payload),
                "parsing_error": None,
            }
        except ValidationError as exc:
            return {"raw": cruda, "parsed": None, "parsing_error": exc}


class LLMSimulado:
    """Motor que devuelve una secuencia predefinida de salidas."""

    def __init__(self, respuestas: list[dict[str, Any]]):
        self.respuestas = respuestas
        self.estructurado: EstructuradoSimulado | None = None

    def with_structured_output(
        self, esquema: type[BaseModel], include_raw: bool = False, **kwargs: Any
    ) -> EstructuradoSimulado:
        # Mismo runnable entre llamadas, para acumular el historial de invocaciones.
        if self.estructurado is None:
            self.estructurado = EstructuradoSimulado(esquema, self.respuestas)
        return self.estructurado

    @property
    def invocaciones(self) -> list[list[Any]]:
        """Mensajes recibidos en cada intento, en orden."""
        return self.estructurado.invocaciones if self.estructurado else []


def _requisitos_de(completos: list[dict[str, Any]]) -> dict[str, Any]:
    """La lista aprobada del ultimo CIM completo que tenga requisitos."""
    from schemas.layers.cim import requisitos_de_cim

    con_requisitos = [c for c in completos if c.get("requisitos_funcionales")]
    lista = requisitos_de_cim(con_requisitos[-1] if con_requisitos else completos[-1])
    # Desde M6a el agente dice si el negocio esta en el alcance.
    return {**lista, "alcance_del_negocio": {"en_alcance": True, "actividad": "tienda de barrio", "motivo": None}}


def _negocio_de(cim: dict[str, Any]) -> dict[str, Any]:
    """El modelo del negocio que, ensamblado con su lista, da ese CIM completo."""
    from schemas.layers.cim import desensamblar_cim

    return desensamblar_cim(copy.deepcopy(cim))


class LLMPorCapa:
    """Motor que devuelve una secuencia distinta segun el esquema solicitado."""

    def __init__(self, respuestas_por_esquema: dict[str, list[dict[str, Any]]]):
        self.respuestas_por_esquema = dict(respuestas_por_esquema)
        self.runnables: dict[str, EstructuradoSimulado] = {}
        completos = self.respuestas_por_esquema.get("CIMArtifact")
        if completos:
            self.respuestas_por_esquema.setdefault("RequisitosArtifact", [_requisitos_de(completos)])

    def with_structured_output(
        self, esquema: type[BaseModel], include_raw: bool = False, **kwargs: Any
    ) -> EstructuradoSimulado:
        nombre = esquema.__name__
        if nombre == "ModeloNegocio" and "CIMArtifact" in self.respuestas_por_esquema:
            # Mismo historial que el CIM completo del que se deriva.
            nombre = "CIMArtifact"
            if nombre not in self.runnables:
                self.runnables[nombre] = EstructuradoSimulado(
                    esquema, self.respuestas_por_esquema["CIMArtifact"]
                )
            return self.runnables[nombre]
        if nombre not in self.respuestas_por_esquema:
            raise AssertionError(
                f"El doble no tiene respuestas para '{nombre}'. Declaradas: "
                f"{sorted(self.respuestas_por_esquema)}."
            )
        # Un runnable por esquema, reutilizado entre intentos de la misma capa,
        # para que su historial de invocaciones sea acumulativo.
        if nombre not in self.runnables:
            self.runnables[nombre] = EstructuradoSimulado(
                esquema, self.respuestas_por_esquema[nombre]
            )
        return self.runnables[nombre]

    def invocaciones_de(self, nombre_esquema: str) -> list[list[Any]]:
        """Mensajes que recibio la capa del esquema indicado, en orden."""
        runnable = self.runnables.get(nombre_esquema)
        return runnable.invocaciones if runnable else []

    def intentos_de(self, nombre_esquema: str) -> int:
        """Numero de invocaciones que consumio esa capa."""
        return len(self.invocaciones_de(nombre_esquema))


class LLMQueFalla:
    """Motor que siempre lanza una excepcion de transporte."""

    def __init__(self, mensaje: str = "Error simulado de la API"):
        self.mensaje = mensaje
        self.llamadas = 0

    def with_structured_output(self, esquema: type[BaseModel], **kwargs: Any) -> "LLMQueFalla":
        return self

    def invoke(self, mensajes: list[Any], *args: Any, **kwargs: Any) -> dict[str, Any]:
        self.llamadas += 1
        raise RuntimeError(self.mensaje)


class _Cursor:
    def __init__(self, documentos: list[dict[str, Any]]) -> None:
        self.documentos = documentos

    def sort(self, campo: str, direccion: int) -> _Cursor:
        self.documentos.sort(key=lambda d: d[campo], reverse=direccion < 0)
        return self

    def limit(self, n: int) -> _Cursor:
        self.documentos = self.documentos[:n]
        return self

    def __iter__(self):
        return iter(self.documentos)


class ColeccionEnMemoria:
    """La parte de una coleccion de PyMongo que usa `corpus_repository`."""

    def __init__(self) -> None:
        self.documentos: list[dict[str, Any]] = []
        self.unicos: list[tuple[str, ...]] = []

    def create_index(self, claves, unique: bool = False, name: str = "") -> str:
        if unique:
            campos = tuple(campo for campo, _ in claves)
            if campos not in self.unicos:
                self.unicos.append(campos)
        return name

    @staticmethod
    def _coincide(documento: dict[str, Any], filtro: dict[str, Any]) -> bool:
        return all(documento.get(k) == v for k, v in filtro.items())

    @staticmethod
    def _proyectar(documento: dict[str, Any], proyeccion: dict[str, bool] | None):
        copia = dict(documento)
        if not proyeccion:
            return copia
        incluidos = [k for k, v in proyeccion.items() if v and k != "_id"]
        if incluidos:
            copia = {k: copia[k] for k in incluidos if k in copia}
        return {k: v for k, v in copia.items() if proyeccion.get(k, True)}

    def insert_one(self, documento: dict[str, Any]) -> None:
        from pymongo.errors import DuplicateKeyError

        for campos in self.unicos:
            clave = {c: documento.get(c) for c in campos}
            if any(self._coincide(d, clave) for d in self.documentos):
                raise DuplicateKeyError(f"duplicado: {clave}")
        self.documentos.append(dict(documento))

    def find_one(self, filtro: dict[str, Any], proyeccion: dict[str, bool] | None = None):
        return next(iter(self.find(filtro, proyeccion)), None)

    def find(self, filtro: dict[str, Any], proyeccion: dict[str, bool] | None = None) -> _Cursor:
        return _Cursor(
            [self._proyectar(d, proyeccion) for d in self.documentos if self._coincide(d, filtro)]
        )

    def update_one(self, filtro: dict[str, Any], cambios: dict[str, Any]) -> None:
        for documento in self.documentos:
            if self._coincide(documento, filtro):
                documento.update(cambios["$set"])
                return

    def delete_one(self, filtro: dict[str, Any]) -> None:
        for indice, documento in enumerate(self.documentos):
            if self._coincide(documento, filtro):
                del self.documentos[indice]
                return

    def delete_many(self, filtro: dict[str, Any]) -> None:
        self.documentos = [d for d in self.documentos if not self._coincide(d, filtro)]


def corpus_en_memoria(monkeypatch: Any, sembrar: bool = True) -> dict[str, ColeccionEnMemoria]:
    """Sustituye las colecciones del corpus por colecciones en memoria."""
    from services import corpus_repository

    colecciones = {"casos": ColeccionEnMemoria(), "versiones": ColeccionEnMemoria()}
    monkeypatch.setattr(corpus_repository, "_casos", lambda: colecciones["casos"])
    monkeypatch.setattr(corpus_repository, "_versiones", lambda: colecciones["versiones"])
    corpus_repository.ensure_indexes()
    if sembrar:
        corpus_repository.sembrar()
    return colecciones


def prompts_en_memoria(monkeypatch: Any, sembrar: bool = True) -> dict[str, ColeccionEnMemoria]:
    """Sustituye las colecciones de prompts por colecciones en memoria (ADR-018)."""
    from services import prompts_repository

    colecciones = {"prompts": ColeccionEnMemoria(), "versiones": ColeccionEnMemoria()}
    monkeypatch.setattr(prompts_repository, "_prompts", lambda: colecciones["prompts"])
    monkeypatch.setattr(prompts_repository, "_versiones", lambda: colecciones["versiones"])
    prompts_repository.ensure_indexes()
    if sembrar:
        from agents.prompts import AGENTES, piezas_genericas

        prompts_repository.sembrar(
            {agente: piezas_genericas(agente) for agente in AGENTES}, nota="Generico de pruebas"
        )
    return colecciones
