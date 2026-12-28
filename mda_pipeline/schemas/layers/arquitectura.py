"""Capa ARQ: la recomendacion de estilo arquitectonico, entre el PIM y el PSM (ADR-020).

El agente evalua cada estilo del catalogo, recomienda uno y lo argumenta citando elementos del CIM y
del PIM. El usuario puede cambiarlo.
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, ValidationInfo, field_validator, model_validator

from schemas.layers.psm import EstiloArquitectonico

# Descripcion de cada estilo tal como la recibe el agente y la ve el usuario. Vive en
# el codigo y no en el prompt porque es el catalogo cerrado que el esquema acepta.
CATALOGO_ESTILOS: dict[EstiloArquitectonico, str] = {
    EstiloArquitectonico.POR_CAPAS: (
        "Arquitectura por capas: rutas HTTP -> servicios -> modelos ORM sobre la base de "
        "datos. Simple, directa y con poca ceremonia; la logica de negocio queda cerca "
        "del acceso a datos. Adecuada para sistemas CRUD pequenos o medianos con reglas "
        "sencillas y un unico canal de entrada."
    ),
    EstiloArquitectonico.HEXAGONAL: (
        "Arquitectura hexagonal (puertos y adaptadores): el dominio y los casos de uso "
        "no dependen de la base de datos ni del framework web; se comunican con ellos "
        "mediante puertos (interfaces) implementados por adaptadores. Mas archivos y "
        "mas indirecciones, a cambio de aislar reglas de negocio complejas, facilitar "
        "las pruebas del dominio y cambiar la persistencia o anadir canales sin tocarlo."
    ),
}


class Adecuacion(str, Enum):
    """Cuan adecuado es un estilo para este sistema concreto."""

    ALTA = "alta"
    MEDIA = "media"
    BAJA = "baja"


_RANGO = {Adecuacion.ALTA: 3, Adecuacion.MEDIA: 2, Adecuacion.BAJA: 1}


class EvaluacionEstilo(BaseModel):
    """Lo que un estilo aporta y lo que cuesta, para ESTE sistema."""

    estilo: EstiloArquitectonico = Field(description="Estilo evaluado.")
    adecuacion: Adecuacion = Field(description="Adecuacion del estilo a este sistema.")
    ventajas: list[str] = Field(
        min_length=1, description="Ventajas concretas para este sistema, no genericas."
    )
    desventajas: list[str] = Field(
        min_length=1, description="Costos o riesgos concretos para este sistema."
    )


class Factor(BaseModel):
    """Un elemento del sistema que pesa en la decision."""

    referencia: str = Field(
        description=(
            "Elemento citado: un requisito no funcional (RNF-01) o funcional (RF-01), "
            "una historia (HU-01), una regla (RN-01), una operacion (OP-1) o una "
            "entidad del PIM (su identificador)."
        )
    )
    observacion: str = Field(
        min_length=20, description="Por que ese elemento influye en la eleccion del estilo."
    )
    favorece: EstiloArquitectonico = Field(description="Estilo al que favorece este factor.")


class DecisionArquitectonica(BaseModel):
    """Recomendacion argumentada del agente y eleccion final del usuario."""

    estilo_recomendado: EstiloArquitectonico = Field(
        description="Estilo que el agente recomienda para este sistema."
    )
    justificacion: str = Field(
        min_length=150,
        description=(
            "Argumento de la recomendacion en lenguaje claro para el dueno del negocio: "
            "por que este estilo y no el otro, a la luz del tamano y las reglas del sistema."
        ),
    )
    factores: list[Factor] = Field(
        min_length=2, description="Elementos del CIM y del PIM que pesan en la decision."
    )
    evaluaciones: list[EvaluacionEstilo] = Field(
        description="Una evaluacion por cada estilo del catalogo."
    )
    estilo_elegido: EstiloArquitectonico | None = Field(
        default=None,
        description=(
            "Decision del usuario. El agente la deja vacia: se completa con la "
            "recomendacion y el usuario puede cambiarla en la revision."
        ),
    )

    @field_validator("estilo_elegido", mode="before")
    @classmethod
    def _sin_eleccion(cls, valor: Any) -> Any:
        # Algunos modelos escriben el nulo como texto ("null"): es la misma decision
        # vacia, no un estilo desconocido que valga un intento de reparacion.
        if isinstance(valor, str) and valor.strip().lower() in ("", "null", "none"):
            return None
        return valor

    @model_validator(mode="after")
    def _una_evaluacion_por_estilo(self) -> DecisionArquitectonica:
        evaluados = [e.estilo for e in self.evaluaciones]
        faltan = [s.value for s in CATALOGO_ESTILOS if s not in evaluados]
        repetidos = sorted({s.value for s in evaluados if evaluados.count(s) > 1})
        if faltan or repetidos:
            partes = []
            if faltan:
                partes.append(f"faltan por evaluar: {', '.join(faltan)}")
            if repetidos:
                partes.append(f"evaluados mas de una vez: {', '.join(repetidos)}")
            raise ValueError(
                "Cada estilo del catalogo debe evaluarse exactamente una vez; "
                + "; ".join(partes)
                + ". El usuario necesita ver la alternativa y su costo para decidir."
            )
        return self

    @model_validator(mode="after")
    def _recomendacion_coherente(self) -> DecisionArquitectonica:
        adecuacion = {e.estilo: _RANGO[e.adecuacion] for e in self.evaluaciones}
        propia = adecuacion.get(self.estilo_recomendado, 0)
        mejores = [s.value for s, r in adecuacion.items() if r > propia]
        if mejores:
            raise ValueError(
                f"Se recomienda '{self.estilo_recomendado.value}' pero su adecuacion es "
                f"menor que la de: {', '.join(mejores)}. La recomendacion debe ser el "
                "estilo mejor evaluado, o la evaluacion debe corregirse."
            )
        if not any(f.favorece == self.estilo_recomendado for f in self.factores):
            raise ValueError(
                f"Ningun factor favorece a '{self.estilo_recomendado.value}', el estilo "
                "recomendado: la recomendacion debe apoyarse en al menos un elemento "
                "concreto del sistema."
            )
        return self

    @model_validator(mode="after")
    def _factores_trazables(self, info: ValidationInfo) -> DecisionArquitectonica:
        contexto = (info.context or {}) if info.context else {}
        cim, pim = contexto.get("cim"), contexto.get("pim")
        if not cim or not pim:
            return self

        no_funcionales = {r["identificador"] for r in cim.get("requisitos_no_funcionales", [])}
        existentes = {h["identificador"] for h in cim.get("historias_usuario", [])}
        existentes |= {r["identificador"] for r in cim.get("reglas_negocio", [])}
        existentes |= {r["identificador"] for r in cim.get("requisitos_funcionales", [])}
        existentes |= no_funcionales
        existentes |= {o["identificador"] for o in pim.get("operaciones", [])}
        existentes |= {e["identificador"] for e in pim.get("entidades", [])}

        huerfanos = [f.referencia for f in self.factores if f.referencia not in existentes]
        if huerfanos:
            raise ValueError(
                "Estos factores citan elementos que no existen en el CIM ni en el PIM: "
                f"{huerfanos}. Cita requisitos (RNF-01, RF-01), historias (HU-01), "
                "reglas (RN-01), operaciones (OP-1) o entidades existentes."
            )
        # Los RNF son las cualidades que la arquitectura debe garantizar: una
        # recomendacion que no cita ninguno no se apoya en lo que el negocio exige.
        if no_funcionales and not any(f.referencia in no_funcionales for f in self.factores):
            raise ValueError(
                "Ningun factor cita un requisito no funcional, y el CIM declara "
                f"{sorted(no_funcionales)}. Al menos un factor debe citar el RNF que mas "
                "pesa en la eleccion del estilo."
            )
        return self


def ensamblar_arquitectura(decision: dict[str, Any]) -> dict[str, Any]:
    """La decision aprobada con la eleccion del usuario; si no eligio, la recomendada.

    Asi el PSM siempre recibe un estilo.
    """
    return {**decision, "estilo_elegido": decision.get("estilo_elegido") or decision.get("estilo_recomendado")}


def contexto_arquitectura(cim: dict[str, Any], pim: dict[str, Any]) -> dict[str, Any]:
    """Contexto de validacion del Micro-QA de la capa ARQ."""
    return {"cim": cim, "pim": pim}


def metricas_de_tamano(cim: dict[str, Any], pim: dict[str, Any]) -> dict[str, int]:
    """Tamano del sistema, calculado y no estimado por el modelo: la recomendacion debe apoyarse en estos hechos."""
    reglas = cim.get("reglas_negocio", [])
    return {
        "entidades": len(pim.get("entidades", [])),
        "relaciones": len(pim.get("relaciones", [])),
        "operaciones": len(pim.get("operaciones", [])),
        "historias": len(cim.get("historias_usuario", [])),
        "actores": len(cim.get("actores", [])),
        "reglas": len(reglas),
        "reglas_de_calculo": sum(1 for r in reglas if r.get("tipo") == "calculo"),
        "reglas_de_restriccion_o_validacion": sum(
            1 for r in reglas if r.get("tipo") in ("restriccion", "validacion")
        ),
    }
