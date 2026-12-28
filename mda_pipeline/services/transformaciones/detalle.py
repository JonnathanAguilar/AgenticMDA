"""Contrato de los elementos de una entrada lista: las lineas de una cabecera-detalle (C2).

Antes una entrada `lines` viajaba como `list[dict]` sin campos. Aqui se deducen sus campos y
calculos, para que el codigo y la API usen el mismo contrato.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from services.ocl.sintaxis import Binaria, Coleccion, ErrorOCL, Literal, Llamada, Navegacion, Nodo, Variable, analizar

ESCALARES = {"texto", "entero", "decimal", "booleano", "fecha", "fecha_hora", "mes", "enumeracion", "uuid", "referencia"}


@dataclass(frozen=True)
class CampoElemento:
    """Un campo que trae cada elemento de la lista."""

    nombre: str
    tipo_logico: str
    obligatorio: bool
    # 'foranea' (clave de otra entidad), 'atributo', 'de_referencia' (si falta, se copia
    # de la fila referenciada) o 'inicial' (si falta, su valor inicial).
    origen: str
    # Para 'foranea': la entidad referenciada. Para 'de_referencia': la entidad y su
    # atributo de donde se copia, y la clave foranea que la identifica.
    entidad_referenciada: str | None = None
    atributo_referenciado: str | None = None
    foranea: str | None = None

    @property
    def nota(self) -> str | None:
        if self.origen == "foranea":
            return f"identificador de {self.entidad_referenciada}"
        if self.origen == "de_referencia":
            return f"si falta, el {self.atributo_referenciado} de {self.entidad_referenciada}"
        if self.origen == "inicial":
            return "si falta, su valor inicial"
        return None


@dataclass(frozen=True)
class Calculado:
    """Un atributo del elemento que define una invariante: `self.a = expresion`."""

    nombre: str
    tipo_logico: str
    # La expresion de la derecha, en OCL, sobre `self` (el elemento).
    expresion: Nodo
    regla: str | None = None


@dataclass(frozen=True)
class Elemento:
    """Contrato de los elementos de una entrada lista de una entidad."""

    entrada: str
    entidad: str
    campos: tuple[CampoElemento, ...]
    calculados: tuple[Calculado, ...]
    # Columna de la tabla del elemento que apunta a la entidad de la operacion (la
    # cabecera), si la hay: es la cabecera–detalle.
    foranea_cabecera: str | None = None
    tabla: str | None = None

    @property
    def obligatorios(self) -> list[str]:
        return [c.nombre for c in self.campos if c.obligatorio]


def es_lista_de_entidad(entrada: dict[str, Any], pim: dict[str, Any]) -> bool:
    if str(entrada.get("tipo_logico")) != "lista":
        return False
    elemento = entrada.get("tipo_elemento")
    return bool(elemento) and elemento not in ESCALARES and any(
        e.get("identificador") == elemento for e in pim.get("entidades", [])
    )


def elemento_de(
    operacion: dict[str, Any], entrada: dict[str, Any], pim: dict[str, Any], psm: dict[str, Any]
) -> Elemento | None:
    """El contrato de los elementos de `entrada`, o None si no es una lista de una entidad."""
    if not es_lista_de_entidad(entrada, pim):
        return None
    nombre = entrada["tipo_elemento"]
    entidad = next(e for e in pim.get("entidades", []) if e.get("identificador") == nombre)
    cabecera = operacion.get("entidad_propietaria")
    tablas = psm.get("tablas", [])
    de_tabla = {}
    for t in tablas:
        de_tabla.setdefault(t["nombre"], t["origen_pim"])
    tabla = next((t for t in tablas if t.get("origen_pim") == nombre), None)
    atributos_de = {
        e["identificador"]: {a["nombre"]: a for a in e.get("atributos", [])} for e in pim.get("entidades", [])
    }

    # Las cabeceras del elemento: las entidades que «tienen muchos» (venta → lineas).
    # Su clave no la envia el usuario: la pone el alta de la cabecera, o no aplica.
    cabeceras = {
        r.get("origen")
        for r in pim.get("relaciones", [])
        if r.get("destino") == nombre and str(r.get("cardinalidad")) == "uno_a_muchos"
    } or {cabecera}

    campos: list[CampoElemento] = []
    foranea_cabecera = None
    if tabla is not None:
        nulables = {c["nombre"] for c in tabla.get("columnas", []) if c.get("nulable")}
        for clave in tabla.get("claves_foraneas", []):
            destino = de_tabla.get(clave["tabla_referenciada"])
            if destino is None:
                continue
            if destino in cabeceras:
                if destino == cabecera and foranea_cabecera is None:
                    foranea_cabecera = clave["columna"]
                continue
            campos.append(
                CampoElemento(
                    clave["columna"], "referencia", clave["columna"] not in nulables, "foranea",
                    entidad_referenciada=destino,
                )
            )

    # Los roles del elemento hacia otras filas (`l.product`): un valor copiado de ellas al
    # registrar (el precio vigente) es un calculado, no una entrada (F2/F3, OE4).
    roles = {c.entidad_referenciada for c in campos if c.origen == "foranea" and c.entidad_referenciada}
    calculados = _calculados(entidad, operacion, entrada["nombre"], roles, atributos_de)
    calculados_nombres = {c.nombre for c in calculados}
    foraneas = [c for c in campos if c.origen == "foranea"]
    for atributo in entidad.get("atributos", []):
        a = atributo["nombre"]
        if a in calculados_nombres or any(c.nombre == a for c in campos):
            continue
        tipo = str(atributo.get("tipo_logico"))
        if atributo.get("valor_inicial") not in (None, ""):
            campos.append(CampoElemento(a, tipo, False, "inicial"))
            continue
        fuente = _fuente_en_referencia(a, tipo, foraneas, atributos_de)
        if fuente is not None:
            foranea, destino, origen_atributo = fuente
            campos.append(
                CampoElemento(
                    a, tipo, False, "de_referencia",
                    entidad_referenciada=destino, atributo_referenciado=origen_atributo, foranea=foranea,
                )
            )
            continue
        campos.append(CampoElemento(a, tipo, bool(atributo.get("obligatorio", True)), "atributo"))

    tipos = {a["nombre"]: str(a.get("tipo_logico")) for a in entidad.get("atributos", [])}
    return Elemento(
        entrada=entrada["nombre"],
        entidad=nombre,
        campos=tuple(campos),
        calculados=tuple(
            Calculado(c.nombre, tipos.get(c.nombre, "decimal"), c.expresion, c.regla) for c in calculados
        ),
        foranea_cabecera=foranea_cabecera,
        tabla=tabla["nombre"] if tabla else None,
    )


def elementos_de(operacion: dict[str, Any], pim: dict[str, Any], psm: dict[str, Any]) -> list[Elemento]:
    """Los contratos de todas las entradas lista de una entidad de la operacion."""
    return [
        e for e in (elemento_de(operacion, entrada, pim, psm) for entrada in operacion.get("entradas", []))
        if e is not None
    ]


def _fuente_en_referencia(
    atributo: str,
    tipo: str,
    foraneas: list[CampoElemento],
    atributos_de: dict[str, dict[str, dict[str, Any]]],
) -> tuple[str, str, str] | None:
    """(clave foranea, entidad, atributo) de donde copiar un atributo ausente."""
    for foranea in foraneas:
        destino = foranea.entidad_referenciada or ""
        for nombre, datos in atributos_de.get(destino, {}).items():
            if str(datos.get("tipo_logico")) != tipo:
                continue
            if atributo == nombre or atributo.endswith(f"_{nombre}"):
                return foranea.nombre, destino, nombre
    return None


def _calculados(
    entidad: dict[str, Any],
    operacion: dict[str, Any] | None = None,
    entrada: str | None = None,
    roles: set[str] | None = None,
    atributos_de: dict[str, dict[str, dict[str, Any]]] | None = None,
) -> list[Calculado]:
    """Invariantes `self.a = expr` que solo leen otros atributos del elemento, y la misma forma en la postcondicion de la operacion."""
    atributos = {a["nombre"] for a in entidad.get("atributos", [])}
    calculados = _calculados_de_invariantes(entidad, atributos)
    for condicion in (operacion or {}).get("postcondiciones", []) if entrada else []:
        if not isinstance(condicion, dict):
            # Una postcondicion solo en texto (PIM anterior a ADR-022) no define nada.
            continue
        try:
            arbol = analizar(condicion.get("ocl") or "")
        except ErrorOCL:
            continue
        arbol = lineas_de_la_cabecera(arbol, entrada, entidad.get("identificador", ""))
        for atomo in _conjuncion(arbol):
            if not (
                isinstance(atomo, Coleccion) and atomo.operacion == "forAll" and atomo.iterador
                and isinstance(atomo.origen, Variable) and atomo.origen.nombre == entrada
                and atomo.argumento is not None
            ):
                continue
            for definicion in _conjuncion(atomo.argumento):
                calculado = _definicion(definicion, atomo.iterador, atributos, calculados)
                regla = "postcondicion"
                if calculado is None:
                    calculado = _copia(definicion, atomo.iterador, atributos, calculados, roles or set(), atributos_de or {})
                    regla = "copia"
                if calculado is not None:
                    calculados.append(Calculado(
                        calculado[0], "", _renombrar(calculado[1], atomo.iterador, "self"), regla
                    ))
    return calculados


def es_calculo_de_la_linea(nodo: Nodo, iterador: str, elemento: Elemento) -> bool:
    """`l.a = expr` con `a` un calculado del elemento: lo hace la creacion de la linea."""
    nombres = {c.nombre for c in elemento.calculados}
    return (
        isinstance(nodo, Binaria) and nodo.operador == "="
        and any(
            isinstance(lado, Navegacion) and not lado.pre and isinstance(lado.origen, Variable)
            and lado.origen.nombre == iterador and lado.nombre in nombres
            for lado in (nodo.izquierda, nodo.derecha)
        )
    )


def _conjuncion(nodo: Nodo) -> list[Nodo]:
    if isinstance(nodo, Binaria) and nodo.operador == "and":
        return _conjuncion(nodo.izquierda) + _conjuncion(nodo.derecha)
    return [nodo]


def _definicion(
    nodo: Nodo, variable: str, atributos: set[str], calculados: list[Calculado]
) -> tuple[str, Nodo] | None:
    if not (isinstance(nodo, Binaria) and nodo.operador == "="):
        return None
    for lado, otro in ((nodo.izquierda, nodo.derecha), (nodo.derecha, nodo.izquierda)):
        if (
            isinstance(lado, Navegacion) and not lado.pre and isinstance(lado.origen, Variable)
            and lado.origen.nombre == variable and lado.nombre in atributos
            and _solo_atributos_propios(otro, atributos - {lado.nombre}, variable)
            and not any(c.nombre == lado.nombre for c in calculados)
        ):
            return lado.nombre, otro
    return None


def _copia(
    nodo: Nodo,
    variable: str,
    atributos: set[str],
    calculados: list[Calculado],
    roles: set[str],
    atributos_de: dict[str, dict[str, dict[str, Any]]],
) -> tuple[str, Nodo] | None:
    """`l.unit_price = l.product.sale_price`: el valor que la linea toma de la fila que referencia.

    Es el precio o el costo vigentes al registrar: la linea guarda una copia, y el cliente no
    lo envia (en la primera corrida del OE4 lo enviaba y podia rebajarlo).
    """
    if not (isinstance(nodo, Binaria) and nodo.operador == "="):
        return None
    # El lado izquierdo es el que recibe el valor (convencion de los efectos del PIM): en la
    # venta `l.unit_price = l.product.sale_price` copia a la linea; en la compra
    # `product...purchase_price = l.unit_cost` es un efecto sobre el producto, no una copia.
    for lado, otro in ((nodo.izquierda, nodo.derecha),):
        if not (
            isinstance(lado, Navegacion) and not lado.pre and isinstance(lado.origen, Variable)
            and lado.origen.nombre == variable and lado.nombre in atributos
            and not any(c.nombre == lado.nombre for c in calculados)
        ):
            continue
        otro = _como_navegacion(otro, variable)
        if (
            isinstance(otro, Navegacion) and not otro.pre
            and isinstance(otro.origen, Navegacion) and not otro.origen.pre
            and isinstance(otro.origen.origen, Variable) and otro.origen.origen.nombre == variable
            and otro.origen.nombre in roles
            and otro.nombre in atributos_de.get(otro.origen.nombre, {})
        ):
            return lado.nombre, otro
    return None


def _como_navegacion(nodo: Nodo, variable: str) -> Nodo:
    """`product.allInstances()->any(p | p = l.product).sale_price` es `l.product.sale_price`.

    Corrida 2 del OE4: el agente escribio la copia del precio con `allInstances()->any`, la
    derivacion no la reconocio y la tomo como un efecto sobre el producto (la venta cambiaba
    su precio de lista).
    """
    if not (isinstance(nodo, Navegacion) and not nodo.pre and isinstance(nodo.origen, Coleccion)):
        return nodo
    coleccion = nodo.origen
    llamada = coleccion.origen
    if not (
        coleccion.operacion == "any" and coleccion.iterador and isinstance(coleccion.argumento, Binaria)
        and coleccion.argumento.operador == "="
        and isinstance(llamada, Llamada) and llamada.nombre == "allInstances" and isinstance(llamada.origen, Variable)
    ):
        return nodo
    entidad = llamada.origen.nombre
    for a, b in ((coleccion.argumento.izquierda, coleccion.argumento.derecha),
                 (coleccion.argumento.derecha, coleccion.argumento.izquierda)):
        if (
            isinstance(a, Variable) and a.nombre == coleccion.iterador
            and isinstance(b, Navegacion) and not b.pre and b.nombre == entidad
            and isinstance(b.origen, Variable) and b.origen.nombre == variable
        ):
            return Navegacion(b, nodo.nombre)
    return nodo


def _renombrar(nodo: Nodo, de: str, a: str) -> Nodo:
    if isinstance(nodo, Variable):
        return Variable(a) if nodo.nombre == de else nodo
    if isinstance(nodo, Navegacion):
        return replace(nodo, origen=_renombrar(nodo.origen, de, a))
    if isinstance(nodo, Binaria):
        return replace(nodo, izquierda=_renombrar(nodo.izquierda, de, a), derecha=_renombrar(nodo.derecha, de, a))
    return nodo


def _calculados_de_invariantes(entidad: dict[str, Any], atributos: set[str]) -> list[Calculado]:
    calculados: list[Calculado] = []
    for invariante in entidad.get("invariantes", []) or []:
        try:
            arbol = analizar(invariante.get("ocl") or "")
        except ErrorOCL:
            continue
        if not (isinstance(arbol, Binaria) and arbol.operador == "="):
            continue
        for lado, otro in ((arbol.izquierda, arbol.derecha), (arbol.derecha, arbol.izquierda)):
            if (
                isinstance(lado, Navegacion)
                and not lado.pre
                and isinstance(lado.origen, Variable)
                and lado.origen.nombre == "self"
                and lado.nombre in atributos
                and _solo_atributos_propios(otro, atributos - {lado.nombre})
                and not any(c.nombre == lado.nombre for c in calculados)
            ):
                calculados.append(Calculado(lado.nombre, "", otro, invariante.get("origen_cim")))
                break
    return calculados


def _solo_atributos_propios(nodo: Nodo, atributos: set[str], variable: str = "self") -> bool:
    if isinstance(nodo, Literal):
        return True
    if isinstance(nodo, Navegacion):
        return (
            not nodo.pre
            and isinstance(nodo.origen, Variable)
            and nodo.origen.nombre == variable
            and nodo.nombre in atributos
        )
    if isinstance(nodo, Binaria) and nodo.operador in ("+", "-", "*", "/"):
        return (
            _solo_atributos_propios(nodo.izquierda, atributos, variable)
            and _solo_atributos_propios(nodo.derecha, atributos, variable)
        )
    return False


def lineas_de_la_cabecera(nodo: Nodo, entrada: str, elemento: str) -> Nodo:
    """En el alta de la cabecera, `self.sale_line` son las lineas de la entrada `lines` (corrida 2e del OE4).

    El agente escribio `self.sale_line->forAll(l | ...)` en lugar de `lines->forAll(l | ...)`; las dos
    dicen lo mismo de la venta nueva, y la derivacion solo reconocia la segunda.
    """
    from dataclasses import fields, is_dataclass

    if (
        isinstance(nodo, Coleccion) and nodo.iterador and isinstance(nodo.origen, Navegacion) and not nodo.origen.pre
        and nodo.origen.nombre == elemento
        and isinstance(nodo.origen.origen, Variable) and nodo.origen.origen.nombre == "self"
    ):
        # Solo como origen de un recorrido: `self.sale_line = lines` sigue siendo la asignacion.
        nodo = replace(nodo, origen=Variable(entrada))
    if not is_dataclass(nodo):
        return nodo
    cambios = {
        f.name: lineas_de_la_cabecera(getattr(nodo, f.name), entrada, elemento)
        for f in fields(nodo)
        if isinstance(getattr(nodo, f.name), Nodo)
    }
    return replace(nodo, **cambios) if cambios else nodo
