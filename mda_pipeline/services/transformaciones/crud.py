"""Gestion basica de los catalogos (patron P1): refinamiento determinista PIM -> PIM (reunion 03).

En la reunion del 24-oct los tutores notaron que faltaba el CRUD de productos: el modelo solo
escribe las operaciones que piden las historias, y una historia de venta no pide modificar un
cliente. Toda aplicacion de gestion necesita administrar sus catalogos, asi que se completan
sin LLM, con la misma forma que el modelo usa para las suyas.

Una entidad es un catalogo (maestra) si otra entidad la referencia y no es:
    - una linea de documento (llega como elemento de una entrada lista),
    - la cabecera de un documento (alguna de sus operaciones recibe una lista),
    - un movimiento (su alta cambia otra cosa: alguna postcondicion de su creacion usa @pre).

A cada catalogo se le agrega lo que le falte de: alta, listado, consulta, modificacion y
baja. La baja es fisica con RESTRICT: la base no deja borrar lo que un documento usa. Si el
modelo ya escribio una accion de baja logica (desactivar), no se agrega la baja. Los cuerpos
de estas operaciones salen de plantillas y del OCL, nunca del LLM.
"""

from __future__ import annotations

import re
from typing import Any

from services.transformaciones.pim_a_psm import claves_foraneas

PREFIJO = "Gestion basica del catalogo (patron P1, derivada):"
_DESACTIVAR = re.compile(r"^(deactivate|disable|archive|inactivate|retire)_")
NATURALEZAS = ("creacion", "listado", "consulta", "actualizacion", "eliminacion")


def _plural(nombre: str) -> str:
    if nombre.endswith("y") and not nombre.endswith(("ay", "ey", "oy", "uy")):
        return nombre[:-1] + "ies"
    if nombre.endswith(("s", "x", "ch", "sh")):
        return nombre + "es"
    return nombre + "s"


def maestras(pim: dict[str, Any]) -> list[str]:
    """Los catalogos del PIM, en el orden de sus entidades."""
    claves = claves_foraneas(pim)
    referenciadas = {destino for por_destino in claves.values() for destino in por_destino}
    lineas, cabeceras, movimientos = set(), set(), set()
    for operacion in pim.get("operaciones", []):
        propia = operacion.get("entidad_propietaria")
        for entrada in operacion.get("entradas", []):
            if entrada.get("tipo_logico") == "lista":
                cabeceras.add(propia)
                if entrada.get("tipo_elemento"):
                    lineas.add(entrada["tipo_elemento"])
        if operacion.get("naturaleza") == "creacion" and any(
            "@pre" in (c if isinstance(c, str) else c.get("ocl") or "") for c in operacion.get("postcondiciones", [])
        ):
            movimientos.add(propia)
    return [
        e["identificador"]
        for e in pim.get("entidades", [])
        if e["identificador"] in referenciadas
        and e["identificador"] not in lineas | cabeceras | movimientos
    ]


def _historia(pim: dict[str, Any], cim: dict[str, Any] | None, entidad: str) -> str | None:
    """La historia a la que se traza la gestion: la de una operacion propia, o la de una que la usa."""
    operaciones = pim.get("operaciones", [])
    propia = next((o for o in operaciones if o.get("entidad_propietaria") == entidad), None)
    if propia:
        return propia.get("origen_cim")
    usa = next(
        (o for o in operaciones
         if any(e.get("nombre") == f"{entidad}_id" or e.get("tipo_elemento") == entidad for e in o.get("entradas", []))),
        None,
    )
    if usa:
        return usa.get("origen_cim")
    historias = (cim or {}).get("historias_usuario") or []
    return historias[0]["identificador"] if historias else (operaciones[0].get("origen_cim") if operaciones else None)


def _entrada(nombre: str, tipo: str, obligatorio: bool, descripcion: str) -> dict[str, Any]:
    return {"nombre": nombre, "tipo_logico": tipo, "obligatorio": obligatorio, "descripcion": descripcion,
            "tipo_elemento": None, "coincidencia": None}


def _datos(entidad: dict[str, Any], foraneas: dict[str, tuple[str, bool]]) -> list[dict[str, Any]]:
    """Las entradas de un alta o una modificacion: los atributos propios sin valor inicial y las referencias."""
    entradas = [
        _entrada(a["nombre"], a["tipo_logico"], bool(a.get("obligatorio")), a.get("descripcion") or a["nombre"])
        for a in entidad.get("atributos", [])
        if a.get("tipo_logico") not in ("referencia", "lista") and a.get("valor_inicial") is None
        and a["nombre"] != "id"  # la clave la asigna la plataforma
    ]
    propias = {e["nombre"] for e in entradas}
    for destino, (columna, obligatoria) in foraneas.items():
        if columna not in propias:
            entradas.append(_entrada(columna, "referencia", obligatoria, f"Referencia a {destino}."))
    return entradas


def _asignaciones(entradas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {"ocl": f"self.{e['nombre'][:-3]} = {e['nombre']}" if e["tipo_logico"] == "referencia"
         else f"self.{e['nombre']} = {e['nombre']}",
         "texto": f"Queda guardado el valor de {e['nombre']}."}
        for e in entradas
    ]


def _canonico(ocl: str) -> str:
    """El OCL sin espacios y con la variable del iterador renombrada: p.category y x.category son lo mismo."""
    ocl = re.sub(r"\s+", "", ocl or "")
    for variable in set(re.findall(r"->\w+\((\w+)\|", ocl)):
        ocl = re.sub(rf"\b{variable}\b", "x", ocl)
    return ocl


_SIN_CONDICION = [{"ocl": "true", "texto": "No requiere condiciones previas."}]


def _operacion(
    numero: int, nombre: str, naturaleza: str, entidad: str, historia: str, descripcion: str,
    entradas: list[dict[str, Any]], post: list[dict[str, Any]], salida: str, coleccion: bool = False,
    pre: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "identificador": f"OP-{numero:02d}", "nombre": nombre, "naturaleza": naturaleza,
        "entidad_propietaria": entidad, "origen_cim": historia, "otras_historias": [],
        "descripcion": f"{PREFIJO} {descripcion}", "entradas": entradas,
        "precondiciones": pre or list(_SIN_CONDICION), "postcondiciones": post, "resultado": [],
        "salida": salida, "salida_es_coleccion": coleccion,
    }


def completar_crud(pim: dict[str, Any], cim: dict[str, Any] | None = None) -> dict[str, Any]:
    """El PIM con la gestion basica de cada catalogo. Idempotente: no repite lo que ya hay."""
    operaciones = list(pim.get("operaciones", []))
    entidades = {e["identificador"]: e for e in pim.get("entidades", [])}
    foraneas = claves_foraneas(pim)
    nombres = {o.get("nombre") for o in operaciones}
    numero = max((int(m.group(1)) for o in operaciones if (m := re.match(r"OP-(\d+)$", o.get("identificador", "")))),
                 default=0)
    nuevas: list[dict[str, Any]] = []
    for ident in maestras(pim):
        propias = [o for o in operaciones if o.get("entidad_propietaria") == ident]
        tiene = {o.get("naturaleza") for o in propias}
        if any(_DESACTIVAR.match(o.get("nombre", "")) for o in propias):
            tiene.add("eliminacion")  # baja logica que ya escribio el modelo
        historia = _historia(pim, cim, ident)
        if historia is None:
            continue
        datos = _datos(entidades[ident], foraneas.get(ident, {}))
        # La baja exige que ningun documento use el registro: la base ya lo impide (RESTRICT),
        # y declararlo en el PIM hace que ese rechazo sea una regla trazable y no un defecto.
        sin_uso = [
            {"ocl": f"{otra}.allInstances()->select(x | x.{columna[:-3]} = self)->isEmpty()",
             "texto": f"Ningun registro de {otra} usa este {ident}."}
            for otra, por_destino in foraneas.items() if otra != ident
            for destino, (columna, _) in por_destino.items() if destino == ident and columna.endswith("_id")
        ]
        # Las bajas fisicas que ya escribio el modelo tambien chocan con el RESTRICT: se les suma
        # lo que falte. Una baja logica (desactivar) no borra la fila y conserva su historial:
        # exigirle que nadie la use impedia dar de baja un producto ya vendido (N1, OE4).
        guardas_sin_uso = {_canonico(c["ocl"]) for c in sin_uso}
        for i, operacion in enumerate(operaciones):
            if operacion.get("entidad_propietaria") != ident or operacion.get("naturaleza") != "eliminacion":
                continue
            previas = [c for c in operacion.get("precondiciones", []) if not isinstance(c, dict) or c.get("ocl") != "true"]
            if es_baja_logica(operacion):
                sin_guardas = [c for c in previas if _canonico(_ocl(c)) not in guardas_sin_uso]
                if len(sin_guardas) != len(previas):
                    operaciones[i] = {**operacion, "precondiciones": sin_guardas or list(_SIN_CONDICION)}
                continue
            declaradas = {_canonico(c.get("ocl") if isinstance(c, dict) else c) for c in previas}
            faltan = [c for c in sin_uso if _canonico(c["ocl"]) not in declaradas]
            if faltan:
                operaciones[i] = {**operacion, "precondiciones": previas + faltan}
        clave = _entrada(f"{ident}_id", "referencia", True, f"Identificador del registro de {ident}.")
        plan = {
            "creacion": (f"register_{ident}", f"Registra un {ident} nuevo.", datos, _asignaciones(datos),
                         f"El {ident} registrado.", False),
            "listado": (f"list_{_plural(ident)}", f"Devuelve todos los registros de {ident}.", [],
                        [{"ocl": f"result->forAll(x | {ident}.allInstances()->includes(x))",
                          "texto": f"Se devuelven todos los registros de {ident}."}],
                        f"Lista de {ident}.", True),
            "consulta": (f"get_{ident}", f"Devuelve un {ident} por su identificador.", [clave],
                         [{"ocl": "result = self", "texto": f"Se devuelve el {ident} pedido."}],
                         f"El {ident} pedido.", False),
            "actualizacion": (f"update_{ident}", f"Modifica los datos de un {ident}.", [clave, *datos],
                              _asignaciones(datos), f"El {ident} modificado.", False),
            "eliminacion": (f"delete_{ident}", f"Da de baja un {ident} que ningun documento usa.", [clave],
                            [{"ocl": f"{ident}.allInstances()->excludes(self)",
                              "texto": f"El {ident} deja de existir."}],
                            "Confirmacion de la baja.", False),
        }
        for naturaleza in NATURALEZAS:
            if naturaleza in tiene:
                continue
            nombre, descripcion, entradas, post, salida, coleccion = plan[naturaleza]
            if naturaleza in ("creacion", "actualizacion") and not post:
                continue  # sin datos que guardar no hay alta ni modificacion que derivar
            if nombre in nombres:
                continue
            numero += 1
            nombres.add(nombre)
            nuevas.append(_operacion(numero, nombre, naturaleza, ident, historia, descripcion,
                                     entradas, post, salida, coleccion,
                                     pre=sin_uso if naturaleza == "eliminacion" else None))
    # Los documentos y movimientos (ventas, compras, devoluciones) se registran y se consultan
    # uno a uno, pero nadie podia verlos juntos (F10, OE4): cada uno gana su listado.
    lineas = {
        e.get("tipo_elemento") for o in operaciones for e in o.get("entradas", []) if e.get("tipo_logico") == "lista"
    }
    catalogos = set(maestras(pim))
    for ident in entidades:
        if ident in catalogos or ident in lineas:
            continue
        propias = [o for o in operaciones + nuevas if o.get("entidad_propietaria") == ident]
        if not any(o.get("naturaleza") == "creacion" for o in propias):
            continue
        if any(o.get("naturaleza") == "listado" and not any(e.get("obligatorio", True) for e in o.get("entradas", []))
               for o in propias):
            continue
        nombre = f"list_{_plural(ident)}"
        historia = _historia(pim, cim, ident)
        if nombre in nombres or historia is None:
            continue
        numero += 1
        nombres.add(nombre)
        nuevas.append(_operacion(
            numero, nombre, "listado", ident, historia, f"Devuelve todos los registros de {ident}.", [],
            [{"ocl": f"result->forAll(x | {ident}.allInstances()->includes(x))",
              "texto": f"Se devuelven todos los registros de {ident}."}],
            f"Lista de {ident}.", True,
        ))
    todas = exigir_activas({**pim, "operaciones": operaciones + nuevas}, cim)
    cambio = nuevas or todas != pim.get("operaciones", [])
    return {**pim, "operaciones": todas} if cambio else pim


def _ocl(condicion: Any) -> str:
    return condicion if isinstance(condicion, str) else (condicion.get("ocl") or "")


# El estado con que queda la fila: un texto ('inactivo') o un booleano (is_active = false).
_ESTADO_FINAL = re.compile(r"\bself\.(\w+)\s*=\s*(?:'([^']+)'|(true|false)\b)")


def _literal(valor: str) -> str:
    return valor if valor in ("true", "false") else f"'{valor}'"


def es_baja_logica(operacion: dict[str, Any]) -> bool:
    """Una baja que deja la fila con otro estado en vez de borrarla (desactivar)."""
    if operacion.get("naturaleza") != "eliminacion":
        return False
    posts = " ".join(_ocl(c) for c in operacion.get("postcondiciones", []))
    if "excludes(self)" in posts:
        return False
    return bool(_DESACTIVAR.match(operacion.get("nombre", "")) or _ESTADO_FINAL.search(posts))


def estados_de_baja(pim: dict[str, Any]) -> dict[str, tuple[str, str]]:
    """entidad -> (atributo, valor activo) de las entidades que tienen una baja logica.

    El valor activo es el valor inicial del atributo que la baja cambia: el estado con que
    nace la fila ('activo') y que la baja le quita ('inactivo').
    """
    atributos = {
        e["identificador"]: {a["nombre"]: a for a in e.get("atributos", [])} for e in pim.get("entidades", [])
    }
    estados: dict[str, tuple[str, str]] = {}
    for operacion in pim.get("operaciones", []):
        if not es_baja_logica(operacion):
            continue
        entidad = operacion.get("entidad_propietaria")
        posts = " ".join(_ocl(c) for c in operacion.get("postcondiciones", []))
        for nombre, texto, booleano in _ESTADO_FINAL.findall(posts):
            final = texto or booleano
            atributo = atributos.get(entidad, {}).get(nombre)
            inicial = (atributo or {}).get("valor_inicial")
            if booleano and inicial is not None:
                inicial = str(inicial).lower()
            if atributo and inicial and inicial != final and inicial in (atributo.get("valores_admitidos") or [inicial]):
                estados[entidad] = (nombre, inicial)
                break
    return estados


def exigir_activas(pim: dict[str, Any], cim: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Las altas que usan una fila con baja logica exigen que siga activa (F7, OE4).

    En la primera corrida del OE4 se vendio un producto dado de baja: la baja cambiaba su
    estado, pero ninguna operacion lo consultaba. Cada alta que recibe la referencia (o la
    recibe en sus lineas) gana la precondicion; es una consecuencia del propio PIM, no una
    regla nueva: la baja existe para que la fila deje de usarse.
    """
    estados = estados_de_baja(pim)
    operaciones = list(pim.get("operaciones", []))
    if not estados:
        return operaciones
    entidades = {e["identificador"] for e in pim.get("entidades", [])}
    # (elemento de lista, entidad referenciada) de las relaciones muchos_a_uno.
    destinos = {
        (r.get("origen"), r.get("destino"))
        for r in pim.get("relaciones", [])
        if str(r.get("cardinalidad")) in ("muchos_a_uno", "uno_a_uno")
    }
    terminos = pim.get("terminos") or {
        t.get("identificador"): t.get("termino") for t in (cim or {}).get("glosario", []) if t.get("termino")
    }
    for i, operacion in enumerate(operaciones):
        if operacion.get("naturaleza") != "creacion":
            continue
        nuevas = []
        declaradas = " ".join(_ocl(c) for c in operacion.get("precondiciones", []))
        for entidad, (atributo, activo) in estados.items():
            if entidad == operacion.get("entidad_propietaria"):
                continue
            nombre = (terminos.get(entidad) or entidad).lower()
            for entrada in operacion.get("entradas", []):
                ocl = None
                if entrada.get("nombre") == f"{entidad}_id" and str(entrada.get("tipo_logico")) == "referencia":
                    ocl = f"{entidad}.allInstances()->any(x | x = {entrada['nombre']}).{atributo} = {_literal(activo)}"
                    if not entrada.get("obligatorio", True):
                        ocl = f"{entrada['nombre']} = null or {ocl}"
                elif (
                    str(entrada.get("tipo_logico")) == "lista"
                    and entrada.get("tipo_elemento") in entidades
                    and (entrada["tipo_elemento"], entidad) in destinos
                ):
                    ocl = (
                        f"{entrada['nombre']}->forAll(l | {entidad}.allInstances()->any(x | x = l.{entidad})"
                        f".{atributo} = {_literal(activo)})"
                    )
                if ocl is None or re.search(
                    rf"\b{re.escape(entidad)}\.allInstances\(\).*\.{atributo}\s*=\s*{re.escape(_literal(activo))}", declaradas
                ):
                    continue
                nuevas.append({"ocl": ocl, "texto": f"No se puede usar un {nombre} dado de baja."})
        if nuevas:
            operaciones[i] = {**operacion, "precondiciones": list(operacion.get("precondiciones", [])) + nuevas}
    return operaciones
