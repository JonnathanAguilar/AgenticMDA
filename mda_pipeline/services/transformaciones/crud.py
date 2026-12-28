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
        # Las bajas que ya escribio el modelo tambien chocan con el RESTRICT: se les suma lo que falte.
        for i, operacion in enumerate(operaciones):
            if operacion.get("entidad_propietaria") != ident or operacion.get("naturaleza") != "eliminacion":
                continue
            previas = [c for c in operacion.get("precondiciones", []) if not isinstance(c, dict) or c.get("ocl") != "true"]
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
    cambio = nuevas or operaciones != pim.get("operaciones", [])
    return {**pim, "operaciones": operaciones + nuevas} if cambio else pim
