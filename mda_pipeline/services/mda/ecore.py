"""Metamodelos Ecore (EMOF) derivados de los esquemas Pydantic (M4b).

Los esquemas de `schemas/layers` son los metamodelos del pipeline: cada clase es una metaclase y
cada campo una propiedad. Aqui se traducen a Ecore para generar los `.ecore` y los XMI.
"""

from __future__ import annotations

import inspect
import io
import types
from enum import Enum
from functools import cache
from pathlib import Path
from typing import Annotated, Any, Union, get_args, get_origin

from pydantic import BaseModel
from pydantic.fields import FieldInfo
from pydantic_core import PydanticUndefined
from pyecore.ecore import (
    EAnnotation,
    EAttribute,
    EBoolean,
    EBooleanObject,
    EClass,
    EDataType,
    EDouble,
    EDoubleObject,
    EEnum,
    EEnumLiteral,
    EInt,
    EIntegerObject,
    EPackage,
    EReference,
    EString,
    EStructuralFeature,
)
from pyecore.resources import URI, ResourceSet

from schemas.layers.cim import CIMArtifact
from schemas.layers.pim import PIMCompleto
from schemas.layers.psm import PSMArtifact
from schemas.layers.requisitos import CATEGORIAS_2011, CategoriaCalidad

# La clase raiz de cada modelo: lo que se guarda como `cim.json`, `pim.json` y `psm.json`.
CAPAS: dict[str, type[BaseModel]] = {"cim": CIMArtifact, "pim": PIMCompleto, "psm": PSMArtifact}

NS_URI = "http://ucuenca.edu.ec/agenticmda/{capa}"
GENMODEL = "http://www.eclipse.org/emf/2002/GenModel"
_FUENTE = "http://ucuenca.edu.ec/agenticmda"
ANOTACION_TRAZA = f"{_FUENTE}/traza"
ANOTACION_REFERENCIA = f"{_FUENTE}/referencia"
ANOTACION_RESTRICCIONES = f"{_FUENTE}/restricciones"
ANOTACION_VALIDADORES = f"{_FUENTE}/validadores"
ANOTACION_LITERALES = f"{_FUENTE}/literales"
ANOTACION_ALIAS = f"{_FUENTE}/alias"
ENTRADA_DE_MAPA = "java.util.Map$Entry"

# El paquete de cada clase sale del modulo que la declara. La lista de requisitos es el
# primer paso del CIM (ADR-027), de modo que sus clases van en el paquete `cim`.
_PAQUETE_DE_MODULO = {
    "schemas.layers.requisitos": "cim",
    "schemas.layers.aclaraciones": "cim",
    "schemas.layers.cim": "cim",
    "schemas.layers.pim": "pim",
    "schemas.layers.psm": "psm",
}

# Valores anteriores de una enumeracion que se leen como uno de sus literales: los
# nombres de ISO/IEC 25010:2011 que la edicion de 2023 renombro.
ALIAS_DE_LITERALES: dict[type[Enum], dict[str, Enum]] = {CategoriaCalidad: CATEGORIAS_2011}

# (clase, campo) -> (clase destino, atributo que la identifica). Referencias dentro de
# un mismo modelo: el JSON guarda el identificador y el XMI, el objeto.
REFERENCIAS: dict[tuple[str, str], tuple[str, str]] = {
    ("Relacion", "origen"): ("EntidadLogica", "identificador"),
    ("Relacion", "destino"): ("EntidadLogica", "identificador"),
    ("OperacionDominio", "entidad_propietaria"): ("EntidadLogica", "identificador"),
    ("ClaveForanea", "tabla_referenciada"): ("Tabla", "nombre"),
}

# (clase, campo) -> (capa, clase): el identificador de un elemento de otro modelo.
TRAZAS: dict[tuple[str, str], tuple[str, str]] = {
    ("OperacionDominio", "origen_cim"): ("cim", "HistoriaUsuario"),
    ("OperacionDominio", "otras_historias"): ("cim", "HistoriaUsuario"),
    ("Invariante", "origen_cim"): ("cim", "ReglaNegocio"),
    ("Restriccion", "origen_cim"): ("cim", "ReglaNegocio"),
    ("PoliticaPSM", "regla"): ("cim", "ReglaNegocio"),
    ("PoliticaPSM", "operaciones"): ("pim", "OperacionDominio"),
    ("Tabla", "origen_pim"): ("pim", "EntidadLogica"),
    ("RutaAPI", "origen_pim"): ("pim", "OperacionDominio"),
}

# Tipo de Ecore de cada escalar: el primitivo, y el objeto cuando el campo admite None.
_ESCALARES: dict[type, tuple[EDataType, EDataType]] = {
    str: (EString, EString),
    int: (EInt, EIntegerObject),
    bool: (EBoolean, EBooleanObject),
    float: (EDouble, EDoubleObject),
}

# Restricciones de Pydantic que se anotan, con su nombre en la anotacion.
_RESTRICCIONES = {
    "pattern": "pattern",
    "min_length": "minLength",
    "max_length": "maxLength",
    "gt": "minExclusive",
    "ge": "minInclusive",
    "lt": "maxExclusive",
    "le": "maxInclusive",
}


def nombre_de_clase(cls: type) -> str:
    """El nombre de la metaclase: el de la clase de Python, sin el guion bajo de privada."""
    return cls.__name__.lstrip("_")


def nombre_de_literal(miembro: Enum) -> str:
    """El literal de Ecore de un miembro: su valor, o su nombre si el valor no es un identificador valido."""
    valor = str(miembro.value)
    return valor if valor.isidentifier() else miembro.name


def _anotar(elemento: Any, fuente: str, detalles: dict[str, str]) -> None:
    if not detalles:
        return
    anotacion = EAnnotation(fuente)
    for clave, valor in detalles.items():
        anotacion.details[clave] = valor
    elemento.eAnnotations.append(anotacion)


def _documentar(elemento: Any, texto: str | None) -> None:
    if texto:
        _anotar(elemento, GENMODEL, {"documentation": texto})


def _primer_parrafo(cls: type) -> str:
    return inspect.cleandoc(cls.__dict__.get("__doc__") or "").split("\n\n")[0].replace("\n", " ")


def _sin_none(tipo: Any) -> tuple[Any, bool]:
    """`X | None` -> (X, True); cualquier otro tipo -> (tipo, False)."""
    if get_origin(tipo) in (Union, types.UnionType):
        argumentos = [a for a in get_args(tipo) if a is not type(None)]
        if len(argumentos) == 1:
            return argumentos[0], len(argumentos) < len(get_args(tipo))
        raise TypeError(f"Union sin correspondencia en Ecore: {tipo}")
    return tipo, False


def _sin_annotated(tipo: Any) -> tuple[Any, list[Any]]:
    """`Annotated[X, ...]` -> (X, metadatos)."""
    if get_origin(tipo) is Annotated:
        base, *metadatos = get_args(tipo)
        restantes: list[Any] = []
        for m in metadatos:
            # Field(...) dentro de Annotated trae sus restricciones en `metadata`.
            restantes += list(getattr(m, "metadata", None) or [m])
        return base, restantes
    return tipo, []


def _es_modelo(tipo: Any) -> bool:
    return isinstance(tipo, type) and issubclass(tipo, BaseModel)


def _restricciones(metadatos: list[Any], *, de_cadena: bool) -> dict[str, str]:
    detalles: dict[str, str] = {}
    for m in metadatos:
        for atributo, clave in _RESTRICCIONES.items():
            valor = getattr(m, atributo, None)
            if valor is None or (atributo in ("min_length", "max_length") and not de_cadena):
                continue
            detalles[clave] = str(valor)
    return detalles


def _min_y_max(metadatos: list[Any]) -> tuple[int, int]:
    minimo, maximo = 0, -1
    for m in metadatos:
        minimo = getattr(m, "min_length", None) or minimo
        maximo = getattr(m, "max_length", None) or maximo
    return minimo, maximo


def _literal_por_defecto(campo: FieldInfo) -> str | None:
    if campo.default_factory is not None or campo.default in (None, PydanticUndefined):
        return None
    valor = campo.default
    if isinstance(valor, Enum):
        return nombre_de_literal(valor)
    if isinstance(valor, bool):
        return "true" if valor else "false"
    return str(valor)


class _Constructor:
    """Recorre los esquemas desde las clases raiz y arma los tres paquetes."""

    def __init__(self) -> None:
        self.paquetes = {
            capa: EPackage(capa, nsURI=NS_URI.format(capa=capa), nsPrefix=capa) for capa in CAPAS
        }
        self.clases: dict[type, EClass] = {}
        self.enums: dict[type, EEnum] = {}
        self.como_tipo: set[type] = set()
        self.referencias: list[tuple[EReference, str]] = []

    def construir(self) -> dict[str, EPackage]:
        for capa, raiz in CAPAS.items():
            _documentar(self.paquetes[capa], f"Metamodelo de la capa {capa.upper()} (derivado de Pydantic).")
            self.como_tipo.add(raiz)
            self._clase(raiz)
        por_nombre = {nombre_de_clase(c): e for c, e in self.clases.items()}
        for referencia, destino in self.referencias:
            referencia.eType = por_nombre[destino]
        for cls, eclase in self.clases.items():
            eclase.abstract = cls not in self.como_tipo
        return self.paquetes

    def _paquete(self, cls: type) -> EPackage:
        try:
            return self.paquetes[_PAQUETE_DE_MODULO[cls.__module__]]
        except KeyError:
            raise TypeError(f"{cls.__module__}.{cls.__name__} no pertenece a ningun metamodelo") from None

    def _clase(self, cls: type[BaseModel]) -> EClass:
        if cls in self.clases:
            return self.clases[cls]
        eclase = EClass(nombre_de_clase(cls))
        self.clases[cls] = eclase
        self._paquete(cls).eClassifiers.append(eclase)
        _documentar(eclase, _primer_parrafo(cls))

        base = next((b for b in cls.__bases__ if _es_modelo(b) and b is not BaseModel), None)
        heredados: dict[str, FieldInfo] = {}
        if base is not None:
            eclase.eSuperTypes.append(self._clase(base))
            heredados = base.model_fields
        for nombre, campo in cls.model_fields.items():
            if nombre in heredados:
                if campo.annotation != heredados[nombre].annotation:
                    # Ecore no redefine propiedades: un esquema que lo haga no tiene metamodelo.
                    raise TypeError(f"{cls.__name__}.{nombre} redefine el tipo de su base")
                continue
            eclase.eStructuralFeatures.append(self._propiedad(cls, nombre, campo))

        validadores = sorted(
            nombre.lstrip("_")
            for nombre in cls.__pydantic_decorators__.model_validators
            if nombre in cls.__dict__
        )
        _anotar(eclase, ANOTACION_VALIDADORES, {"constraints": " ".join(validadores)} if validadores else {})
        return eclase

    def _enum(self, cls: type[Enum]) -> EEnum:
        if cls in self.enums:
            return self.enums[cls]
        eenum = EEnum(cls.__name__)
        for indice, miembro in enumerate(cls):
            eenum.eLiterals.append(EEnumLiteral(nombre_de_literal(miembro), value=indice))
        self.enums[cls] = eenum
        self._paquete(cls).eClassifiers.append(eenum)
        _documentar(eenum, _primer_parrafo(cls))
        _anotar(
            eenum,
            ANOTACION_LITERALES,
            {nombre_de_literal(m): str(m.value) for m in cls if nombre_de_literal(m) != str(m.value)},
        )
        _anotar(
            eenum,
            ANOTACION_ALIAS,
            {alias: nombre_de_literal(m) for alias, m in ALIAS_DE_LITERALES.get(cls, {}).items()},
        )
        return eenum

    def _dato(self, tipo: Any, nulable: bool) -> EDataType | EEnum:
        if isinstance(tipo, type) and issubclass(tipo, Enum):
            return self._enum(tipo)
        if tipo in _ESCALARES:
            primitivo, objeto = _ESCALARES[tipo]
            return objeto if nulable else primitivo
        raise TypeError(f"Tipo sin correspondencia en Ecore: {tipo}")

    def _propiedad(self, cls: type, nombre: str, campo: FieldInfo) -> EStructuralFeature:
        tipo, nulable = _sin_none(campo.annotation)
        tipo, propios = _sin_annotated(tipo)
        metadatos = [*campo.metadata, *propios]
        opcional = nulable or not campo.is_required()
        clase = nombre_de_clase(cls)
        origen = get_origin(tipo)

        propiedad: EStructuralFeature
        restricciones: dict[str, str] = {}
        if (clase, nombre) in REFERENCIAS:
            destino, clave = REFERENCIAS[(clase, nombre)]
            propiedad = EReference(nombre, lower=0 if opcional else 1, upper=1)
            self.referencias.append((propiedad, destino))
            _anotar(propiedad, ANOTACION_REFERENCIA, {"clave": clave})
        elif origen is list:
            elemento, de_elemento = _sin_annotated(get_args(tipo)[0])
            minimo, maximo = _min_y_max(metadatos)
            if _es_modelo(elemento):
                self.como_tipo.add(elemento)
                propiedad = EReference(
                    nombre, self._clase(elemento), containment=True, lower=minimo, upper=maximo
                )
            else:
                propiedad = EAttribute(nombre, self._dato(elemento, False), lower=minimo, upper=maximo)
                restricciones = _restricciones(de_elemento, de_cadena=elemento is str)
        elif origen is dict:
            propiedad = EReference(
                nombre, self._entrada(cls, nombre, get_args(tipo)), containment=True, lower=0, upper=-1
            )
        elif _es_modelo(tipo):
            self.como_tipo.add(tipo)
            propiedad = EReference(
                nombre, self._clase(tipo), containment=True, lower=0 if opcional else 1, upper=1
            )
        else:
            propiedad = EAttribute(nombre, self._dato(tipo, nulable), lower=0 if opcional else 1, upper=1)
            literal = _literal_por_defecto(campo)
            if literal is not None:
                propiedad.defaultValueLiteral = literal
            restricciones = _restricciones(metadatos, de_cadena=tipo is str)

        _documentar(propiedad, campo.description)
        _anotar(propiedad, ANOTACION_RESTRICCIONES, restricciones)
        if (clase, nombre) in TRAZAS:
            capa, elemento_trazado = TRAZAS[(clase, nombre)]
            _anotar(propiedad, ANOTACION_TRAZA, {"capa": capa, "elemento": elemento_trazado})
        return propiedad

    def _entrada(self, cls: type, campo: str, argumentos: tuple[Any, ...]) -> EClass:
        """La clase de entrada de un mapa `dict[str, V]`, con `key` y `value`."""
        llave, valor = argumentos
        if llave is not str:
            raise TypeError(f"{cls.__name__}.{campo}: solo se admiten mapas con clave de texto")
        paquete = self._paquete(cls)
        nombre = "".join(p.capitalize() for p in campo.split("_")) + "Entrada"
        if any(c.name == nombre for c in paquete.eClassifiers):
            raise TypeError(f"Dos mapas '{campo}' en el paquete {paquete.name}: renombra uno")
        entrada = EClass(nombre)
        entrada.instanceClassName = ENTRADA_DE_MAPA
        entrada.eStructuralFeatures.append(EAttribute("key", EString, lower=1, upper=1))
        if _es_modelo(valor):
            self.como_tipo.add(valor)
            entrada.eStructuralFeatures.append(
                EReference("value", self._clase(valor), containment=True, lower=1, upper=1)
            )
        elif get_origin(valor) is list:
            entrada.eStructuralFeatures.append(
                EAttribute("value", self._dato(get_args(valor)[0], False), lower=0, upper=-1)
            )
        else:
            entrada.eStructuralFeatures.append(EAttribute("value", self._dato(valor, False), lower=1, upper=1))
        paquete.eClassifiers.append(entrada)
        _documentar(entrada, f"Entrada del mapa '{campo}' de {nombre_de_clase(cls)}.")
        self.como_tipo.add(entrada)  # type: ignore[arg-type]
        return entrada


@cache
def metamodelos() -> dict[str, EPackage]:
    """Los tres metamodelos (`cim`, `pim`, `psm`), construidos juntos porque comparten clases, y una sola vez para que los XMI usen siempre los mismos."""
    return _Constructor().construir()


def metamodelo(capa: str) -> EPackage:
    """El metamodelo (`EPackage`) de la capa `cim`, `pim` o `psm`."""
    return metamodelos()[capa]


class URIEnMemoria(URI):
    """Una URI que lee y escribe en memoria: PyEcore sin pasar por el disco."""

    def __init__(self, nombre: str, contenido: bytes = b"") -> None:
        super().__init__(nombre)
        self._contenido = contenido
        self.salida = io.BytesIO()

    def create_instream(self) -> io.BytesIO:
        return io.BytesIO(self._contenido)

    def create_outstream(self) -> io.BytesIO:
        self.salida = io.BytesIO()
        return self.salida

    def close_stream(self) -> None:
        pass


def textos_ecore() -> dict[str, str]:
    """El `.ecore` de cada capa, por nombre de archivo (`pim.ecore`).

    Se guardan juntos para que las referencias del PSM al PIM queden relativas.
    """
    conjunto = ResourceSet()
    uris: dict[str, URIEnMemoria] = {}
    for capa, paquete in metamodelos().items():
        uris[f"{capa}.ecore"] = URIEnMemoria(f"{capa}.ecore")
        conjunto.create_resource(uris[f"{capa}.ecore"]).append(paquete)
    recursos = [conjunto.get_resource(uri) for uri in uris.values()]
    for recurso in recursos:
        recurso.save()
    # Los paquetes son compartidos: se desligan para que el siguiente guardado los ligue.
    for recurso in recursos:
        recurso.remove(recurso.contents[0])
    return {nombre: uri.salida.getvalue().decode("utf-8") for nombre, uri in uris.items()}


def escribir_ecore(directorio: Path) -> list[Path]:
    """Escribe `cim.ecore`, `pim.ecore` y `psm.ecore` en `directorio`."""
    directorio.mkdir(parents=True, exist_ok=True)
    rutas = []
    for nombre, texto in textos_ecore().items():
        ruta = directorio / nombre
        ruta.write_text(texto, encoding="utf-8", newline="\n")
        rutas.append(ruta)
    return rutas
