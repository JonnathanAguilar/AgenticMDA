"""Donde vive cada pieza del proyecto generado (modelos, rutas, operaciones) segun el estilo arquitectonico (ADR-020).

Lo necesitan varios modulos, por eso esta en un solo lugar.
"""

from __future__ import annotations

from dataclasses import dataclass

from schemas.layers.psm import EstiloArquitectonico


@dataclass(frozen=True)
class Disposicion:
    """Rutas y convenciones de un estilo."""

    estilo: EstiloArquitectonico
    # Modulo Python (con puntos) de las clases del ORM, una por tabla.
    paquete_orm: str
    # Modulo de las entidades de dominio puras; None si el estilo no las separa.
    paquete_entidades: str | None
    # Directorio de los routers de FastAPI.
    paquete_rutas: str
    # Directorio de los esquemas de entrada y salida de las rutas.
    paquete_esquemas: str
    # Directorio de las operaciones de dominio (servicios o casos de uso).
    paquete_operaciones: str
    # Directorio de las politicas de calculo (patron Strategy, capa PATRONES).
    paquete_politicas: str
    # Primer parametro de toda operacion: como recibe el acceso a los datos.
    parametro_datos: str
    anotacion_datos: str
    importe_datos: str
    # Paquetes que no pueden importar infraestructura (regla de dependencia).
    paquetes_puros: tuple[str, ...] = ()
    # Prefijos de modulo prohibidos en esos paquetes.
    importes_prohibidos: tuple[str, ...] = ()

    def ruta(self, paquete: str, modulo: str) -> str:
        """`app.domain.entities` + `product` -> `app/domain/entities/product.py`."""
        return f"{paquete.replace('.', '/')}/{modulo}.py"

    def archivo_operacion(self, nombre: str) -> str:
        return self.ruta(self.paquete_operaciones, nombre)

    def archivo_politica(self, modulo: str) -> str:
        return self.ruta(self.paquete_politicas, modulo)

    def clase_orm(self, clase: str) -> str:
        """Nombre de la clase del ORM: la entidad de dominio se queda con el nombre limpio."""
        return f"{clase}Orm" if self.paquete_entidades else clase


POR_CAPAS = Disposicion(
    estilo=EstiloArquitectonico.POR_CAPAS,
    paquete_orm="app.models",
    paquete_entidades=None,
    paquete_rutas="app.routers",
    paquete_esquemas="app.schemas",
    paquete_operaciones="app.services",
    paquete_politicas="app.politicas",
    parametro_datos="session",
    anotacion_datos="Session",
    importe_datos="from sqlalchemy.orm import Session",
)

HEXAGONAL = Disposicion(
    estilo=EstiloArquitectonico.HEXAGONAL,
    paquete_orm="app.adapters.outbound.persistence.models",
    paquete_entidades="app.domain.entities",
    paquete_rutas="app.adapters.inbound.api",
    paquete_esquemas="app.adapters.inbound.api.schemas",
    paquete_operaciones="app.application.use_cases",
    # Dentro del dominio: una regla de calculo es conocimiento del negocio, y asi le
    # alcanza la regla de dependencia.
    paquete_politicas="app.domain.politicas",
    parametro_datos="uow",
    anotacion_datos="UnidadDeTrabajo",
    importe_datos="from app.domain.ports.unidad_de_trabajo import UnidadDeTrabajo",
    paquetes_puros=("app/domain/", "app/application/"),
    importes_prohibidos=("sqlalchemy", "fastapi", "app.adapters", "app.core.database"),
)

_DISPOSICIONES = {d.estilo: d for d in (POR_CAPAS, HEXAGONAL)}


def disposicion_de(estilo: EstiloArquitectonico | str | None) -> Disposicion:
    """Disposicion de un estilo; sin estilo, por capas (artefactos anteriores a ARQ)."""
    return _DISPOSICIONES[EstiloArquitectonico(estilo or EstiloArquitectonico.POR_CAPAS)]
