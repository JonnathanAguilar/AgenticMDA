"""Cuenta en palabras, sin LLM, lo que cambio en una capa (M6f, chat unico).

El chat narra cada edicion manual para que el usuario vea en la misma conversacion que toco y que
propago el sistema. Es determinista.
"""

from __future__ import annotations

import re
from typing import Any

from schemas.state import LayerName

MAXIMO_LINEAS = 15

_VERBO = {"agregado": "Se agregó", "eliminado": "Se quitó", "modificado": "Cambió"}
_INDICE = re.compile(r"\[(\d+)\]")
_IDENTIDAD = re.compile(r"\[(?:identificador|id|ruta|nombre|origen_pim)=([^\]]+)\]")
# Una ruta del diff, en piezas: un campo, la identidad de un elemento o su posicion.
_PIEZA = re.compile(r"\[(?:identificador|id|ruta|nombre|origen_pim)=(?P<id>[^\]]+)\]|\[(?P<indice>\d+)\]|(?P<campo>[^.\[\]]+)")

# Un elemento de cada lista, para decir «se agregó un criterio de aceptación a RF-04».
_UNO_DE = {
    "requisitos_funcionales": "un requisito funcional",
    "requisitos_no_funcionales": "un requisito no funcional",
    "criterios_aceptacion": "un criterio de aceptación",
    "historias_usuario": "una historia",
    "reglas_negocio": "una regla",
    "preguntas": "una pregunta",
    "opciones_sugeridas": "una opción sugerida",
    "responsabilidades": "una responsabilidad",
    "otros_actores": "un actor",
    "terminos_glosario": "un término",
    "glosario": "un término del glosario",
    "actores": "un actor",
    "entidades": "una entidad",
    "atributos": "un atributo",
    "operaciones": "una operación",
    "entradas": "una entrada",
    "precondiciones": "una precondición",
    "postcondiciones": "una postcondición",
    "invariantes": "una invariante",
    "relaciones": "una relación",
    "resultado": "un campo del resultado",
    "identificador_natural": "un atributo del identificador natural",
    "valores_admitidos": "un valor admitido",
    "fuera_de_alcance": "una exclusión",
    "estrategias": "una estrategia",
}
# Un campo, con su artículo: «cambió la respuesta de PA-03».
_EL_CAMPO = {
    "respuesta": "la respuesta",
    "pregunta": "la pregunta",
    "enunciado": "el enunciado",
    "descripcion": "la descripción",
    "nombre": "el nombre",
    "texto": "el texto",
    "ocl": "el OCL",
    "tipo_logico": "el tipo",
    "obligatorio": "«obligatorio»",
    "valor_inicial": "el valor inicial",
    "categoria": "la categoría",
    "criterio_medible": "el criterio medible",
    "actor": "el actor",
    "termino": "el término",
    "definicion": "la definición",
    "naturaleza": "la naturaleza",
    "cardinalidad": "la cardinalidad",
    "origen": "el origen",
    "destino": "el destino",
    "resumen": "el resumen",
    "dominio": "el dominio",
    "estilo_elegido": "el estilo elegido",
    "activa": "«activa»",
    "motivo": "el motivo",
    "actividad": "la actividad",
    "en_alcance": "«en el alcance»",
}

# Nombres de las secciones de cada artefacto, como los entiende el usuario.
_SECCIONES = {
    "requisitos_funcionales": "requisitos funcionales",
    "requisitos_no_funcionales": "requisitos no funcionales",
    "fuera_de_alcance": "fuera del alcance",
    "alcance_del_negocio": "alcance del negocio",
    "historias_usuario": "historias",
    "reglas_negocio": "reglas",
    "criterios_aceptacion": "criterios de aceptación",
    "entidades": "entidades",
    "atributos": "atributos",
    "operaciones": "operaciones",
    "entradas": "entradas",
    "precondiciones": "precondiciones",
    "postcondiciones": "postcondiciones",
    "invariantes": "invariantes",
    "relaciones": "relaciones",
    "resultado": "resultado",
    "identificador_natural": "identificador natural",
    "tablas": "tablas",
    "columnas": "columnas",
    "marcas": "marcas",
    "tacticas": "tácticas",
}


def ruta_legible(ruta: str) -> str:
    """'operaciones[identificador=OP-03].precondiciones[0].ocl' -> 'operaciones > OP-03 > precondiciones > 1 > ocl'."""
    texto = _IDENTIDAD.sub(lambda m: f".{m.group(1)}", ruta)
    texto = _INDICE.sub(lambda m: f".{int(m.group(1)) + 1}", texto)
    partes = [p for p in texto.split(".") if p]
    return " > ".join(_SECCIONES.get(p, p) for p in partes) or "el artefacto"


def frase(cambio: dict[str, str]) -> str:
    """Un cambio del diff en una frase, por ejemplo 'Se agrego un criterio de aceptacion a RF-04'.

    Se cuenta respecto del ultimo elemento con identidad (RF-04, OP-03...).
    """
    tipo = cambio.get("tipo", "modificado")
    piezas = [
        ("id", m.group("id")) if m.group("id") else ("indice", int(m.group("indice"))) if m.group("indice") else ("campo", m.group("campo"))
        for m in _PIEZA.finditer(cambio.get("ruta", ""))
    ]
    verbo = _VERBO.get(tipo, "Cambió")
    ultimo_id = max((i for i, (clase, _) in enumerate(piezas) if clase == "id"), default=None)
    if ultimo_id is None:
        # Sin un elemento con identidad: el campo, y donde esta si no es de primer nivel.
        campo = next((valor for clase, valor in reversed(piezas) if clase == "campo"), "")
        nombre = _EL_CAMPO.get(campo, f"«{_SECCIONES.get(campo, campo)}»")
        prefijo = cambio.get("ruta", "").rsplit(".", 1)[0] if "." in cambio.get("ruta", "") else ""
        return f"{verbo} {nombre}" + (f" ({ruta_legible(prefijo)})" if prefijo else "") + "."
    duenio = piezas[ultimo_id][1]
    resto = piezas[ultimo_id + 1:]
    lista = piezas[ultimo_id - 1][1] if ultimo_id > 0 and piezas[ultimo_id - 1][0] == "campo" else ""
    if not resto:
        # El elemento entero: se agregó o se quitó un requisito, una operación...
        seccion = _SECCIONES.get(lista, lista)
        return f"{verbo} {duenio}" + (f" ({seccion})" if seccion and tipo != "modificado" else "") + "."
    if resto[-1][0] == "indice" and len(resto) >= 2 and resto[-2][0] == "campo":
        campo, numero = resto[-2][1], resto[-1][1] + 1
        uno = _UNO_DE.get(campo, f"un elemento de «{_SECCIONES.get(campo, campo)}»")
        if tipo == "agregado":
            return f"Se agregó {uno} a {duenio}."
        if tipo == "eliminado":
            return f"Se quitó {uno} de {duenio}."
        return f"Cambió {_definido(uno)} n.º {numero} de {duenio}."
    campo = next((valor for clase, valor in reversed(resto) if clase == "campo"), "")
    nombre = _EL_CAMPO.get(campo, f"«{_SECCIONES.get(campo, campo)}»")
    # Dentro de un elemento de una lista: «el OCL de la precondición n.º 1 de OP-03».
    dentro = ""
    for i in range(len(resto) - 1):
        if resto[i][0] == "campo" and resto[i + 1][0] == "indice" and resto[i][1] != campo:
            dentro = f" de {_definido(_UNO_DE.get(resto[i][1], 'un elemento'))} n.º {resto[i + 1][1] + 1}"
    preposicion = "a" if tipo == "agregado" else "de"
    return f"{verbo} {nombre}{dentro} {preposicion} {duenio}."


def _definido(uno: str) -> str:
    """'un criterio de aceptación' -> 'el criterio de aceptación'."""
    articulo, _, resto = uno.partition(" ")
    return f"{ {'un': 'el', 'una': 'la'}.get(articulo, articulo)} {resto}".strip()


def _lineas_de(cambios: list[dict[str, str]]) -> list[str]:
    return [frase(c) for c in cambios]


def _recortar(lineas: list[str]) -> list[str]:
    if len(lineas) <= MAXIMO_LINEAS:
        return lineas
    return lineas[:MAXIMO_LINEAS] + [f"… y {len(lineas) - MAXIMO_LINEAS} cambios más."]


def narrar_edicion(capa: LayerName | str, antes: dict[str, Any] | None, despues: dict[str, Any] | None) -> list[str]:
    """Los cambios de una edicion manual, una linea por cambio.

    En el PIM, un atributo renombrado se cuenta como refactorizacion.
    """
    from graph.revision import diferencias

    capa = LayerName(capa)
    antes, despues = antes or {}, despues or {}
    lineas: list[str] = []
    base = antes
    if capa is LayerName.PIM:
        from services.transformaciones.refactorizar import detectar_renombres, propagar_renombres, renombrar_atributo

        for entidad, viejo, nuevo in detectar_renombres(antes, despues):
            try:
                hecho = renombrar_atributo(base, entidad, viejo, nuevo)
            except ValueError:
                continue
            base = hecho.pim
            lineas += hecho.cambios
        # Lo demas se compara con la edicion YA propagada: si no, lo que propago el sistema
        # (el OCL, los campos del resultado) se contaria otra vez, y al reves.
        despues = propagar_renombres(antes, despues).pim
    if capa is LayerName.PSM:
        lineas += _narrar_marcas(antes.get("marcas") or {}, despues.get("marcas") or {})
        # Lo demas del PSM se deriva de las marcas: contarlo seria repetir.
        return _recortar(lineas)
    # Un campo vacío que el esquema completó por defecto (un artefacto anterior a ese campo)
    # no es un cambio de nadie: se compara sin vacíos.
    lineas += _lineas_de(diferencias(_sin_vacios(base), _sin_vacios(despues)))
    return _recortar(lineas)


def _sin_vacios(valor: Any) -> Any:
    """El artefacto sin las claves cuyo valor es nulo o vacío (None, '', [], {})."""
    if isinstance(valor, dict):
        limpio = {k: _sin_vacios(v) for k, v in valor.items()}
        return {k: v for k, v in limpio.items() if v not in (None, "", [], {})}
    if isinstance(valor, list):
        return [_sin_vacios(v) for v in valor]
    return valor


def _narrar_marcas(antes: dict[str, Any], despues: dict[str, Any]) -> list[str]:
    lineas: list[str] = []
    for clave, marca in sorted((despues.get("columnas") or {}).items()):
        if (antes.get("columnas") or {}).get(clave) != marca:
            detalle = marca.get("tipo_sql") or ""
            if marca.get("longitud"):
                detalle += f"({marca['longitud']})"
            elif marca.get("precision"):
                detalle += f"({marca['precision']})"
            lineas.append(f"Fijaste el tipo de {clave} en {detalle}.")
    for clave in sorted(set(antes.get("columnas") or {}) - set(despues.get("columnas") or {})):
        lineas.append(f"Quitaste la marca de {clave}: vuelve al tipo derivado del PIM.")
    for clave, marca in sorted((despues.get("claves") or {}).items()):
        if (antes.get("claves") or {}).get(clave) != marca:
            lineas.append(f"Al borrar, {clave} ahora hace {marca.get('al_borrar')}.")
    for clave in sorted(set(despues.get("tacticas_retiradas") or []) - set(antes.get("tacticas_retiradas") or [])):
        rnf, _, tactica = clave.partition(":")
        lineas.append(f"Retiraste la tactica {tactica.replace('_', ' ')} de {rnf}.")
    return lineas


def narrar_reparacion(reparacion: dict[str, Any]) -> str:
    """Por que el CODE vuelve a la revision: la Macro-QA devolvio cuerpos del LLM (M4)."""
    operaciones = reparacion.get("operaciones") or []
    cuantos = "1 cuerpo escrito por el LLM falló" if len(operaciones) == 1 else f"{len(operaciones)} cuerpos escritos por el LLM fallaron"
    return (
        f"La Macro-QA probó el sistema (ronda {reparacion.get('ronda')}: {reparacion.get('conformes')} de "
        f"{reparacion.get('rutas')} rutas conformes) y {cuantos}: {', '.join(operaciones)}. El agente de código "
        "los rehízo; revísalos antes de volver a probar."
    )


def narrar_decision(
    capa: LayerName | str, decision: str, comentario: str | None = None, reparacion: dict[str, Any] | None = None
) -> str:
    """La linea de la bitacora del chat para una decision de revision."""
    capa = LayerName(capa).value
    tras = f" con los cuerpos rehechos tras la ronda {reparacion.get('ronda')} de la Macro-QA" if reparacion else ""
    if decision == "aprobar":
        return f"Aprobaste {capa}{tras}."
    if decision == "editar":
        return f"Editaste {capa} y la aprobaste{tras}."
    if decision == "regenerar":
        return f"Pediste regenerar {capa}: {comentario or ''}".strip()
    return f"{decision} en {capa}."
