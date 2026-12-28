"""Filtros y mapeos de tipos del motor Model-to-Text.

Todo lo que traduce un tipo del PSM a SQLAlchemy, a Python o a DDL vive aqui y solo aqui, porque lo
usan varias plantillas y deben coincidir.
"""

from __future__ import annotations

import re

from schemas.layers.pim import TIPOS_ESCALARES, TipoLogico, texto_condicion
from schemas.layers.psm import ClaseDefecto, TipoSQL

# --------------------------------------------------------------------------
# Nombres
# --------------------------------------------------------------------------


def a_pascal(identificador: str) -> str:
    """Convierte snake_case en PascalCase.

    Se aplica a `tabla.origen_pim` (el identificador de la entidad), no a `tabla.nombre`.
    """
    return "".join(parte.capitalize() for parte in identificador.split("_") if parte)


def mapa_de_modelos(psm: dict) -> dict[str, dict[str, str]]:
    """Modulo y clase del ORM de cada tabla: `nombre de tabla -> {modulo, clase}`."""
    por_entidad: dict[str, list[dict]] = {}
    for tabla in psm.get("tablas", []):
        por_entidad.setdefault(tabla["origen_pim"], []).append(tabla)

    mapa: dict[str, dict[str, str]] = {}
    for entidad, tablas in por_entidad.items():
        for indice, tabla in enumerate(tablas):
            base = entidad if indice == 0 else tabla["nombre"]
            mapa[tabla["nombre"]] = {"modulo": base, "clase": a_pascal(base)}
    return mapa


# --------------------------------------------------------------------------
# Saneado del texto libre
#
# Los artefactos traen descripciones, precondiciones y resumenes en espanol
# redactados por el modelo, y las plantillas los colocan en docstrings y
# comentarios. Interpolarlos en crudo es un error: un texto que contenga `"""`, una
# comilla final o un salto de linea produce un archivo que no compila. Se detecto en
# una ejecucion real, y el fallo es peor de lo que parece porque lo comete la
# plantilla y no el modelo, de modo que el bucle de autocorreccion no puede
# repararlo.
#
# El saneado descarta caracteres en lugar de escaparlos. Perder una comilla en un
# comentario no tiene consecuencias; emitir codigo que no compila, si.
# --------------------------------------------------------------------------


def una_linea(texto: str) -> str:
    """Colapsa un texto libre en una sola linea sin espacios redundantes."""
    return " ".join(str(texto).split())


def texto_comentario(texto: str) -> str:
    """Texto seguro para un comentario de una linea."""
    return una_linea(texto)


def texto_docstring(texto: str) -> str:
    """Texto seguro para incrustar dentro de un docstring con triples comillas."""
    # Se eliminan los caracteres peligrosos ANTES de colapsar los espacios, para que
    # su desaparicion no deje espacios dobles en el texto resultante.
    limpio = una_linea(str(texto).replace("\\", "").replace('"""', "'''"))
    # Una comilla doble final cerraria el docstring antes de tiempo.
    return limpio.rstrip('"').strip() or "sin descripcion"


# --------------------------------------------------------------------------
# Tipos: PSM -> SQLAlchemy
# --------------------------------------------------------------------------

# Tipos que requieren importarse del dialecto de PostgreSQL y no del nucleo.
_TIPOS_DIALECTO = {TipoSQL.UUID, TipoSQL.JSONB}

_SQLALCHEMY: dict[TipoSQL, str] = {
    TipoSQL.TEXT: "Text",
    TipoSQL.VARCHAR: "String",
    TipoSQL.INTEGER: "Integer",
    TipoSQL.BIGINT: "BigInteger",
    # SERIAL no es un tipo de SQLAlchemy: es un Integer con autoincremento, que el
    # ORM deduce de la clave primaria.
    TipoSQL.SERIAL: "Integer",
    TipoSQL.NUMERIC: "Numeric",
    TipoSQL.BOOLEAN: "Boolean",
    TipoSQL.DATE: "Date",
    TipoSQL.TIMESTAMP: "DateTime",
    TipoSQL.UUID: "UUID",
    TipoSQL.JSONB: "JSONB",
}


def tipo_sqlalchemy(columna: dict) -> str:
    """Expresion del tipo SQLAlchemy de una columna, con sus parametros."""
    tipo = TipoSQL(columna["tipo_sql"])
    base = _SQLALCHEMY[tipo]

    if tipo is TipoSQL.VARCHAR:
        return f"String({columna['longitud']})"
    if tipo is TipoSQL.NUMERIC:
        precision = str(columna.get("precision") or "12,2")
        partes = [p.strip() for p in precision.split(",")]
        if len(partes) == 2 and all(p.isdigit() for p in partes):
            return f"Numeric({partes[0]}, {partes[1]})"
        return "Numeric(12, 2)"
    if tipo is TipoSQL.UUID:
        return "UUID(as_uuid=True)"
    return base


def importes_sqlalchemy(tablas: list[dict]) -> dict[str, list[str]]:
    """Agrupa los tipos que hay que importar (nucleo y dialecto), para no dejar imports sin usar."""
    nucleo: set[str] = set()
    dialecto: set[str] = set()
    for tabla in tablas:
        for columna in tabla.get("columnas", []):
            tipo = TipoSQL(columna["tipo_sql"])
            destino = dialecto if tipo in _TIPOS_DIALECTO else nucleo
            destino.add(_SQLALCHEMY[tipo])
    return {"nucleo": sorted(nucleo), "dialecto": sorted(dialecto)}


# --------------------------------------------------------------------------
# Tipos: PSM -> Python  y  PIM -> Python
# --------------------------------------------------------------------------

_PYTHON_DESDE_SQL: dict[TipoSQL, str] = {
    TipoSQL.TEXT: "str",
    TipoSQL.VARCHAR: "str",
    TipoSQL.INTEGER: "int",
    TipoSQL.BIGINT: "int",
    TipoSQL.SERIAL: "int",
    TipoSQL.NUMERIC: "Decimal",
    TipoSQL.BOOLEAN: "bool",
    TipoSQL.DATE: "date",
    TipoSQL.TIMESTAMP: "datetime",
    TipoSQL.UUID: "UUID",
    TipoSQL.JSONB: "dict",
}

_PYTHON_DESDE_LOGICO: dict[TipoLogico, str] = {
    TipoLogico.TEXTO: "str",
    TipoLogico.ENTERO: "int",
    TipoLogico.DECIMAL: "Decimal",
    TipoLogico.BOOLEANO: "bool",
    TipoLogico.FECHA: "date",
    TipoLogico.FECHA_HORA: "datetime",
    # Un texto AAAA-MM validado por la API generada (`app/core/tipos.py`, M2).
    TipoLogico.MES: "Mes",
    # Una enumeracion del PIM viaja como texto: generar una clase Enum por atributo
    # multiplicaría los archivos sin que ninguna regla del PSM lo respalde.
    TipoLogico.ENUMERACION: "str",
    # Una referencia se resuelve como la clave ajena que el PSM ya declaro.
    TipoLogico.REFERENCIA: "int",
}


def tipo_python_sql(tipo_sql: str) -> str:
    """Anotacion de Python equivalente a un tipo de columna del PSM."""
    return _PYTHON_DESDE_SQL[TipoSQL(tipo_sql)]


def tipo_python_logico(tipo_logico: str) -> str:
    """Anotacion de Python equivalente a un tipo logico escalar del PIM."""
    return _PYTHON_DESDE_LOGICO[TipoLogico(tipo_logico)]


def anotacion_parametro(parametro: dict) -> str:
    """Anotacion de Python de una entrada de operacion, incluidas las listas (`list[int]`, o `list[dict]` si son de una entidad)."""
    if parametro["tipo_logico"] != TipoLogico.LISTA.value:
        return tipo_python_logico(parametro["tipo_logico"])
    elemento = parametro.get("tipo_elemento") or ""
    if elemento in TIPOS_ESCALARES:
        return f"list[{tipo_python_logico(elemento)}]"
    return "list[dict]"


def importes_python(anotaciones: list[str]) -> list[str]:
    """Lineas de import necesarias para un conjunto de anotaciones de Python."""
    # Se buscan los nombres dentro de cada anotacion y no la anotacion entera, para
    # que `list[Decimal]` tambien importe Decimal.
    usadas = {nombre for a in anotaciones for nombre in re.findall(r"[A-Za-z_]+", a)}
    lineas: list[str] = []
    fecha = sorted({n for n in ("date", "datetime") if n in usadas})
    if fecha:
        lineas.append(f"from datetime import {', '.join(fecha)}")
    if "Decimal" in usadas:
        lineas.append("from decimal import Decimal")
    if "UUID" in usadas:
        lineas.append("from uuid import UUID")
    if "Mes" in usadas:
        lineas.append("from app.core.tipos import Mes")
    return lineas


# --------------------------------------------------------------------------
# DDL
# --------------------------------------------------------------------------


def defecto_sql(columna: dict) -> str:
    """Expresion SQL del valor por defecto de una columna, ya escapada.

    La sintaxis la decide este filtro y no el modelo.
    """
    defecto = columna["valor_por_defecto"]
    if defecto["clase"] == ClaseDefecto.FUNCION.value:
        return defecto["valor"]
    if defecto["clase"] == ClaseDefecto.SECUENCIA.value:
        return f"nextval('{defecto['valor']}')"
    tipo = TipoSQL(columna["tipo_sql"])
    if tipo in (TipoSQL.INTEGER, TipoSQL.BIGINT, TipoSQL.NUMERIC):
        return defecto["valor"]
    if tipo is TipoSQL.BOOLEAN:
        return defecto["valor"].upper()
    return "'" + defecto["valor"].replace("'", "''") + "'"


def tipo_ddl(columna: dict) -> str:
    """Tipo de PostgreSQL tal como debe escribirse en una sentencia DDL."""
    tipo = TipoSQL(columna["tipo_sql"])
    if tipo is TipoSQL.VARCHAR:
        return f"VARCHAR({columna['longitud']})"
    if tipo is TipoSQL.NUMERIC:
        return f"NUMERIC({columna.get('precision') or '12,2'})"
    return tipo.value


def firma_operacion(operacion: dict, estilo: str | None = None) -> str:
    """Firma de la funcion de servicio de una operacion.

    La construye el motor y no el modelo, para que el Micro-QA compare con ella la funcion
    entregada.
    """
    from services.disposicion import disposicion_de

    disposicion = disposicion_de(estilo)
    parametros = [f"{disposicion.parametro_datos}: {disposicion.anotacion_datos}"]
    for entrada in entradas_ordenadas(operacion):
        anotacion = anotacion_parametro(entrada)
        if entrada.get("obligatorio", True):
            parametros.append(f"{entrada['nombre']}: {anotacion}")
        else:
            parametros.append(f"{entrada['nombre']}: {anotacion} | None = None")
    retorno = "list[dict]" if operacion.get("salida_es_coleccion") else "dict"
    return f"def {operacion['nombre']}({', '.join(parametros)}) -> {retorno}:"


def entradas_ordenadas(operacion: dict) -> list[dict]:
    """Entradas con las obligatorias primero, conservando el orden en cada grupo (Python no admite un parametro obligatorio despues de uno con valor por defecto)."""
    entradas = operacion.get("entradas", [])
    return [e for e in entradas if e.get("obligatorio", True)] + [
        e for e in entradas if not e.get("obligatorio", True)
    ]


def envia_por_query(ruta: dict, operacion: dict) -> bool:
    """Si la ruta recibe sus entradas por query string y no en el cuerpo (un GET no lleva cuerpo; las listas son la excepcion)."""
    if ruta.get("metodo") != "GET" or not ruta.get("esquema_entrada"):
        return False
    listas = {
        e["nombre"] for e in operacion.get("entradas", []) if e.get("tipo_logico") == "lista"
    }
    return not any(campo in listas for campo in ruta.get("esquema_entrada", []))


def nombres_parametros(operacion: dict, estilo: str | None = None) -> list[str]:
    """Parametros que la funcion de servicio debe declarar, en el mismo orden que `firma_operacion`."""
    from services.disposicion import disposicion_de

    primero = disposicion_de(estilo).parametro_datos
    return [primero] + [e["nombre"] for e in entradas_ordenadas(operacion)]


# --------------------------------------------------------------------------
# Docker
# --------------------------------------------------------------------------


def nombre_proyecto_compose(texto: str) -> str:
    """Nombre valido de proyecto de Docker Compose a partir de un texto (minusculas, digitos, guion y guion bajo)."""
    limpio = "".join(c if c.isascii() and (c.isalnum() or c in "-_") else "-" for c in str(texto).lower())
    limpio = limpio.strip("-_")
    return f"mda-{limpio}" if limpio else "mda-proyecto"


FILTROS = {
    "a_pascal": a_pascal,
    "tipo_sqlalchemy": tipo_sqlalchemy,
    "tipo_python_sql": tipo_python_sql,
    "tipo_python_logico": tipo_python_logico,
    "tipo_ddl": tipo_ddl,
    "defecto_sql": defecto_sql,
    "una_linea": una_linea,
    "texto_comentario": texto_comentario,
    "texto_docstring": texto_docstring,
    # Una pre o postcondicion del PIM con su OCL, en una linea (ADR-022).
    "condicion": texto_condicion,
    "nombre_proyecto_compose": nombre_proyecto_compose,
}
