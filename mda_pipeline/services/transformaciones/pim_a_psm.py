"""PIM + estilo + marcas -> PSM, sin modelo de lenguaje (ADR-029).

Las decisiones del PSM (tipos de columna, claves, rutas) se pueden derivar con reglas, asi que ya no
las escribe un LLM. Con el mismo PIM y las mismas marcas sale siempre el mismo PSM.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from schemas.layers.pim import CONSECUTIVO, Cardinalidad, Naturaleza, TipoLogico
from schemas.layers.psm import (
    EstiloArquitectonico,
    MarcasPSM,
    PilaTecnologica,
    PSMArtifact,
    TipoSQL,
    contexto_psm,
)
from services.disposicion import disposicion_de
from services.transformaciones.tacticas import derivar_tacticas

LONGITUD_TEXTO = 255
PRECISION_DECIMAL = "12,2"
LONGITUD_MINIMA_ENUMERACION = 30
LONGITUD_NOMBRE_PG = 63

# Tipos que una marca puede elegir para cada tipo logico. Fuera de estas parejas el
# cambio no es un detalle fisico sino otro modelo, y se edita en el PIM.
TIPOS_ADMITIDOS_POR_MARCA: dict[TipoLogico, set[TipoSQL]] = {
    TipoLogico.TEXTO: {TipoSQL.VARCHAR, TipoSQL.TEXT},
    TipoLogico.ENTERO: {TipoSQL.INTEGER, TipoSQL.BIGINT},
    TipoLogico.DECIMAL: {TipoSQL.NUMERIC},
    TipoLogico.ENUMERACION: {TipoSQL.VARCHAR},
}

_SQL_DE_LOGICO: dict[TipoLogico, TipoSQL] = {
    TipoLogico.TEXTO: TipoSQL.VARCHAR,
    TipoLogico.ENTERO: TipoSQL.INTEGER,
    TipoLogico.DECIMAL: TipoSQL.NUMERIC,
    TipoLogico.BOOLEANO: TipoSQL.BOOLEAN,
    TipoLogico.FECHA: TipoSQL.DATE,
    TipoLogico.FECHA_HORA: TipoSQL.TIMESTAMP,
    # El primer dia del mes: asi el codigo lo trata como cualquier fecha (M2).
    TipoLogico.MES: TipoSQL.DATE,
    TipoLogico.ENUMERACION: TipoSQL.VARCHAR,
    TipoLogico.REFERENCIA: TipoSQL.INTEGER,
}

# Prefijos con que se infiere la naturaleza de una operacion de un PIM anterior a
# R2-F2, que no la declaraba. Un PIM nuevo la declara y esto no se usa.
_PREFIJOS: tuple[tuple[Naturaleza, tuple[str, ...]], ...] = (
    (Naturaleza.CREACION, ("create_", "register_", "add_", "new_", "record_")),
    (Naturaleza.LISTADO, ("list_", "search_", "find_all_")),
    (Naturaleza.CONSULTA, ("get_", "view_", "find_", "consult_", "show_", "read_")),
    (Naturaleza.ACTUALIZACION, ("update_", "edit_", "change_", "modify_", "set_")),
    (Naturaleza.ELIMINACION, ("delete_", "remove_")),
)


@dataclass
class InformeTransformacion:
    """Lo que la transformacion decidio por regla, para mostrarlo y auditarlo."""

    naturalezas_inferidas: list[str] = field(default_factory=list)
    marcas_aplicadas: list[str] = field(default_factory=list)
    marcas_huerfanas: list[str] = field(default_factory=list)
    # Columna de clave foranea -> relacion del PIM que la origina.
    claves_de_relacion: dict[str, str] = field(default_factory=dict)


# --------------------------------------------------------------------------
# Nombres
# --------------------------------------------------------------------------


def pluralizar(nombre: str) -> str:
    """Plural ingles de la ultima palabra de un identificador snake_case."""
    if re.search(r"[^aeiou]y$", nombre):
        return nombre[:-1] + "ies"
    if re.search(r"(s|x|z|ch|sh)$", nombre):
        return nombre + "es"
    return nombre + "s"


def kebab(nombre: str) -> str:
    return nombre.replace("_", "-")


def _nombre_pg(nombre: str) -> str:
    return nombre[:LONGITUD_NOMBRE_PG]


def naturaleza_de(operacion: dict[str, Any]) -> tuple[Naturaleza, bool]:
    """(naturaleza, si se infirio del nombre)."""
    declarada = operacion.get("naturaleza")
    if declarada:
        return Naturaleza(declarada), False
    nombre = operacion["nombre"]
    for naturaleza, prefijos in _PREFIJOS:
        if nombre.startswith(prefijos):
            if naturaleza is Naturaleza.CONSULTA and operacion.get(
                "salida_es_coleccion"
            ):
                return Naturaleza.LISTADO, True
            return naturaleza, True
    return Naturaleza.ACCION, True


# --------------------------------------------------------------------------
# Tablas
# --------------------------------------------------------------------------


def _columna(
    nombre: str,
    tipo: TipoSQL,
    nulable: bool,
    descripcion: str,
    *,
    longitud: int | None = None,
    precision: str | None = None,
    clave_primaria: bool = False,
    defecto: dict[str, str] | None = None,
) -> dict[str, Any]:
    return {
        "nombre": nombre,
        "tipo_sql": tipo.value,
        "longitud": longitud if tipo is TipoSQL.VARCHAR else None,
        "precision": precision if tipo is TipoSQL.NUMERIC else None,
        "nulable": nulable,
        "clave_primaria": clave_primaria,
        "valor_por_defecto": defecto,
        "descripcion": descripcion if len(descripcion) >= 5 else f"Columna {nombre}.",
    }


def _defecto(atributo: dict[str, Any], tabla: str | None = None) -> dict[str, str] | None:
    valor = atributo.get("valor_inicial")
    if valor is None:
        return None
    tipo = TipoLogico(atributo["tipo_logico"])
    if valor == CONSECUTIVO:
        # F5 (OE4): el numero de la venta lo da la base, el siguiente de su serie.
        return {"clase": "secuencia", "valor": _nombre_pg(f"{tabla or 'tabla'}_{atributo['nombre']}_seq")}
    if valor == "ahora" and tipo is TipoLogico.FECHA:
        return {"clase": "funcion", "valor": "CURRENT_DATE"}
    if valor == "ahora" and tipo is TipoLogico.FECHA_HORA:
        return {"clase": "funcion", "valor": "CURRENT_TIMESTAMP"}
    if tipo is TipoLogico.BOOLEANO:
        return {"clase": "literal", "valor": valor.lower()}
    return {"clase": "literal", "valor": valor}


def _columna_de_atributo(atributo: dict[str, Any], tabla: str | None = None) -> dict[str, Any]:
    tipo_logico = TipoLogico(atributo["tipo_logico"])
    tipo = _SQL_DE_LOGICO[tipo_logico]
    longitud = None
    if tipo_logico is TipoLogico.TEXTO:
        longitud = atributo.get("longitud_maxima") or LONGITUD_TEXTO
    elif tipo_logico is TipoLogico.ENUMERACION:
        valores = atributo.get("valores_admitidos") or []
        longitud = max([LONGITUD_MINIMA_ENUMERACION, *(len(v) for v in valores)])
    return _columna(
        atributo["nombre"],
        tipo,
        nulable=not atributo.get("obligatorio", False),
        descripcion=atributo.get("descripcion", ""),
        longitud=longitud,
        precision=PRECISION_DECIMAL if tipo is TipoSQL.NUMERIC else None,
        defecto=_defecto(atributo, tabla),
    )


@dataclass
class _ClaveDerivada:
    columna: str
    destino: str  # entidad
    nulable: bool
    al_borrar: str
    unica: bool
    relacion: str
    descripcion: str


def composiciones(pim: dict[str, Any]) -> set[tuple[str, str]]:
    """(origen, detalle): el detalle llega como lista en una operacion del origen (cabecera-detalle).

    Su clave no es nula y se borra en cascada.
    """
    pares: set[tuple[str, str]] = set()
    for operacion in pim.get("operaciones", []):
        for entrada in operacion.get("entradas", []):
            if entrada.get("tipo_logico") == TipoLogico.LISTA.value and entrada.get(
                "tipo_elemento"
            ):
                pares.add((operacion["entidad_propietaria"], entrada["tipo_elemento"]))
    return pares


def _claves_por_entidad(
    pim: dict[str, Any],
) -> tuple[dict[str, list[_ClaveDerivada]], list[dict[str, Any]]]:
    """Claves foraneas de cada entidad y las relaciones muchos_a_muchos aparte."""
    claves: dict[str, list[_ClaveDerivada]] = {
        e["identificador"]: [] for e in pim.get("entidades", [])
    }
    n_a_n: list[dict[str, Any]] = []
    compuestas = composiciones(pim)

    def agregar(
        dueno: str,
        destino: str,
        relacion: dict[str, Any],
        nulable: bool,
        al_borrar: str,
        unica: bool,
    ) -> None:
        usadas = {c.columna for c in claves[dueno]}
        base = f"parent_{destino}_id" if dueno == destino else f"{destino}_id"
        columna = base
        if columna in usadas:
            numero = re.sub(r"\D", "", relacion["identificador"]) or str(len(usadas))
            columna = f"{destino}_{int(numero)}_id"
        claves[dueno].append(
            _ClaveDerivada(
                columna,
                destino,
                nulable,
                al_borrar,
                unica,
                relacion["identificador"],
                relacion.get("descripcion", ""),
            )
        )

    for relacion in pim.get("relaciones", []):
        origen, destino = relacion["origen"], relacion["destino"]
        obligatoria = bool(relacion.get("obligatoria"))
        cardinalidad = Cardinalidad(relacion["cardinalidad"])
        if cardinalidad is Cardinalidad.MUCHOS_A_MUCHOS:
            n_a_n.append(relacion)
        elif cardinalidad in (Cardinalidad.MUCHOS_A_UNO, Cardinalidad.UNO_A_UNO):
            agregar(
                origen,
                destino,
                relacion,
                nulable=not obligatoria,
                al_borrar="RESTRICT" if obligatoria else "SET NULL",
                unica=cardinalidad is Cardinalidad.UNO_A_UNO,
            )
        else:  # uno_a_muchos: la clave va en el destino
            compuesto = (origen, destino) in compuestas
            agregar(
                destino,
                origen,
                relacion,
                nulable=not compuesto,
                al_borrar="CASCADE" if compuesto else "RESTRICT",
                unica=False,
            )
    return claves, n_a_n


def claves_foraneas(pim: dict[str, Any]) -> dict[str, dict[str, tuple[str, bool]]]:
    """entidad -> {destino: (columna, obligatoria)}: las claves foraneas que tendra cada tabla, derivadas igual que en `_tablas`."""
    claves, _ = _claves_por_entidad(pim)
    identificadores = {e["identificador"] for e in pim.get("entidades", [])}
    resultado: dict[str, dict[str, tuple[str, bool]]] = {}
    for entidad in pim.get("entidades", []):
        ident = entidad["identificador"]
        derivadas = {c.columna: c for c in claves.get(ident, [])}
        for atributo in entidad.get("atributos", []):
            nombre = atributo.get("nombre", "")
            if nombre in derivadas:
                derivadas[nombre].nulable = not atributo.get("obligatorio", False)
            elif str(
                atributo.get("tipo_logico")
            ) == TipoLogico.REFERENCIA.value and nombre.endswith("_id"):
                destino = nombre[:-3]
                if destino in identificadores and destino != ident:
                    derivadas[nombre] = _ClaveDerivada(
                        nombre,
                        destino,
                        not atributo.get("obligatorio", False),
                        "RESTRICT",
                        False,
                        "",
                        "",
                    )
        por_destino: dict[str, tuple[str, bool]] = {}
        for clave in derivadas.values():
            # Con dos claves al mismo destino, basta que una sea obligatoria.
            columna, obligatoria = por_destino.get(
                clave.destino, (clave.columna, False)
            )
            por_destino[clave.destino] = (columna, obligatoria or not clave.nulable)
        resultado[ident] = por_destino
    return resultado


def _check_de_valores(tabla: str, columna: str, valores: list[str]) -> dict[str, Any]:
    literales = ", ".join("'" + v.replace("'", "''") + "'" for v in valores)
    return {
        "nombre": _nombre_pg(f"ck_{tabla}_{columna}_valores"),
        "tipo": "verificacion",
        "expresion": f"{columna} IN ({literales})",
        "origen_cim": None,
    }


def _check_de_longitud(tabla: str, atributo: dict[str, Any]) -> dict[str, Any] | None:
    """CHECK de la longitud que fija el negocio (RUC: exactamente 13). El maximo ya lo pone el VARCHAR."""
    columna, minima, maxima = (
        atributo["nombre"],
        atributo.get("longitud_minima"),
        atributo.get("longitud_maxima"),
    )
    if minima is None:
        return None
    expresion = (
        f"char_length({columna}) = {minima}"
        if minima == maxima
        else f"char_length({columna}) >= {minima}"
    )
    return {
        "nombre": _nombre_pg(f"ck_{tabla}_{columna}_longitud"),
        "tipo": "verificacion",
        "expresion": expresion,
        "origen_cim": None,
    }


def _tablas(
    pim: dict[str, Any], informe: InformeTransformacion
) -> list[dict[str, Any]]:
    entidades = pim.get("entidades", [])
    nombres = {e["identificador"]: pluralizar(e["identificador"]) for e in entidades}
    claves, n_a_n = _claves_por_entidad(pim)
    identificadores = set(nombres)

    tablas: list[dict[str, Any]] = []
    for entidad in entidades:
        ident = entidad["identificador"]
        tabla = nombres[ident]
        columnas = [
            _columna(
                "id",
                TipoSQL.SERIAL,
                False,
                f"Identificador interno de {ident}.",
                clave_primaria=True,
            )
        ]
        restricciones: list[dict[str, Any]] = []
        foraneas: list[dict[str, Any]] = []
        derivadas = {c.columna: c for c in claves[ident]}

        for atributo in entidad.get("atributos", []):
            nombre = atributo["nombre"]
            if nombre == "id":
                continue  # la clave primaria ya la pone la plataforma
            tipo = TipoLogico(atributo["tipo_logico"])
            if tipo is TipoLogico.REFERENCIA and nombre not in derivadas:
                destino = nombre[:-3] if nombre.endswith("_id") else None
                if destino in identificadores and destino != ident:
                    obligatorio = bool(atributo.get("obligatorio"))
                    derivadas[nombre] = _ClaveDerivada(
                        nombre,
                        destino,
                        not obligatorio,
                        "RESTRICT" if obligatorio else "SET NULL",
                        False,
                        "",
                        atributo.get("descripcion", ""),
                    )
            if nombre in derivadas:
                # La referencia del atributo y la de la relacion son la misma columna:
                # la nulabilidad la decide el atributo, que es mas especifico.
                clave = derivadas[nombre]
                clave.nulable = not atributo.get("obligatorio", False)
                clave.descripcion = atributo.get("descripcion") or clave.descripcion
                continue
            columnas.append(_columna_de_atributo(atributo, tabla))
            if tipo is TipoLogico.ENUMERACION and atributo.get("valores_admitidos"):
                restricciones.append(
                    _check_de_valores(tabla, nombre, atributo["valores_admitidos"])
                )
            if tipo is TipoLogico.TEXTO and (
                longitud := _check_de_longitud(tabla, atributo)
            ):
                restricciones.append(longitud)

        for clave in derivadas.values():
            columnas.append(
                _columna(
                    clave.columna,
                    TipoSQL.INTEGER,
                    clave.nulable,
                    clave.descripcion or f"Referencia a {clave.destino}.",
                )
            )
            # SET NULL sobre una columna NOT NULL fallaria al borrar: se restringe.
            al_borrar = (
                "RESTRICT"
                if clave.al_borrar == "SET NULL" and not clave.nulable
                else clave.al_borrar
            )
            foraneas.append(
                {
                    "columna": clave.columna,
                    "tabla_referenciada": nombres[clave.destino],
                    "columna_referenciada": "id",
                    "al_borrar": al_borrar,
                }
            )
            if clave.relacion:
                informe.claves_de_relacion[f"{ident}.{clave.columna}"] = clave.relacion
            if clave.unica:
                restricciones.append(
                    {
                        "nombre": _nombre_pg(f"uq_{tabla}_{clave.columna}"),
                        "tipo": "unica",
                        "expresion": clave.columna,
                        "origen_cim": None,
                    }
                )

        natural = [n for n in entidad.get("identificador_natural") or [] if n != "id"]
        if natural:
            nulables = {c["nombre"] for c in columnas if c.get("nulable")}
            restricciones.append(
                {
                    "nombre": _nombre_pg(f"uq_{tabla}_{'_'.join(natural)}"),
                    "tipo": "unica",
                    "expresion": ", ".join(natural),
                    "origen_cim": None,
                    "nulos_iguales": len(natural) > 1 and bool(nulables & set(natural)),
                }
            )
        tablas.append(
            {
                "nombre": tabla,
                "origen_pim": ident,
                "columnas": columnas,
                "claves_foraneas": foraneas,
                "restricciones": restricciones,
            }
        )

    # Tablas de union, despues de las principales: la primera tabla de una entidad
    # es la que da nombre a su modulo y su clase (`mapa_de_modelos`).
    for relacion in n_a_n:
        origen, destino = relacion["origen"], relacion["destino"]
        col_origen = f"{origen}_id"
        col_destino = f"related_{destino}_id" if origen == destino else f"{destino}_id"
        tablas.append(
            {
                "nombre": _nombre_pg(f"{origen}_{nombres[destino]}"),
                "origen_pim": origen,
                "columnas": [
                    _columna(
                        col_origen,
                        TipoSQL.INTEGER,
                        False,
                        f"Referencia a {origen}.",
                        clave_primaria=True,
                    ),
                    _columna(
                        col_destino,
                        TipoSQL.INTEGER,
                        False,
                        f"Referencia a {destino}.",
                        clave_primaria=True,
                    ),
                ],
                "claves_foraneas": [
                    {
                        "columna": col_origen,
                        "tabla_referenciada": nombres[origen],
                        "columna_referenciada": "id",
                        "al_borrar": "CASCADE",
                    },
                    {
                        "columna": col_destino,
                        "tabla_referenciada": nombres[destino],
                        "columna_referenciada": "id",
                        "al_borrar": "CASCADE",
                    },
                ],
                "restricciones": [],
            }
        )
        informe.claves_de_relacion[f"{origen}.{col_destino}"] = relacion[
            "identificador"
        ]
    return tablas


def _aplicar_marcas(
    tablas: list[dict[str, Any]],
    pim: dict[str, Any],
    marcas: MarcasPSM,
    informe: InformeTransformacion,
) -> None:
    """Aplica las marcas validas; las que ya no corresponden quedan como huerfanas."""
    tipos = {
        f"{e['identificador']}.{a['nombre']}": TipoLogico(a["tipo_logico"])
        for e in pim.get("entidades", [])
        for a in e.get("atributos", [])
    }
    principal = {}
    for tabla in tablas:
        principal.setdefault(tabla["origen_pim"], tabla)

    for clave, marca in marcas.columnas.items():
        entidad, _, nombre = clave.partition(".")
        tabla = principal.get(entidad)
        columna = next(
            (c for c in (tabla or {}).get("columnas", []) if c["nombre"] == nombre),
            None,
        )
        tipo_logico = tipos.get(clave)
        admitidos = TIPOS_ADMITIDOS_POR_MARCA.get(tipo_logico) if tipo_logico else None
        if columna is None or not admitidos:
            informe.marcas_huerfanas.append(clave)
            continue
        tipo = marca.tipo_sql or TipoSQL(columna["tipo_sql"])
        if tipo not in admitidos:
            informe.marcas_huerfanas.append(clave)
            continue
        columna["tipo_sql"] = tipo.value
        columna["longitud"] = (
            (marca.longitud or columna["longitud"] or LONGITUD_TEXTO)
            if tipo is TipoSQL.VARCHAR
            else None
        )
        columna["precision"] = (
            (marca.precision or columna["precision"] or PRECISION_DECIMAL)
            if tipo is TipoSQL.NUMERIC
            else None
        )
        informe.marcas_aplicadas.append(clave)

    for clave, marca in marcas.claves.items():
        entidad, _, nombre = clave.partition(".")
        tabla = principal.get(entidad)
        foranea = next(
            (
                f
                for f in (tabla or {}).get("claves_foraneas", [])
                if f["columna"] == nombre
            ),
            None,
        )
        columna = next(
            (c for c in (tabla or {}).get("columnas", []) if c["nombre"] == nombre),
            None,
        )
        if foranea is None or (
            marca.al_borrar.value == "SET NULL" and columna and not columna["nulable"]
        ):
            informe.marcas_huerfanas.append(clave)
            continue
        foranea["al_borrar"] = marca.al_borrar.value
        informe.marcas_aplicadas.append(clave)


# --------------------------------------------------------------------------
# Rutas
# --------------------------------------------------------------------------


def _clave_de_instancia(
    operacion: dict[str, Any], entidad: dict[str, Any]
) -> str | None:
    """La entrada que identifica la instancia sobre la que actua la operacion."""
    nombres = [
        e["nombre"]
        for e in operacion.get("entradas", [])
        if e.get("tipo_logico") != TipoLogico.LISTA.value
    ]
    for candidato in ("id", f"{entidad['identificador']}_id"):
        if candidato in nombres:
            return candidato
    natural = entidad.get("identificador_natural") or []
    if len(natural) == 1 and natural[0] in nombres:
        return natural[0]
    return None


def cambia_de_estado(operacion: dict[str, Any], entidad: dict[str, Any]) -> bool:
    """Si una postcondicion deja una enumeracion de la entidad en un valor fijo (`self.status = 'inactivo'`)."""
    from services.ocl.sintaxis import (
        Binaria,
        ErrorOCL,
        Literal,
        Navegacion,
        Variable,
        analizar,
    )

    enumeraciones = {
        a["nombre"]
        for a in entidad.get("atributos", [])
        if a.get("tipo_logico") == TipoLogico.ENUMERACION.value
    }

    def atomos(nodo: Any) -> list[Any]:
        if isinstance(nodo, Binaria) and nodo.operador == "and":
            return atomos(nodo.izquierda) + atomos(nodo.derecha)
        return [nodo]

    for condicion in operacion.get("postcondiciones", []):
        ocl = condicion.get("ocl") if isinstance(condicion, dict) else None
        if not ocl:
            continue
        try:
            arbol = analizar(ocl)
        except ErrorOCL:
            continue
        for atomo in atomos(arbol):
            if not (isinstance(atomo, Binaria) and atomo.operador == "="):
                continue
            for lado, otro in (
                (atomo.izquierda, atomo.derecha),
                (atomo.derecha, atomo.izquierda),
            ):
                if (
                    isinstance(lado, Navegacion)
                    and not lado.pre
                    and lado.nombre in enumeraciones
                    and isinstance(lado.origen, Variable)
                    and lado.origen.nombre == "self"
                    and isinstance(otro, Literal)
                    and otro.tipo == "cadena"
                ):
                    return True
    return False


def verbo_de(operacion: dict[str, Any], entidad: dict[str, Any]) -> str:
    """El nombre de la operacion sin el de su entidad: `deactivate_client` -> `deactivate`."""
    nombre = operacion["nombre"]
    sin_entidad = re.sub(
        rf"(^|_){re.escape(entidad['identificador'])}(_|$)", r"\1", nombre
    ).strip("_")
    return kebab(sin_entidad or nombre)


def ruta_de(
    operacion: dict[str, Any], entidad: dict[str, Any], naturaleza: Naturaleza
) -> tuple[str, str, int]:
    """(metodo, ruta, codigo HTTP) de una operacion segun su naturaleza y si trae la clave de la instancia."""
    recurso = "/" + kebab(pluralizar(entidad["identificador"]))
    accion = kebab(operacion["nombre"])
    clave = _clave_de_instancia(operacion, entidad)
    if naturaleza is Naturaleza.CREACION:
        return "POST", recurso, 201
    if naturaleza is Naturaleza.LISTADO:
        return "GET", recurso, 200
    if naturaleza is Naturaleza.CONSULTA:
        return "GET", f"{recurso}/{{{clave}}}" if clave else f"{recurso}/{accion}", 200
    if naturaleza is Naturaleza.ACTUALIZACION:
        parcial = any(
            not e.get("obligatorio", True)
            for e in operacion.get("entradas", [])
            if e["nombre"] != clave
        )
        if clave and cambia_de_estado(operacion, entidad):
            return (
                ("PATCH" if parcial else "PUT"),
                f"{recurso}/{{{clave}}}/{verbo_de(operacion, entidad)}",
                200,
            )
        return (
            ("PATCH" if parcial else "PUT"),
            (f"{recurso}/{{{clave}}}" if clave else f"{recurso}/{accion}"),
            200,
        )
    if naturaleza is Naturaleza.ELIMINACION:
        return (
            "DELETE",
            f"{recurso}/{{{clave}}}" if clave else f"{recurso}/{accion}",
            200,
        )
    return (
        "POST",
        f"{recurso}/{{{clave}}}/{accion}" if clave else f"{recurso}/{accion}",
        200,
    )


def _rutas(
    pim: dict[str, Any], tablas: list[dict[str, Any]], informe: InformeTransformacion
) -> list[dict[str, Any]]:
    entidades = {e["identificador"]: e for e in pim.get("entidades", [])}
    columnas = {}
    for tabla in tablas:
        columnas.setdefault(
            tabla["origen_pim"], [c["nombre"] for c in tabla["columnas"]]
        )

    # Las lineas de cada cabecera (F10, OE4): la consulta y el alta de la cabecera las devuelven.
    tabla_de = {t["origen_pim"]: t for t in reversed(tablas)}
    lineas_de: dict[str, list[dict[str, str]]] = {}
    for cabecera, detalle in sorted(composiciones(pim)):
        tabla_detalle = tabla_de.get(detalle)
        tabla_cabecera = tabla_de.get(cabecera)
        if tabla_detalle is None or tabla_cabecera is None:
            continue
        foranea = next(
            (f["columna"] for f in tabla_detalle.get("claves_foraneas", [])
             if f["tabla_referenciada"] == tabla_cabecera["nombre"]),
            None,
        )
        if foranea is not None:
            lineas_de.setdefault(cabecera, []).append(
                {"campo": tabla_detalle["nombre"], "entidad": detalle, "tabla": tabla_detalle["nombre"], "foranea": foranea}
            )

    usadas: set[tuple[str, str]] = set()
    rutas: list[dict[str, Any]] = []
    for operacion in pim.get("operaciones", []):
        entidad = entidades[operacion["entidad_propietaria"]]
        naturaleza, inferida = naturaleza_de(operacion)
        if inferida:
            informe.naturalezas_inferidas.append(operacion["identificador"])
        metodo, ruta, codigo = ruta_de(operacion, entidad, naturaleza)
        # Dos operaciones con el mismo metodo y ruta: la segunda se distingue por su
        # nombre y, si aun choca, por su numero.
        if (metodo, ruta) in usadas:
            ruta = f"{ruta}/{kebab(operacion['nombre'])}"
        if (metodo, ruta) in usadas:
            numero = re.sub(r"\D", "", operacion["identificador"])
            ruta = f"{ruta}-{numero}"
        usadas.add((metodo, ruta))

        entradas = [e["nombre"] for e in operacion.get("entradas", [])]
        propias = columnas.get(entidad["identificador"], [])
        resultado = operacion.get("resultado") or []
        if resultado:
            salida = [c["nombre"] for c in resultado]
            # Un alta devuelve siempre el identificador de lo que creo: sin el, nadie
            # puede consultar, modificar ni referenciar la fila nueva.
            if (
                naturaleza is Naturaleza.CREACION
                and "id" in propias
                and "id" not in salida
            ):
                salida.insert(0, "id")
            derivados = [
                {
                    "nombre": c["nombre"],
                    "tipo_logico": c["tipo_logico"],
                    "descripcion": c["descripcion"],
                }
                for c in resultado
                if c["nombre"] not in propias and c["nombre"] not in entradas
            ]
        else:
            salida, derivados = list(propias), []
        detalles = []
        if naturaleza in (Naturaleza.CONSULTA, Naturaleza.CREACION) and not operacion.get("salida_es_coleccion") and not resultado:
            detalles = [d for d in lineas_de.get(entidad["identificador"], []) if d["campo"] not in salida]
            salida = salida + [d["campo"] for d in detalles]
        rutas.append(
            {
                "metodo": metodo,
                "ruta": ruta,
                "origen_pim": operacion["identificador"],
                "descripcion": operacion.get("descripcion", operacion["nombre"]),
                "esquema_entrada": entradas,
                "esquema_salida": salida,
                "campos_derivados": derivados,
                "codigo_exito": codigo,
                "detalles": detalles,
            }
        )
    return rutas


# --------------------------------------------------------------------------
# Edicion humana -> marcas
# --------------------------------------------------------------------------

AVISO_EDITAR_EN_EL_PIM = (
    "Los nombres, las tablas, las columnas, las relaciones y las rutas se derivan del "
    "PIM: editalos alli. En el PSM solo se ajustan detalles fisicos (tipo, longitud, "
    "precision y que pasa al borrar una fila referenciada)."
)


def extraer_marcas(
    generado: dict[str, Any], editado: dict[str, Any]
) -> tuple[MarcasPSM | None, str | None]:
    """Las marcas que expresa una edicion humana del PSM, o por que no lo es.

    Solo se admiten cambios en detalles fisicos; lo demas se edita en el PIM.
    """
    marcas = MarcasPSM.model_validate(generado.get("marcas") or {}).model_dump(
        mode="json"
    )
    tablas_g = {t["nombre"]: t for t in generado.get("tablas", [])}
    tablas_e = {t["nombre"]: t for t in editado.get("tablas", [])}
    if set(tablas_g) != set(tablas_e):
        cambios = sorted(set(tablas_g) ^ set(tablas_e))
        return None, f"Cambiaron las tablas {cambios}. {AVISO_EDITAR_EN_EL_PIM}"
    if _sin_orden(generado.get("rutas")) != _sin_orden(editado.get("rutas")):
        return None, f"Cambiaron las rutas. {AVISO_EDITAR_EN_EL_PIM}"

    # La primera tabla de cada entidad es la principal; las demas son de union.
    primera: dict[str, str] = {}
    for tabla in generado.get("tablas", []):
        primera.setdefault(tabla["origen_pim"], tabla["nombre"])
    principales = set(primera.values())

    for nombre, tabla in tablas_g.items():
        otra = tablas_e[nombre]
        entidad = tabla["origen_pim"]
        if otra.get("origen_pim") != entidad or _sin_orden(
            tabla.get("restricciones")
        ) != _sin_orden(otra.get("restricciones")):
            return (
                None,
                f"Cambiaron las restricciones de '{nombre}'. {AVISO_EDITAR_EN_EL_PIM}",
            )
        columnas_g = {c["nombre"]: c for c in tabla["columnas"]}
        columnas_e = {c["nombre"]: c for c in otra.get("columnas", [])}
        if set(columnas_g) != set(columnas_e):
            cambios = sorted(set(columnas_g) ^ set(columnas_e))
            return (
                None,
                f"Cambiaron las columnas {cambios} de '{nombre}'. {AVISO_EDITAR_EN_EL_PIM}",
            )
        for col, original in columnas_g.items():
            nueva = columnas_e[col]
            for campo in ("nulable", "clave_primaria", "valor_por_defecto"):
                if original.get(campo) != nueva.get(campo):
                    return None, (
                        f"'{nombre}.{col}': '{campo}' sale del PIM (obligatorio, valor "
                        f"inicial). {AVISO_EDITAR_EN_EL_PIM}"
                    )
            fisico = ("tipo_sql", "longitud", "precision")
            if any(original.get(c) != nueva.get(c) for c in fisico):
                if nombre not in principales:
                    return None, f"La tabla de union '{nombre}' no admite marcas."
                marcas["columnas"][f"{entidad}.{col}"] = {
                    "tipo_sql": nueva.get("tipo_sql"),
                    "longitud": nueva.get("longitud"),
                    "precision": nueva.get("precision"),
                }
        claves_g = {f["columna"]: f for f in tabla.get("claves_foraneas", [])}
        claves_e = {f["columna"]: f for f in otra.get("claves_foraneas", [])}
        if set(claves_g) != set(claves_e):
            return (
                None,
                f"Cambiaron las claves foraneas de '{nombre}'. {AVISO_EDITAR_EN_EL_PIM}",
            )
        for col, original in claves_g.items():
            nueva = claves_e[col]
            if (original["tabla_referenciada"], original["columna_referenciada"]) != (
                nueva.get("tabla_referenciada"),
                nueva.get("columna_referenciada"),
            ):
                return (
                    None,
                    f"'{nombre}.{col}' cambio de destino. {AVISO_EDITAR_EN_EL_PIM}",
                )
            if original["al_borrar"] != nueva.get("al_borrar"):
                if nombre not in principales:
                    return None, f"La tabla de union '{nombre}' no admite marcas."
                marcas["claves"][f"{entidad}.{col}"] = {"al_borrar": nueva["al_borrar"]}
    error = _marcas_de_tacticas(generado, editado, marcas)
    if error:
        return None, error
    try:
        return MarcasPSM.model_validate(marcas), None
    except ValueError as exc:
        return None, f"Las marcas no son validas: {exc}"


AVISO_TACTICAS = (
    "Las tacticas salen de los requisitos no funcionales del CIM: para cambiarlas, edita "
    "el RNF en el CIM; en el PSM solo se puede retirar una tactica derivada o verificada."
)


def _marcas_de_tacticas(
    generado: dict[str, Any], editado: dict[str, Any], marcas: dict[str, Any]
) -> str | None:
    """Retirar una tactica derivada es una marca; cualquier otro cambio, no (M6d)."""

    def por_clave(psm: dict[str, Any]) -> dict[str, dict[str, Any]]:
        return {f"{t['rnf']}:{t['tactica']}": t for t in psm.get("tacticas") or []}

    antes, despues = por_clave(generado), por_clave(editado)
    nuevas = sorted(set(despues) - set(antes))
    if nuevas:
        return f"Se agregaron tacticas {nuevas}. {AVISO_TACTICAS}"
    for clave in set(despues):
        if despues[clave] != antes[clave]:
            return f"Cambio la tactica '{clave}'. {AVISO_TACTICAS}"
    retiradas = sorted(set(antes) - set(despues))
    for clave in retiradas:
        if antes[clave].get("realizacion") == "plataforma":
            return f"'{clave}' la garantiza la plataforma en toda aplicacion: no se retira."
    if generado.get("rnf_sin_tactica") != editado.get(
        "rnf_sin_tactica", generado.get("rnf_sin_tactica")
    ):
        return f"Cambio la lista de RNF sin tactica. {AVISO_TACTICAS}"

    indices_g = {
        t["nombre"]: _sin_orden(t.get("indices")) for t in generado.get("tablas", [])
    }
    indices_e = {
        t["nombre"]: _sin_orden(t.get("indices")) for t in editado.get("tablas", [])
    }
    if indices_g != indices_e and not any(
        k.endswith(":indices_de_consulta") for k in retiradas
    ):
        return "Los indices salen de la tactica de su RNF: para quitarlos, retira la tactica 'indices_de_consulta'."
    marcas["tacticas_retiradas"] = sorted(
        set(marcas.get("tacticas_retiradas") or []) | set(retiradas)
    )
    return None


def _sin_orden(elementos: list[dict[str, Any]] | None) -> list[str]:
    import json

    return sorted(
        json.dumps(e, sort_keys=True, ensure_ascii=False) for e in elementos or []
    )


# --------------------------------------------------------------------------
# Transformacion
# --------------------------------------------------------------------------


def checks_de_invariantes(tablas: list[dict[str, Any]], pim: dict[str, Any]) -> None:
    """Agrega a cada tabla los CHECK de las invariantes OCL simples de su entidad (ADR-022)."""
    from services.ocl.sql import a_check, normalizar

    for entidad in pim.get("entidades", []):
        for tabla in (t for t in tablas if t["origen_pim"] == entidad["identificador"]):
            columnas = {c["nombre"] for c in tabla["columnas"]}
            restricciones = tabla.setdefault("restricciones", [])
            nombres = {r["nombre"] for r in restricciones}
            escritas = {
                normalizar(r["expresion"])
                for r in restricciones
                if r["tipo"] == "verificacion"
            }
            for invariante in entidad.get("invariantes", []):
                expresion = a_check(invariante.get("ocl", ""), columnas)
                if expresion is None or normalizar(expresion) in escritas:
                    continue
                regla = invariante.get("origen_cim")
                base = f"ck_{tabla['nombre']}_{str(regla).lower().replace('-', '_')}"
                nombre, n = base, 1
                while nombre in nombres:
                    n += 1
                    nombre = f"{base}_{n}"
                restricciones.append(
                    {
                        "nombre": nombre,
                        "tipo": "verificacion",
                        "expresion": expresion,
                        "origen_cim": regla,
                        "mensaje": (invariante.get("texto") or "").strip()[:400] or None,
                    }
                )
                nombres.add(nombre)
                escritas.add(normalizar(expresion))


def mensajes_de_restricciones(tablas: list[dict[str, Any]], pim: dict[str, Any]) -> None:
    """El rechazo de cada restriccion en el idioma del negocio (F13, OE4), sin LLM."""
    from services.etiquetas import etiquetas_de_entidad

    terminos = pim.get("terminos") or {}
    entidades = {e["identificador"]: e for e in pim.get("entidades", [])}
    for tabla in tablas:
        entidad = entidades.get(tabla["origen_pim"], {})
        etiquetas = etiquetas_de_entidad(entidad, terminos) if entidad else {}
        nombre_entidad = (terminos.get(tabla["origen_pim"]) or tabla["origen_pim"]).lower()

        def etiqueta(columna: str) -> str:
            return etiquetas.get(columna) or columna.replace("_", " ")

        for restriccion in tabla.get("restricciones", []):
            if restriccion.get("mensaje"):
                continue
            nombre, expresion = restriccion["nombre"], restriccion["expresion"]
            mensaje = None
            if restriccion["tipo"] == "unica":
                columnas = [c.strip() for c in expresion.split(",")]
                if len(columnas) == 1 and columnas[0].endswith("_id") and columnas[0][:-3] in terminos:
                    # Uno a uno: la nota de una venta.
                    mensaje = f"Ese registro de {terminos[columnas[0][:-3]].lower()} ya tiene su {nombre_entidad}."
                else:
                    lista = ", ".join(etiqueta(c).lower() for c in columnas)
                    mensaje = f"Ya existe un registro de {nombre_entidad} con el mismo {lista}."
            elif nombre.endswith("_valores") and (m := re.match(r"^(\w+) IN \((.*)\)$", expresion)):
                valores = ", ".join(v.strip().strip("'") for v in m.group(2).split(","))
                mensaje = f"«{etiqueta(m.group(1))}» debe ser uno de estos valores: {valores}."
            elif nombre.endswith("_longitud") and (m := re.match(r"^char_length\((\w+)\) (=|>=) (\d+)$", expresion)):
                cuanto = "exactamente" if m.group(2) == "=" else "al menos"
                unidad = "carácter" if m.group(3) == "1" else "caracteres"
                mensaje = (
                    f"«{etiqueta(m.group(1))}» no puede quedar vacío." if m.group(3) == "1" and m.group(2) == ">="
                    else f"«{etiqueta(m.group(1))}» debe tener {cuanto} {m.group(3)} {unidad}."
                )
            if mensaje:
                restriccion["mensaje"] = mensaje


def _modelo_logico(pim: dict[str, Any]) -> dict[str, Any]:
    """Los contratos del PIM que el M2T necesita, refinados en el PSM (M1)."""
    return {
        "resumen": pim.get("resumen", ""),
        "entidades": pim.get("entidades", []),
        "relaciones": pim.get("relaciones", []),
        "operaciones": pim.get("operaciones", []),
    }


def _seguridad(
    pim: dict[str, Any], tablas: list[dict[str, Any]] | None = None
) -> dict[str, Any] | None:
    """El acceso del PIM llevado a la plataforma: login, token firmado (HMAC) y errores 401/403."""
    acceso = pim.get("acceso")
    if not acceso or not acceso.get("roles"):
        return None
    seguridad = {
        "mecanismo": "token_hmac",
        "roles": acceso["roles"],
        "permisos": acceso.get("permisos") or {},
    }
    entidades = {e["identificador"]: e for e in pim.get("entidades", [])}
    principal: dict[str, str] = {}
    for tabla in tablas or []:
        principal.setdefault(tabla["origen_pim"], tabla["nombre"])
    todos = [r["identificador"] for r in acceso["roles"]]
    duenos: dict[str, Any] = {}
    for rol, entidad in (acceso.get("duenos") or {}).items():
        datos = entidades.get(entidad)
        natural = [
            n for n in (datos or {}).get("identificador_natural") or [] if n != "id"
        ]
        if datos is None or len(natural) != 1 or entidad not in principal:
            continue
        entradas: dict[str, list[str]] = {}
        for operacion in pim.get("operaciones", []):
            if rol not in (
                seguridad["permisos"].get(operacion["identificador"]) or todos
            ):
                continue
            propias = [
                e["nombre"]
                for e in operacion.get("entradas", [])
                if e.get("tipo_logico") == TipoLogico.REFERENCIA.value
                and e["nombre"] == f"{entidad}_id"
            ]
            if propias:
                entradas[operacion["identificador"]] = propias
        duenos[rol] = {
            "entidad": entidad,
            "tabla": principal[entidad],
            "columna": natural[0],
            "entradas": entradas,
        }
    if duenos:
        seguridad["duenos"] = duenos
    return seguridad


def _politicas(patrones: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Las estrategias que el usuario dejo activas: marcas Strategy sobre el PIM (M1)."""
    from schemas.layers.patrones import estrategias_aplicadas

    return [
        {
            "regla": e["regla"],
            "operaciones": e["operaciones"],
            "enunciado": e.get("enunciado"),
            "variantes": e.get("variantes") or [],
        }
        for e in estrategias_aplicadas(patrones)
    ]


def pim_a_psm(
    pim: dict[str, Any],
    estilo: EstiloArquitectonico | str = EstiloArquitectonico.POR_CAPAS,
    pila: PilaTecnologica | str = PilaTecnologica.FASTAPI_POSTGRESQL,
    marcas: MarcasPSM | dict[str, Any] | None = None,
    patrones: dict[str, Any] | None = None,
    no_funcionales: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], InformeTransformacion]:
    """Deriva el PSM del PIM aprobado, el estilo elegido y las marcas.

    Las marcas son el estilo (ARQ), las politicas Strategy (PATRONES) y los detalles fisicos del
    usuario. Es una funcion pura.
    """
    estilo = EstiloArquitectonico(estilo)
    pila = PilaTecnologica(pila)
    marcas = MarcasPSM.model_validate(marcas or {})
    informe = InformeTransformacion()

    tablas = _tablas(pim, informe)
    _aplicar_marcas(tablas, pim, marcas, informe)
    checks_de_invariantes(tablas, pim)
    mensajes_de_restricciones(tablas, pim)
    tacticas, sin_tactica = derivar_tacticas(
        no_funcionales, tablas, pim, estilo.value, retiradas=marcas.tacticas_retiradas
    )
    rutas = _rutas(pim, tablas, informe)

    disposicion = disposicion_de(estilo)
    estructura = ["app/main.py"]
    estructura += [
        disposicion.ruta(disposicion.paquete_orm, e["identificador"])
        for e in pim.get("entidades", [])
    ]
    estructura += [
        disposicion.archivo_operacion(o["nombre"]) for o in pim.get("operaciones", [])
    ]

    psm = {
        "marcas": marcas.model_dump(mode="json"),
        "pila": pila.value,
        "estilo_arquitectonico": estilo.value,
        "justificacion_pila": (
            "Derivado del PIM sin modelo de lenguaje: una tabla por entidad con "
            "clave SERIAL, claves foraneas desde las relaciones, restricciones desde el "
            "identificador natural, las enumeraciones y las invariantes, y una ruta por "
            "operacion segun su naturaleza."
            + (
                f" Marcas del usuario aplicadas: {len(informe.marcas_aplicadas)}."
                if informe.marcas_aplicadas
                else ""
            )
        ),
        "tablas": tablas,
        "rutas": rutas,
        "estructura_directorios": estructura,
        "modelo_logico": _modelo_logico(pim),
        "seguridad": _seguridad(pim, tablas),
        "presentacion": {
            "dominio": pim.get("dominio") or "",
            "resumen": pim.get("resumen_negocio") or "",
            "etiquetas": pim.get("terminos") or {},
        },
        "politicas": _politicas(patrones),
        "tacticas": tacticas,
        "rnf_sin_tactica": sin_tactica,
    }
    valido = PSMArtifact.model_validate(
        psm, context=contexto_psm(pim, pila=pila, estilo=estilo)
    )
    return valido.model_dump(mode="json"), informe
