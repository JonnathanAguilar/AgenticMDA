"""Pruebas de mutacion del contrato: cuanto defecto detecta el Micro-QA (OE1).

El Objetivo 1 promete contratos que *garantizan* la validez estructural de cada
transformacion. Esa garantia se puede medir sin invocar a ningun modelo: se parte
de artefactos validos y coherentes, se les inyecta un defecto conocido cada vez
—una mutacion— y se comprueba si el Micro-QA de su capa lo rechaza. La tasa de
deteccion por capa y por clase de defecto es el resultado, determinista y
reproducible.

Clases de defecto
-----------------
* `estructural`: viola la forma del esquema (campo ausente, tipo o patron erroneo).
* `coherencia`: el artefacto es bien formado pero incoherente consigo mismo o con
  la capa anterior (trazabilidad rota, referencia a algo inexistente).
* `ejecucion`: defectos que en las Fases 6 y 7 atravesaron el Micro-QA y solo
  fallaron con el sistema en marcha; los cierra el ADR-016.
* `semantica`: el artefacto es valido y coherente pero dice algo equivocado sobre el
  negocio. Un contrato estructural **no puede** detectarlos, y se incluyen a
  proposito para medir ese limite en lugar de ocultarlo: su deteccion esperada es
  nula y los mide la Macro-QA o la comparacion con referencias (Fase 9).

Una mutacion que no cambia el artefacto seria un falso «no detectado»; por eso
`aplicar` falla si la mutacion resulta inaplicable a la referencia dada. Una
referencia puede no ofrecer el elemento que una mutacion necesita —un caso sin
colecciones, por ejemplo—: eso no invalida la medicion, se informa aparte como
mutacion no aplicable y queda fuera de las tasas.
"""

from __future__ import annotations

import copy
import json
import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any

from pydantic import BaseModel

from agents.base import validate_candidate
from schemas.layers.cim import CIMArtifact
from schemas.layers.code import CodeArtifact, contexto_code
from schemas.layers.pim import PIMArtifact, contexto_pim
from schemas.layers.psm import (
    EstiloArquitectonico,
    PilaTecnologica,
    PSMArtifact,
    contexto_psm,
)


class ClaseDefecto(str, Enum):
    ESTRUCTURAL = "estructural"
    COHERENCIA = "coherencia"
    EJECUCION = "ejecucion"
    SEMANTICA = "semantica"


class MutacionInaplicable(RuntimeError):
    """La mutacion no altera la referencia: su resultado no significaria nada."""


Artefactos = dict[str, dict[str, Any]]


@dataclass(frozen=True)
class Mutacion:
    identificador: str
    capa: str
    clase: ClaseDefecto
    descripcion: str
    mutar: Callable[[dict[str, Any]], None]

    @property
    def esperada(self) -> bool:
        """Si un contrato estructural deberia detectarla."""
        return self.clase is not ClaseDefecto.SEMANTICA

    def aplicar(self, artefacto: dict[str, Any]) -> dict[str, Any]:
        mutado = copy.deepcopy(artefacto)
        try:
            self.mutar(mutado)
        except (KeyError, IndexError, StopIteration, ValueError) as exc:
            raise MutacionInaplicable(f"{self.identificador}: {exc}") from exc
        if mutado == artefacto:
            raise MutacionInaplicable(f"{self.identificador}: no altera la referencia")
        return mutado


@dataclass(frozen=True)
class ResultadoMutacion:
    identificador: str
    capa: str
    clase: str
    descripcion: str
    esperada: bool
    detectada: bool
    mensaje: str
    aplicable: bool = True


# --------------------------------------------------------------------------
# Esquema y contexto de cada capa
# --------------------------------------------------------------------------

ESQUEMAS: dict[str, type[BaseModel]] = {
    "CIM": CIMArtifact,
    "PIM": PIMArtifact,
    "PSM": PSMArtifact,
    "CODE": CodeArtifact,
}


def contexto_de(capa: str, refs: Artefactos) -> dict[str, Any] | None:
    """El mismo contexto que el grafo entrega al Micro-QA de cada capa."""
    if capa == "PIM":
        return contexto_pim(refs["cim"])
    if capa == "PSM":
        return contexto_psm(
            refs["pim"], PilaTecnologica.FASTAPI_POSTGRESQL, EstiloArquitectonico.POR_CAPAS,
            # R4: la conformidad con la derivacion solo vale para un PSM derivado del PIM; las
            # referencias de tests/fixtures estan escritas a mano.
            derivacion=None if refs.get("psm_a_mano") else {
                "no_funcionales": (refs.get("cim") or {}).get("requisitos_no_funcionales"),
            },
        )
    if capa == "CODE":
        return contexto_code(refs["psm"], refs["pim"])
    return None


def validar(capa: str, artefacto: dict[str, Any], refs: Artefactos) -> str | None:
    """None si el Micro-QA acepta; si no, su retroalimentacion."""
    _, error = validate_candidate(ESQUEMAS[capa], artefacto, contexto_de(capa, refs))
    if error is None and capa == "CIM" and refs.get("requisitos") and refs.get("verificar_semantica"):
        # ADR-061: la revision semantica del CIM, como en el grafo (llama al modelo de la capa).
        from services.verificacion_cim import verificar_cim

        error, _ = verificar_cim(artefacto, refs["requisitos"])
    return error


# --------------------------------------------------------------------------
# Ayudas para escribir mutaciones legibles
# --------------------------------------------------------------------------


def _columna(psm: dict[str, Any], condicion: Callable[[dict[str, Any]], bool]) -> dict[str, Any]:
    return next(c for t in psm["tablas"] for c in t["columnas"] if condicion(c))


def _tabla_con_pk_generable(psm: dict[str, Any]) -> dict[str, Any]:
    """Tabla cuya clave primaria la genera la base: una sola columna que no es ajena.

    Es la que la regla de la clave generable protege, sea SERIAL o UUID. Buscarla por
    su forma y no por un tipo concreto permite que las mismas mutaciones corran sobre
    cualquier referencia (Fase 8b).
    """
    for tabla in psm["tablas"]:
        primarias = [c for c in tabla["columnas"] if c["clave_primaria"]]
        ajenas = {clave["columna"] for clave in tabla.get("claves_foraneas", [])}
        if len(primarias) == 1 and primarias[0]["nombre"] not in ajenas:
            return tabla
    raise ValueError("ninguna tabla tiene una clave primaria de una sola columna propia")


def _modulo(code: dict[str, Any], carpeta: str, contiene: str = "") -> dict[str, Any]:
    """Primer modulo real de una carpeta (no su `__init__`) que contenga un texto."""
    return next(
        a for a in code["archivos"]
        if a["ruta"].startswith(carpeta)
        and not a["ruta"].endswith("__init__.py")
        and contiene in a["contenido"]
    )


def _reemplazar(archivo: dict[str, Any], patron: str, nuevo: str) -> None:
    """Sustituye la primera coincidencia de una expresion regular, o falla."""
    contenido, n = re.subn(patron, nuevo, archivo["contenido"], count=1, flags=re.MULTILINE)
    if n == 0:
        raise ValueError(f"'{patron}' no aparece en {archivo['ruta']}")
    archivo["contenido"] = contenido


# Cabecera de la funcion de servicio, aunque su firma ocupe varias lineas.
_CABECERA = r"^def \w+\([\s\S]*?\) -> dict:\n"


def _entrada_lista(pim: dict[str, Any]) -> dict[str, Any]:
    """Una entrada de tipo coleccion; si la referencia no tiene, convierte una.

    Las mutaciones tienen que ser aplicables a cualquier referencia: un caso sin
    colecciones no puede dejar sin medir la regla que las gobierna.
    """
    entradas = [e for o in pim["operaciones"] for e in o["entradas"]]
    if not entradas:
        raise ValueError("ninguna operacion declara entradas")
    lista = next((e for e in entradas if e["tipo_logico"] == "lista"), None)
    if lista is not None:
        return lista
    entradas[0]["tipo_logico"] = "lista"
    entradas[0]["tipo_elemento"] = pim["entidades"][0]["identificador"]
    return entradas[0]


def _pk(tabla: dict[str, Any]) -> dict[str, Any]:
    return next(c for c in tabla["columnas"] if c["clave_primaria"])


def _calculado_sin_declarar(psm: dict[str, Any]) -> None:
    """Anade a una ruta un campo de salida calculado que nadie declara.

    Es el defecto de la Fase 6 (hallazgo 3): un campo sin procedencia, que antes se
    tipaba como texto en silencio y hacia fallar la respuesta en ejecucion. Se anade
    un nombre inventado en lugar de borrar una declaracion existente, porque el campo
    declarado puede ser ademas una columna, y entonces quitar la declaracion no seria
    un defecto: el contrato haria bien en aceptarlo.
    """
    psm["rutas"][0]["esquema_salida"].append("total_calculado_sin_declarar")


# --------------------------------------------------------------------------
# Catalogo
# --------------------------------------------------------------------------

E, C, X, S = (
    ClaseDefecto.ESTRUCTURAL,
    ClaseDefecto.COHERENCIA,
    ClaseDefecto.EJECUCION,
    ClaseDefecto.SEMANTICA,
)


def _catalogo() -> list[Mutacion]:
    m: list[Mutacion] = []

    def mut(identificador: str, capa: str, clase: ClaseDefecto, descripcion: str):
        def registrar(funcion: Callable[[dict[str, Any]], None]) -> Callable:
            m.append(Mutacion(identificador, capa, clase, descripcion, funcion))
            return funcion
        return registrar

    # ---------------------------------------------------------------- CIM
    @mut("CIM-E01", "CIM", E, "Falta el campo obligatorio 'resumen'")
    def _(a): del a["resumen"]

    @mut("CIM-E02", "CIM", E, "Glosario vacio")
    def _(a): a["glosario"] = []

    @mut("CIM-E03", "CIM", E, "Identificador de termino fuera de snake_case")
    def _(a): a["glosario"][0]["identificador"] = "Factura Emitida"

    @mut("CIM-E04", "CIM", E, "Historia con identificador mal formado")
    def _(a): a["historias_usuario"][0]["identificador"] = "HU-1"

    @mut("CIM-E05", "CIM", E, "Regla con tipo fuera de la enumeracion")
    def _(a): a["reglas_negocio"][0]["tipo"] = "sugerencia"

    @mut("CIM-C01", "CIM", C, "Historia atribuida a un actor inexistente")
    def _(a): a["historias_usuario"][0]["actor"] = "actor_fantasma"

    @mut("CIM-C02", "CIM", C, "Regla que cita un termino ausente del glosario")
    def _(a): a["reglas_negocio"][0]["terminos_glosario"] = ["termino_fantasma"]

    @mut("CIM-C03", "CIM", C, "Dos historias con el mismo identificador")
    def _(a): a["historias_usuario"][1]["identificador"] = a["historias_usuario"][0]["identificador"]

    @mut("CIM-C04", "CIM", C, "Actor que ninguna historia usa")
    def _(a):
        a["actores"].append(
            {
                "identificador": "actor_sobrante",
                "nombre": "Actor sobrante",
                "descripcion": "Rol declarado que no aparece en ninguna historia.",
                "responsabilidades": ["Ninguna"],
            }
        )

    @mut("CIM-S01", "CIM", S, "Necesidades de dos historias intercambiadas")
    def _(a):
        h = a["historias_usuario"]
        h[0]["necesidad"], h[1]["necesidad"] = h[1]["necesidad"], h[0]["necesidad"]

    @mut("CIM-S02", "CIM", S, "Regla de negocio con el tipo equivocado")
    def _(a):
        regla = a["reglas_negocio"][0]
        regla["tipo"] = "calculo" if regla["tipo"] != "calculo" else "restriccion"

    # ---------------------------------------------------------------- PIM
    @mut("PIM-E01", "PIM", E, "Atributo con un tipo SQL en lugar de un tipo logico")
    def _(a): a["entidades"][0]["atributos"][0]["tipo_logico"] = "VARCHAR"

    @mut("PIM-E02", "PIM", E, "Cardinalidad fuera de la enumeracion")
    def _(a): a["relaciones"][0]["cardinalidad"] = "varios"

    @mut("PIM-E03", "PIM", E, "Sin relaciones")
    def _(a): a["relaciones"] = []

    @mut("PIM-E04", "PIM", E, "Enumeracion sin valores admitidos")
    def _(a):
        atributo = a["entidades"][0]["atributos"][0]
        atributo["tipo_logico"], atributo["valores_admitidos"] = "enumeracion", []

    @mut("PIM-E05", "PIM", E, "Atributo duplicado en una entidad")
    def _(a):
        atributos = a["entidades"][0]["atributos"]
        atributos.append(copy.deepcopy(atributos[0]))

    @mut("PIM-C01", "PIM", C, "Entidad renombrada respecto del glosario (plural)")
    def _(a):
        viejo = a["entidades"][0]["identificador"]
        nuevo = f"{viejo}s"
        a["entidades"][0]["identificador"] = nuevo
        for r in a["relaciones"]:
            r["origen"] = nuevo if r["origen"] == viejo else r["origen"]
            r["destino"] = nuevo if r["destino"] == viejo else r["destino"]
        for o in a["operaciones"]:
            if o["entidad_propietaria"] == viejo:
                o["entidad_propietaria"] = nuevo

    @mut("PIM-C02", "PIM", C, "Operacion con un origen_cim inexistente")
    def _(a): a["operaciones"][0]["origen_cim"] = "HU-99"

    @mut("PIM-C03", "PIM", C, "Historia del CIM sin ninguna operacion")
    def _(a):
        perdida = a["operaciones"][-1]["origen_cim"]
        a["operaciones"] = [o for o in a["operaciones"] if o["origen_cim"] != perdida]

    @mut("PIM-C04", "PIM", C, "Relacion hacia una entidad inexistente")
    def _(a): a["relaciones"][0]["destino"] = "entidad_fantasma"

    @mut("PIM-C05", "PIM", C, "Identificador natural que cita un atributo inexistente")
    def _(a): a["entidades"][0]["identificador_natural"] = ["atributo_fantasma"]

    @mut("PIM-X01", "PIM", X, "Entrada de tipo lista sin tipo de elemento")
    def _(a): _entrada_lista(a)["tipo_elemento"] = None

    @mut("PIM-X02", "PIM", X, "Lista de una entidad inexistente")
    def _(a): _entrada_lista(a)["tipo_elemento"] = "entidad_fantasma"

    @mut("PIM-X03", "PIM", X, "Atributo persistente de tipo lista")
    def _(a): a["entidades"][0]["atributos"][0].update(tipo_logico="lista")

    @mut("PIM-S01", "PIM", S, "Coleccion declarada como una sola referencia (Fase 6)")
    def _(a):
        # Solo tiene sentido si la referencia declara una coleccion de verdad: en un
        # caso sin colecciones la mutacion se informa como no aplicable.
        entrada = next(
            e for o in a["operaciones"] for e in o["entradas"] if e["tipo_logico"] == "lista"
        )
        entrada["tipo_logico"], entrada["tipo_elemento"] = "referencia", None

    # Desde C7 el Micro-QA del PIM exige que un listado y solo un listado devuelva una
    # coleccion (F04): este defecto paso de semantico a uno de coherencia.
    @mut("PIM-S02b", "PIM", C, "Operacion de listado declarada como de un solo elemento")
    def _(a):
        operacion = next(
            (o for o in a["operaciones"] if o.get("salida_es_coleccion")), a["operaciones"][0]
        )
        operacion["salida_es_coleccion"] = not operacion.get("salida_es_coleccion", False)

    @mut("PIM-S02", "PIM", S, "Cardinalidad invertida en una relacion")
    def _(a):
        r = a["relaciones"][0]
        inversa = {
            "uno_a_muchos": "muchos_a_uno",
            "muchos_a_uno": "uno_a_muchos",
            "uno_a_uno": "muchos_a_muchos",
            "muchos_a_muchos": "uno_a_uno",
        }
        r["cardinalidad"] = inversa[r["cardinalidad"]]

    @mut("PIM-S03", "PIM", S, "Dinero tipado como texto")
    def _(a):
        atributo = next(
            at for e in a["entidades"] for at in e["atributos"] if at["tipo_logico"] == "decimal"
        )
        atributo["tipo_logico"] = "texto"

    # ---------------------------------------------------------------- PSM
    @mut("PSM-E01", "PSM", E, "VARCHAR sin longitud")
    def _(a): _columna(a, lambda c: c["tipo_sql"] == "VARCHAR")["longitud"] = None

    @mut("PSM-E02", "PSM", E, "NUMERIC sin precision")
    def _(a): _columna(a, lambda c: c["tipo_sql"] == "NUMERIC")["precision"] = None

    @mut("PSM-E03", "PSM", E, "Tipo SQL fuera de la enumeracion")
    def _(a): _columna(a, lambda c: c["tipo_sql"] == "NUMERIC")["tipo_sql"] = "MONEY"

    @mut("PSM-E04", "PSM", E, "Ruta con mayusculas y sin barra inicial")
    def _(a): a["rutas"][0]["ruta"] = "Sales"

    @mut("PSM-E05", "PSM", E, "Codigo de exito fuera del rango 2xx")
    def _(a): a["rutas"][0]["codigo_exito"] = 500

    @mut("PSM-C01", "PSM", C, "Clave foranea hacia una tabla inexistente")
    def _(a):
        next(fk for t in a["tablas"] for fk in t["claves_foraneas"])["tabla_referenciada"] = "tabla_fantasma"

    @mut("PSM-C02", "PSM", C, "Clave foranea hacia una columna inexistente")
    def _(a):
        next(fk for t in a["tablas"] for fk in t["claves_foraneas"])["columna_referenciada"] = "columna_fantasma"

    @mut("PSM-C03", "PSM", C, "Tabla sin clave primaria")
    def _(a):
        for c in a["tablas"][0]["columnas"]:
            c["clave_primaria"] = False

    @mut("PSM-C04", "PSM", C, "Entidad del PIM sin tabla")
    def _(a):
        entidad = a["tablas"][-1]["origen_pim"]
        a["tablas"] = [t for t in a["tablas"] if t["origen_pim"] != entidad]
        nombres = {t["nombre"] for t in a["tablas"]}
        for t in a["tablas"]:
            t["claves_foraneas"] = [
                fk for fk in t["claves_foraneas"] if fk["tabla_referenciada"] in nombres
            ]

    @mut("PSM-C05", "PSM", C, "Operacion del PIM sin ruta")
    def _(a):
        perdida = a["rutas"][-1]["origen_pim"]
        a["rutas"] = [r for r in a["rutas"] if r["origen_pim"] != perdida]

    @mut("PSM-C06", "PSM", C, "Ruta que expone una operacion inexistente")
    def _(a): a["rutas"][0]["origen_pim"] = "OP-99"

    @mut("PSM-C07", "PSM", C, "Pila distinta de la solicitada")
    def _(a): a["pila"] = "express_postgresql"

    @mut("PSM-X01", "PSM", X, "Valor por defecto como SQL libre: 'owner' (Fase 7)")
    def _(a):
        _columna(a, lambda c: c["tipo_sql"] in ("VARCHAR", "TEXT"))[
            "valor_por_defecto"
        ] = {"clase": "funcion", "valor": "owner"}

    @mut("PSM-X02", "PSM", X, "Literal por defecto que no es del tipo de la columna")
    def _(a):
        _columna(a, lambda c: c["tipo_sql"] in ("INTEGER", "BIGINT", "NUMERIC"))[
            "valor_por_defecto"
        ] = {"clase": "literal", "valor": "cero"}

    @mut("PSM-X03", "PSM", X, "Clave primaria BIGINT que nadie genera (Fase 6)")
    def _(a):
        pk = _pk(_tabla_con_pk_generable(a))
        pk["tipo_sql"], pk["valor_por_defecto"] = "BIGINT", None

    @mut("PSM-X04", "PSM", X, "Campo de salida calculado sin tipo declarado (Fase 6)")
    def _(a): _calculado_sin_declarar(a)

    @mut("PSM-X05", "PSM", X, "Campo de entrada que no es entrada de la operacion")
    def _(a): a["rutas"][0]["esquema_entrada"].append("campo_fantasma")

    @mut("PSM-X06", "PSM", X, "Columna SERIAL con valor por defecto")
    def _(a):
        pk = _pk(_tabla_con_pk_generable(a))
        pk["tipo_sql"] = "SERIAL"
        pk["valor_por_defecto"] = {"clase": "literal", "valor": "1"}

    @mut("PSM-S01", "PSM", S, "Importe monetario como INTEGER")
    def _(a):
        columna = _columna(a, lambda c: c["tipo_sql"] == "NUMERIC")
        columna["tipo_sql"], columna["precision"] = "INTEGER", None
        columna["valor_por_defecto"] = None

    @mut("PSM-S02", "PSM", S, "Borrado en cascada donde el negocio pide conservar")
    def _(a):
        fk = next(fk for t in a["tablas"] for fk in t["claves_foraneas"])
        fk["al_borrar"] = "CASCADE" if fk["al_borrar"] != "CASCADE" else "SET NULL"

    @mut("PSM-S03", "PSM", S, "Verbo HTTP equivocado para la operacion")
    def _(a):
        ruta = a["rutas"][0]
        ruta["metodo"] = "GET" if ruta["metodo"] != "GET" else "POST"

    # ---------------------------------------------------------------- CODE
    @mut("CODE-E01", "CODE", E, "Modulo de servicio con un error de sintaxis")
    def _(a): _reemplazar(_modulo(a, "app/services/", "def "), r"^def ", "def (")

    @mut("CODE-E02", "CODE", E, "Import de un modulo interno inexistente")
    def _(a):
        archivo = _modulo(a, "app/services/")
        archivo["contenido"] = "from app.fantasma import nada\n" + archivo["contenido"]

    @mut("CODE-E03", "CODE", E, "Archivo que escapa del directorio del proyecto")
    def _(a): a["archivos"][0]["ruta"] = "../fuera.py"

    @mut("CODE-C01", "CODE", C, "Firma de la operacion sin su parametro de sesion")
    def _(a): _reemplazar(_modulo(a, "app/services/", "session: Session"), r"session: Session,\s*", "")

    @mut("CODE-C02", "CODE", C, "Falta el modulo de servicio de una operacion")
    def _(a):
        ruta = _modulo(a, "app/services/", "def ")["ruta"]
        a["archivos"] = [x for x in a["archivos"] if x["ruta"] != ruta]

    @mut("CODE-C03", "CODE", C, "Falta la clase de modelo de una tabla")
    def _(a): _reemplazar(_modulo(a, "app/models/", "class "), r"^class \w+\(", "class ClaseRenombrada(")

    @mut("CODE-C04", "CODE", C, "Ruta del PSM sin endpoint que la exponga")
    def _(a): _reemplazar(_modulo(a, "app/routers/", "@router."), r'^    "/', '    "/otra/')

    @mut("CODE-C05", "CODE", C, "Cuerpo que devuelve un diccionario literal sin los campos de su salida")
    def _(a):
        archivo = _modulo(a, "app/services/", "def ")
        _reemplazar(archivo, _CABECERA, lambda c: c.group(0) + "    return {}\n")

    # Hasta R2-F1 esta mutacion devolvia `{}` y era semantica. El contrato de salida
    # (regla 3b del Micro-QA del CODE) detecta ahora un diccionario LITERAL
    # incompleto —es CODE-C05—; la salida temprana sin efecto sigue siendo un
    # limite cuando el resultado no es un literal, que es lo que mide ahora.
    @mut("CODE-S01", "CODE", S, "Cuerpo que devuelve un diccionario vacio (no literal) antes de hacer nada")
    def _(a):
        archivo = _modulo(a, "app/services/", "def ")
        _reemplazar(archivo, _CABECERA, lambda c: c.group(0) + "    return dict()\n")

    @mut("CODE-S02", "CODE", S, "Cuerpo que no persiste el cambio (sin commit)")
    def _(a): _reemplazar(_modulo(a, "app/services/", "session.commit()"), r"session\.commit\(\)", "pass")

    return m


CATALOGO: list[Mutacion] = _catalogo()


# --------------------------------------------------------------------------
# Evaluacion
# --------------------------------------------------------------------------


def _clave(capa: str) -> str:
    return capa.lower()


def verificar_referencias(refs: Artefactos) -> None:
    """Las referencias deben ser validas: si no, ninguna deteccion significa nada."""
    for capa in ESQUEMAS:
        error = validar(capa, refs[_clave(capa)], refs)
        if error:
            raise ValueError(f"La referencia {capa} no pasa su propio Micro-QA:\n{error}")


def evaluar(
    refs: Artefactos, catalogo: list[Mutacion] | None = None
) -> list[ResultadoMutacion]:
    """Aplica cada mutacion a su capa y registra si el Micro-QA la rechaza."""
    verificar_referencias(refs)
    resultados = []
    for mutacion in catalogo or CATALOGO:
        try:
            mutado = mutacion.aplicar(refs[_clave(mutacion.capa)])
        except MutacionInaplicable as exc:
            # La referencia no ofrece el elemento que esta mutacion necesita. No es un
            # fallo de la medicion: queda registrada y fuera de las tasas.
            resultados.append(
                ResultadoMutacion(
                    identificador=mutacion.identificador,
                    capa=mutacion.capa,
                    clase=mutacion.clase.value,
                    descripcion=mutacion.descripcion,
                    esperada=mutacion.esperada,
                    detectada=False,
                    mensaje=str(exc),
                    aplicable=False,
                )
            )
            continue
        error = validar(mutacion.capa, mutado, refs)
        resultados.append(
            ResultadoMutacion(
                identificador=mutacion.identificador,
                capa=mutacion.capa,
                clase=mutacion.clase.value,
                descripcion=mutacion.descripcion,
                esperada=mutacion.esperada,
                detectada=error is not None,
                mensaje=(error or "").splitlines()[1].strip() if error and len(error.splitlines()) > 1 else (error or ""),
            )
        )
    return resultados


def resumir(resultados: list[ResultadoMutacion]) -> dict[str, Any]:
    """Tasa de deteccion por capa y clase, y los falsos negativos del contrato.

    Un falso negativo es una mutacion que el contrato deberia detectar y no detecto:
    es un hueco del contrato. Las semanticas no detectadas no lo son: son el limite
    declarado de un contrato estructural.
    """
    aplicables = [r for r in resultados if r.aplicable]
    celdas: dict[tuple[str, str], list[bool]] = defaultdict(list)
    for r in aplicables:
        celdas[(r.capa, r.clase)].append(r.detectada)

    por_celda = [
        {
            "capa": capa,
            "clase": clase,
            "mutaciones": len(valores),
            "detectadas": sum(valores),
            "tasa": round(sum(valores) / len(valores), 4),
        }
        for (capa, clase), valores in sorted(celdas.items())
    ]
    esperadas = [r for r in aplicables if r.esperada]
    semanticas = [r for r in aplicables if not r.esperada]
    return {
        "total": len(resultados),
        "no_aplicables": [r.identificador for r in resultados if not r.aplicable],
        "esperadas": {
            "mutaciones": len(esperadas),
            "detectadas": sum(r.detectada for r in esperadas),
            "tasa": round(sum(r.detectada for r in esperadas) / len(esperadas), 4)
            if esperadas else None,
        },
        "semanticas": {
            "mutaciones": len(semanticas),
            "detectadas": sum(r.detectada for r in semanticas),
        },
        "falsos_negativos": [r.identificador for r in esperadas if not r.detectada],
        "por_capa_y_clase": por_celda,
    }


def referencias_de_prueba() -> Artefactos:
    """Las referencias de `tests/fixtures`: coherentes entre si por construccion."""
    from tests.fixtures.artefactos import cim_valido, code_valido, pim_valido, psm_valido

    return {
        "cim": cim_valido(), "pim": pim_valido(), "psm": psm_valido(), "code": code_valido(),
        "psm_a_mano": True,
    }


def a_json(resultados: list[ResultadoMutacion]) -> str:
    return json.dumps(
        {"resumen": resumir(resultados), "mutaciones": [asdict(r) for r in resultados]},
        ensure_ascii=False,
        indent=2,
    )
