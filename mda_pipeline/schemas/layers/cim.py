"""Capa CIM: el modelo del negocio, sin decisiones tecnicas. Alimenta al PIM.

Se arma en dos pasos: los requisitos aprobados (capa REQUISITOS) y el modelo del negocio que genera
el agente (glosario, actores, historias y reglas). `ensamblar_cim` los une.
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, ValidationInfo, model_validator

from schemas.layers.requisitos import ExclusionAlcance, RequisitoFuncionalAprobado, RequisitoNoFuncional

# Identificador tecnico canonico: minusculas, digitos y guion bajo. Se rechaza
# cualquier nomenclatura en espanol o camelCase para que la inconsistencia no
# se propague hasta los nombres de tablas y columnas.
PATRON_IDENTIFICADOR = r"^[a-z][a-z0-9_]*$"
PATRON_HISTORIA = r"^HU-\d{2}$"
PATRON_REGLA = r"^RN-\d{2}$"


class TipoRegla(str, Enum):
    """Naturaleza de una regla de negocio.

    Determina como la consumira el PSM: una restriccion suele volverse un
    CHECK o un indice unico, mientras que un calculo se vuelve logica de
    servicio.
    """

    RESTRICCION = "restriccion"
    CALCULO = "calculo"
    DERIVACION = "derivacion"
    VALIDACION = "validacion"


class TerminoGlosario(BaseModel):
    """Termino del vocabulario del dominio."""

    termino: str = Field(
        min_length=2,
        description="Termino tal como lo usa el negocio, en espanol. Ej: 'Factura'.",
    )
    identificador: str = Field(
        pattern=PATRON_IDENTIFICADOR,
        description=(
            "Identificador tecnico canonico en ingles, snake_case, minusculas y "
            "singular. Ej: 'invoice'. Sera el nombre usado en el codigo generado."
        ),
    )
    definicion: str = Field(
        min_length=15,
        description="Definicion del termino en espanol, en los terminos del negocio.",
    )
    sinonimos: list[str] = Field(
        default_factory=list,
        description="Otras formas en que el negocio nombra al mismo concepto.",
    )


class Actor(BaseModel):
    """Rol humano o sistema que interactua con el software."""

    identificador: str = Field(
        pattern=PATRON_IDENTIFICADOR,
        description="Identificador tecnico en ingles, snake_case. Ej: 'store_clerk'.",
    )
    nombre: str = Field(
        min_length=2, description="Nombre del rol en espanol. Ej: 'Cajero'."
    )
    descripcion: str = Field(
        min_length=15, description="Quien es y por que interactua con el sistema."
    )
    responsabilidades: list[str] = Field(
        min_length=1,
        description="Acciones que este actor realiza en el sistema, en espanol.",
    )
    # M6g (P4, dueno de la instancia): un cliente que inicia sesion es uno de los clientes.
    registrado_como: str | None = Field(
        default=None,
        pattern=PATRON_IDENTIFICADOR,
        description=(
            "Solo si cada persona de este actor esta registrada en el sistema como un termino del "
            "glosario y actua sobre SU propio registro (p. ej. el cliente del gimnasio que marca su "
            "entrada es uno de los 'client'): el identificador de ese termino. Nulo para el personal "
            "(cajero, recepcionista, dueno del negocio), que actua sobre los registros de otros."
        ),
    )


class HistoriaUsuario(BaseModel):
    """Necesidad funcional expresada desde la perspectiva de un actor."""

    identificador: str = Field(
        pattern=PATRON_HISTORIA,
        description="Identificador secuencial con formato 'HU-01'.",
    )
    actor: str = Field(
        pattern=PATRON_IDENTIFICADOR,
        description=(
            "Identificador de un actor declarado en la seccion 'actores'. "
            "No inventar actores que no esten en esa lista."
        ),
    )
    # C5 (ADR-036): los permisos de la app salen de aqui. Quien realiza la historia
    # puede ejecutar sus operaciones; otros actores, solo si se nombran.
    otros_actores: list[str] = Field(
        default_factory=list,
        description=(
            "Otros actores declarados que TAMBIEN pueden hacer lo mismo (p. ej. el dueno "
            "tambien registra ventas). Vacio si solo lo hace el actor de la historia."
        ),
    )
    necesidad: str = Field(
        min_length=15,
        description="Que necesita hacer el actor. En espanol, sin tecnicismos.",
    )
    beneficio: str = Field(
        min_length=10, description="Para que lo necesita: el valor de negocio."
    )
    criterios_aceptacion: list[str] = Field(
        min_length=1,
        description="Condiciones verificables que definen que la historia esta cumplida.",
    )


class ReglaNegocio(BaseModel):
    """Restriccion o politica del dominio que el software debe respetar."""

    identificador: str = Field(
        pattern=PATRON_REGLA, description="Identificador secuencial con formato 'RN-01'."
    )
    enunciado: str = Field(
        min_length=20,
        description="La regla en espanol, de forma precisa y verificable.",
    )
    tipo: TipoRegla = Field(description="Naturaleza de la regla.")
    terminos_glosario: list[str] = Field(
        min_length=1,
        description=(
            "Identificadores de terminos del glosario sobre los que opera la regla. "
            "Solo se admiten terminos declarados en la seccion 'glosario'."
        ),
    )


class HistoriaNegocio(HistoriaUsuario):
    """Historia de usuario tal como la produce el segundo paso del CIM.

    Cita los requisitos aprobados que realiza. Al ensamblar el CIM, ese enlace pasa a
    `historias` de cada requisito y la historia queda como en `HistoriaUsuario`.
    """

    requisitos: list[str] = Field(
        min_length=1,
        description=(
            "Identificadores de los requisitos funcionales aprobados (RF-01) que esta "
            "historia realiza. Solo requisitos de la lista aprobada."
        ),
    )


class RequisitoFuncional(RequisitoFuncionalAprobado):
    """Requisito aprobado en el primer paso, con las historias que lo realizan.

    La lista exacta de lo que el sistema hace que pidieron los tutores (reunion 01).
    El enunciado y los criterios no cambian despues de la aprobacion; las historias las
    enlaza el segundo paso del CIM.
    """

    historias: list[str] = Field(
        min_length=1,
        description=(
            "Identificadores de las historias de usuario (HU-01) que realizan este "
            "requisito. Solo historias declaradas en 'historias_usuario'."
        ),
    )


class _NucleoNegocio(BaseModel):
    """Lo que tienen en comun el modelo del negocio generado y el CIM completo.

    Las cardinalidades minimas no son arbitrarias: un CIM con un solo termino o
    sin reglas de negocio no aporta al PIM informacion suficiente para derivar
    un modelo de datos, y suele indicar que el modelo resumio los requisitos en
    lugar de analizarlos.
    """

    dominio: str = Field(
        min_length=5,
        description=(
            "Dominio del negocio en una frase. "
            "Ej: 'facturacion para tienda minorista'."
        ),
    )
    resumen: str = Field(
        min_length=40,
        description="Sintesis en espanol de lo que el sistema debe lograr.",
    )
    glosario: list[TerminoGlosario] = Field(
        min_length=3, description="Vocabulario del dominio."
    )
    actores: list[Actor] = Field(min_length=1, description="Roles que usan el sistema.")
    historias_usuario: list[HistoriaUsuario] = Field(
        min_length=3, description="Necesidades funcionales."
    )
    reglas_negocio: list[ReglaNegocio] = Field(
        min_length=2, description="Politicas y restricciones del dominio."
    )

    # ----------------------------------------------------------------------
    # Validacion semantica cruzada (Micro-QA)
    #
    # Cada validador de esta seccion detecta una forma concreta de incoherencia
    # relacional. Ninguno es expresable en JSON Schema, por lo que el proveedor
    # no los puede satisfacer por construccion: son la fuente de los fallos que
    # ejercitan el bucle de autocorreccion.
    # ----------------------------------------------------------------------

    def _secciones_con_identificador(self) -> list[tuple[str, list[Any]]]:
        return [
            ("glosario", self.glosario),
            ("actores", self.actores),
            ("historias_usuario", self.historias_usuario),
            ("reglas_negocio", self.reglas_negocio),
        ]

    @model_validator(mode="after")
    def _identificadores_unicos(self) -> _NucleoNegocio:
        """Detecta duplicados, sintoma tipico de regeneracion parcial."""
        for campo, elementos in self._secciones_con_identificador():
            vistos: set[str] = set()
            duplicados: set[str] = set()
            for elemento in elementos:
                if elemento.identificador in vistos:
                    duplicados.add(elemento.identificador)
                vistos.add(elemento.identificador)
            if duplicados:
                raise ValueError(
                    f"La seccion '{campo}' tiene identificadores duplicados: "
                    f"{sorted(duplicados)}. Cada elemento debe tener uno unico."
                )
        return self

    @model_validator(mode="after")
    def _historias_referencian_actores_existentes(self) -> _NucleoNegocio:
        """Detecta la referencia a un actor que nunca fue declarado."""
        declarados = {actor.identificador for actor in self.actores}
        huerfanas = [
            f"{h.identificador} -> '{actor}'"
            for h in self.historias_usuario
            for actor in [h.actor, *h.otros_actores]
            if actor not in declarados
        ]
        if huerfanas:
            raise ValueError(
                f"Estas historias referencian actores inexistentes: {huerfanas}. "
                f"Actores declarados: {sorted(declarados)}. Corrige el campo "
                "'actor' (u 'otros_actores') de cada historia o anade el actor a la "
                "seccion 'actores'."
            )
        repetidos = [h.identificador for h in self.historias_usuario if h.actor in h.otros_actores]
        if repetidos:
            raise ValueError(
                f"En estas historias 'otros_actores' repite el actor principal: {repetidos}. "
                "Quitalo de 'otros_actores'."
            )
        return self

    @model_validator(mode="after")
    def _reglas_citan_terminos_existentes(self) -> _NucleoNegocio:
        """Detecta reglas que operan sobre vocabulario no definido."""
        declarados = {termino.identificador for termino in self.glosario}
        problemas = [
            f"{regla.identificador} -> "
            f"{sorted(set(regla.terminos_glosario) - declarados)}"
            for regla in self.reglas_negocio
            if not set(regla.terminos_glosario) <= declarados
        ]
        if problemas:
            raise ValueError(
                f"Estas reglas citan terminos ausentes del glosario: {problemas}. "
                f"Terminos declarados: {sorted(declarados)}. Anade los terminos "
                "faltantes al glosario o corrige 'terminos_glosario'."
            )
        return self

    @model_validator(mode="after")
    def _actores_registrados_en_el_glosario(self) -> _NucleoNegocio:
        """Un actor registrado como un termino cita un termino que existe (M6g)."""
        declarados = {termino.identificador for termino in self.glosario}
        problemas = [
            f"{a.identificador} -> '{a.registrado_como}'"
            for a in self.actores if a.registrado_como and a.registrado_como not in declarados
        ]
        if problemas:
            raise ValueError(
                f"Estos actores dicen estar registrados como un termino que no esta en el glosario: "
                f"{problemas}. Terminos declarados: {sorted(declarados)}. Corrige 'registrado_como' "
                "o dejalo en null si el actor es parte del personal."
            )
        return self

    @model_validator(mode="after")
    def _glosario_sin_palabras_reservadas(self) -> _NucleoNegocio:
        """Un termino del glosario no puede ser palabra reservada de Python (ADR-058).

        El PIM nombra sus entidades con los identificadores del glosario y rechaza las palabras
        reservadas: si el CIM acepta 'return', ninguna respuesta del PIM cumple ambas reglas.
        """
        from schemas.layers.pim import PALABRAS_RESERVADAS_PYTHON

        reservados = sorted(
            t.identificador for t in self.glosario if t.identificador in PALABRAS_RESERVADAS_PYTHON
        )
        if reservados:
            raise ValueError(
                f"Estos identificadores del glosario son palabras reservadas de Python y no pueden "
                f"ser nombres en el codigo generado: {reservados}. Usa un identificador mas "
                "especifico del negocio (p. ej. 'return' -> 'sale_return', 'class' -> 'product_class')."
            )
        return self

    @model_validator(mode="after")
    def _actores_efectivamente_usados(self) -> _NucleoNegocio:
        """Detecta actores declarados que no tienen ninguna historia."""
        usados = {a for h in self.historias_usuario for a in [h.actor, *h.otros_actores]}
        sin_uso = sorted({a.identificador for a in self.actores} - usados)
        if sin_uso:
            raise ValueError(
                f"Estos actores no aparecen en ninguna historia de usuario: "
                f"{sin_uso}. Anade al menos una historia por actor, o elimina "
                "los actores que no interactuan con el sistema."
            )
        return self


def _requisitos_del_contexto(info: ValidationInfo) -> dict[str, Any] | None:
    """La lista aprobada en el primer paso, si la validacion la trae en el contexto."""
    requisitos = (info.context or {}).get("requisitos") if info.context else None
    return requisitos or None


class ModeloNegocio(_NucleoNegocio):
    """Segundo paso del CIM: el modelo del negocio construido sobre la lista aprobada.

    Es lo que genera el agente CIM. No repite los requisitos: cada historia cita los
    que realiza, y `ensamblar_cim` arma con ambos el CIM completo.
    """

    historias_usuario: list[HistoriaNegocio] = Field(  # type: ignore[assignment]
        min_length=3,
        description="Necesidades funcionales, cada una enlazada a los requisitos que realiza.",
    )

    @model_validator(mode="after")
    def _historias_realizan_requisitos_aprobados(self, info: ValidationInfo) -> ModeloNegocio:
        """Cada historia cita requisitos que existen y cada requisito tiene su historia."""
        requisitos = _requisitos_del_contexto(info)
        if requisitos is None:
            return self
        aprobados = [rf["identificador"] for rf in requisitos.get("requisitos_funcionales", [])]
        ajenas = [
            f"{h.identificador} -> {sorted(set(h.requisitos) - set(aprobados))}"
            for h in self.historias_usuario
            if not set(h.requisitos) <= set(aprobados)
        ]
        if ajenas:
            raise ValueError(
                f"Estas historias citan requisitos que no estan en la lista aprobada: "
                f"{ajenas}. Requisitos aprobados: {aprobados}. Corrige 'requisitos' de "
                "cada historia; la lista aprobada no se puede ampliar."
            )
        realizados = {rf for h in self.historias_usuario for rf in h.requisitos}
        sin_historia = [rf for rf in aprobados if rf not in realizados]
        if sin_historia:
            raise ValueError(
                f"Estos requisitos aprobados no tienen ninguna historia que los realice: "
                f"{sin_historia}. Anade una historia por requisito, o cita el requisito en "
                "'requisitos' de una historia existente."
            )
        return self


class CIMArtifact(_NucleoNegocio):
    """Modelo Computacional Independiente completo.

    Reune los requisitos aprobados en el primer paso y el modelo del negocio que los
    realiza. Es lo que leen las capas siguientes y lo que el humano revisa en el
    segundo paso.
    """

    requisitos_funcionales: list[RequisitoFuncional] = Field(
        min_length=1,
        description="Lo que el sistema debe hacer. Toda historia queda cubierta por alguno.",
    )
    requisitos_no_funcionales: list[RequisitoNoFuncional] = Field(
        min_length=1,
        description="Cualidades que el sistema debe tener (ISO/IEC 25010).",
    )
    fuera_de_alcance: list[ExclusionAlcance] = Field(
        default_factory=list,
        description=(
            "La frontera aprobada en el primer paso: lo que el negocio pidio y el sistema no "
            "hace. Ninguna capa siguiente lo modela."
        ),
    )

    def _secciones_con_identificador(self) -> list[tuple[str, list[Any]]]:
        return [
            *super()._secciones_con_identificador(),
            ("requisitos_funcionales", self.requisitos_funcionales),
            ("requisitos_no_funcionales", self.requisitos_no_funcionales),
            ("fuera_de_alcance", self.fuera_de_alcance),
        ]

    @model_validator(mode="after")
    def _requisitos_citan_historias_existentes(self) -> CIMArtifact:
        """Detecta un requisito funcional apoyado en una historia que no existe."""
        declaradas = {h.identificador for h in self.historias_usuario}
        problemas = [
            f"{rf.identificador} -> {sorted(set(rf.historias) - declaradas)}"
            for rf in self.requisitos_funcionales
            if not set(rf.historias) <= declaradas
        ]
        if problemas:
            raise ValueError(
                f"Estos requisitos funcionales citan historias inexistentes: {problemas}. "
                f"Historias declaradas: {sorted(declaradas)}. Corrige 'historias' de "
                "cada requisito."
            )
        return self

    @model_validator(mode="after")
    def _historias_cubiertas_por_requisitos(self) -> CIMArtifact:
        """Detecta historias que ningun requisito funcional recoge."""
        cubiertas = {hu for rf in self.requisitos_funcionales for hu in rf.historias}
        sin_cubrir = sorted({h.identificador for h in self.historias_usuario} - cubiertas)
        if sin_cubrir:
            raise ValueError(
                f"Estas historias no estan cubiertas por ningun requisito funcional: "
                f"{sin_cubrir}. Anadelas a 'historias' de un requisito existente o "
                "crea uno nuevo."
            )
        return self

    @model_validator(mode="after")
    def _requisitos_aprobados_intactos(self, info: ValidationInfo) -> CIMArtifact:
        """La lista aprobada no cambia en el segundo paso: solo cambian las historias de cada requisito (ADR-027)."""
        requisitos = _requisitos_del_contexto(info)
        if requisitos is None:
            return self
        diferentes = cambios_en_requisitos(
            requisitos,
            self.model_dump(
                mode="json", include={"requisitos_funcionales", "requisitos_no_funcionales", "fuera_de_alcance"}
            ),
        )
        if diferentes:
            raise ValueError(
                f"Los requisitos aprobados no se pueden cambiar en el modelo del negocio: "
                f"{diferentes}. Solo se pueden cambiar las historias de cada requisito; "
                "para cambiar la lista, vuelve al paso de requisitos."
            )
        return self


def _comparables(requisitos: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Los requisitos y las exclusiones por identificador, sin las historias ni las preguntas."""
    comparables: dict[str, dict[str, Any]] = {}
    for rf in requisitos.get("requisitos_funcionales", []):
        comparables[rf["identificador"]] = {
            "enunciado": rf.get("enunciado"),
            "criterios_aceptacion": list(rf.get("criterios_aceptacion", [])),
        }
    for rnf in requisitos.get("requisitos_no_funcionales", []):
        comparables[rnf["identificador"]] = {
            "categoria": rnf.get("categoria"),
            "enunciado": rnf.get("enunciado"),
            "criterio_medible": rnf.get("criterio_medible"),
        }
    for fa in requisitos.get("fuera_de_alcance", []):
        comparables[fa["identificador"]] = {
            "cita": fa.get("cita"),
            "categoria": fa.get("categoria"),
            "motivo": fa.get("motivo"),
            "alternativa": fa.get("alternativa"),
        }
    return comparables


def cambios_en_requisitos(aprobados: dict[str, Any], actuales: dict[str, Any]) -> list[str]:
    """Que requisitos de `actuales` faltan, sobran o difieren de los aprobados."""
    antes, despues = _comparables(aprobados), _comparables(actuales)
    return (
        [f"{i} falta" for i in sorted(antes.keys() - despues.keys())]
        + [f"{i} no estaba aprobado" for i in sorted(despues.keys() - antes.keys())]
        + [f"{i} cambio" for i in sorted(antes.keys() & despues.keys()) if antes[i] != despues[i]]
    )


def ensamblar_cim(negocio: dict[str, Any], requisitos: dict[str, Any]) -> dict[str, Any]:
    """Une el modelo del negocio y la lista aprobada en el CIM completo.

    Cada requisito recibe las historias que lo citan.
    """
    historias = negocio.get("historias_usuario", [])
    funcionales = [
        {
            **rf,
            "historias": [
                h["identificador"] for h in historias if rf["identificador"] in h.get("requisitos", [])
            ],
        }
        for rf in requisitos.get("requisitos_funcionales", [])
    ]
    return {
        **{clave: valor for clave, valor in negocio.items() if clave != "historias_usuario"},
        "historias_usuario": [
            {clave: valor for clave, valor in h.items() if clave != "requisitos"} for h in historias
        ],
        "requisitos_funcionales": funcionales,
        "requisitos_no_funcionales": list(requisitos.get("requisitos_no_funcionales", [])),
        "fuera_de_alcance": list(requisitos.get("fuera_de_alcance", [])),
    }


def desensamblar_cim(cim: dict[str, Any]) -> dict[str, Any]:
    """Inversa de `ensamblar_cim`: saca el modelo del negocio de un CIM completo.

    Es la forma que el agente debe devolver.
    """
    funcionales = cim.get("requisitos_funcionales", [])
    return {
        **{
            clave: valor
            for clave, valor in cim.items()
            if clave
            not in ("historias_usuario", "requisitos_funcionales", "requisitos_no_funcionales", "fuera_de_alcance")
        },
        "historias_usuario": [
            {
                **h,
                "requisitos": [
                    rf["identificador"]
                    for rf in funcionales
                    if h.get("identificador") in rf.get("historias", [])
                ],
            }
            for h in cim.get("historias_usuario", [])
        ],
    }


def contexto_cim(requisitos: dict[str, Any] | None) -> dict[str, Any]:
    """Contexto de validacion del segundo paso del CIM: la lista aprobada."""
    return {"requisitos": requisitos or {}}


def requisitos_de_cim(cim: dict[str, Any]) -> dict[str, Any]:
    """La lista aprobada que contiene un CIM completo.

    Sirve para dar al agente CIM, fuera del pipeline, la entrada que tendria.
    """
    return {
        "requisitos_funcionales": [
            {clave: valor for clave, valor in rf.items() if clave != "historias"}
            for rf in cim.get("requisitos_funcionales", [])
        ],
        "requisitos_no_funcionales": list(cim.get("requisitos_no_funcionales", [])),
        "preguntas": [],
        "fuera_de_alcance": list(cim.get("fuera_de_alcance", [])),
    }
