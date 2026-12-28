"""Modelo del frontend generado: lo que interpreta la app React (ADR-021).

El frontend es una app React generica, compilada una sola vez. Se arma a partir de este modelo
(entidades con campos, operaciones y menus), que se deduce del PSM.
"""

from __future__ import annotations

import re
from typing import Any

from services.etiquetas import etiqueta_de_campo, terminos_de
from services.m2t_filtros import envia_por_query, tipo_python_logico
from services.m2t_service import columnas_para_tipos, indexar, resolver_tipo_campo

_PARAMETRO_RUTA = re.compile(r"{(\w+)}")

# Anotacion de Python -> tipo de control de la interfaz.
_TIPO_UI = {
    "str": "texto",
    "int": "entero",
    "Decimal": "decimal",
    "bool": "booleano",
    "date": "fecha",
    "datetime": "fecha_hora",
    "Mes": "mes",
    "UUID": "texto",
    "dict": "json",
}


def _tipo_ui(anotacion: str) -> str:
    if anotacion.startswith("list["):
        return "lista"
    return _TIPO_UI.get(anotacion, "texto")


def _valores_admitidos(pim: dict[str, Any], entidad: str, campo: str) -> list[str]:
    """Opciones de un campo de enumeracion, buscando primero en su propia entidad."""
    entidades = sorted(pim.get("entidades", []), key=lambda e: e.get("identificador") != entidad)
    for ent in entidades:
        for atributo in ent.get("atributos", []):
            if atributo.get("nombre") == campo and atributo.get("valores_admitidos"):
                return list(atributo["valores_admitidos"])
    return []


def _plano(texto: str) -> str:
    import unicodedata

    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn").casefold()


def _palabras_con_tilde(cim: dict[str, Any] | None) -> dict[str, str]:
    """Las palabras del CIM que llevan tilde, por su forma sin tilde: 'galon' -> 'galón' (F13)."""
    if not cim:
        return {}
    textos = [r.get("enunciado", "") for r in cim.get("reglas_negocio", [])]
    textos += [c for h in cim.get("historias_usuario", []) for c in h.get("criterios_aceptacion", [])]
    palabras = {p for t in textos for p in re.findall(r"\w+", t.lower())}
    return {_plano(p): p for p in palabras if _plano(p) != p}


def _descripcion_de_salida(operacion: dict[str, Any], campo: str) -> str:
    """La descripcion de un campo de 'resultado' (un total, una ganancia)."""
    return next((r.get("descripcion", "") for r in operacion.get("resultado", []) if r.get("nombre") == campo), "")


def _python_de_sql(tipo_sql: str) -> str:
    from services.m2t_filtros import tipo_python_sql

    return tipo_python_sql(tipo_sql)


def _descripcion(pim: dict[str, Any], operacion: dict[str, Any], entidad: str, campo: str) -> str:
    for entrada in operacion.get("entradas", []):
        if entrada["nombre"] == campo:
            return entrada.get("descripcion", "")
    for ent in pim.get("entidades", []):
        if ent.get("identificador") == entidad:
            for atributo in ent.get("atributos", []):
                if atributo["nombre"] == campo:
                    return atributo.get("descripcion", "")
    return ""


def _listados(
    psm: dict[str, Any], indices: dict[str, Any], pim: dict[str, Any] | None = None
) -> dict[str, dict[str, Any]]:
    """La ruta de listado de cada entidad: un GET de coleccion sin entradas obligatorias.

    Es la que la interfaz usa para llenar el selector de una referencia a esa entidad.
    """
    listados: dict[str, dict[str, Any]] = {}
    for ruta in psm.get("rutas", []):
        operacion = indices["operaciones"].get(ruta["origen_pim"], {})
        if ruta["metodo"] != "GET" or not operacion.get("salida_es_coleccion"):
            continue
        if _PARAMETRO_RUTA.search(ruta["ruta"]):
            continue
        obligatorias = {
            e["nombre"] for e in operacion.get("entradas", []) if e.get("obligatorio", True)
        }
        if obligatorias & set(ruta.get("esquema_entrada", [])):
            continue
        entidad = operacion.get("entidad_propietaria", "")
        salida = ruta.get("esquema_salida", [])
        # Sin `id` el listado no sirve para elegir una fila (C6): el campo queda libre.
        if entidad in listados or "id" not in salida:
            continue
        valor = "id"
        etiqueta = next(
            (c for c in salida if c != valor and any(p in c for p in ("name", "nombre", "number", "code", "title"))),
            next((c for c in salida if c != valor), valor),
        )
        # F13 (OE4): la camiseta aparecia como «Camiseta (#3)», sin talla ni color. La fila se
        # nombra con su identificador natural, que es lo que la distingue de las demas.
        natural = next(
            (e.get("identificador_natural") or [] for e in (pim or {}).get("entidades", [])
             if e.get("identificador") == entidad),
            [],
        )
        campos_etiqueta = [c for c in natural if c in salida] or [etiqueta]
        listados[entidad] = {
            "ruta": ruta["ruta"], "campo_valor": valor, "campo_etiqueta": campos_etiqueta[0],
            "campos_etiqueta": campos_etiqueta,
        }
    return listados


def _cabeceras_de_lineas(psm: dict[str, Any], indices: dict[str, Any], listados: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Entidad de linea -> como elegirla desde su cabecera (F10): la venta y luego una de sus lineas."""
    cabeceras: dict[str, dict[str, Any]] = {}
    for ruta in psm.get("rutas", []):
        operacion = indices["operaciones"].get(ruta["origen_pim"], {})
        if ruta["metodo"] != "GET" or not ruta.get("detalles"):
            continue
        parametros = _PARAMETRO_RUTA.findall(ruta["ruta"])
        cabecera = operacion.get("entidad_propietaria", "")
        if len(parametros) != 1 or cabecera not in listados:
            continue
        for detalle in ruta["detalles"]:
            cabeceras.setdefault(detalle["entidad"], {
                **listados[cabecera], "entidad": cabecera, "consulta": ruta["ruta"],
                "parametro": parametros[0], "campo_lineas": detalle["campo"],
            })
    return cabeceras


def _referencia(
    campo: str,
    entidades: set[str],
    listados: dict[str, dict[str, Any]],
    cabeceras: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """`product_id` -> referencia a la entidad `product`, con su listado si existe."""
    if not campo.endswith("_id"):
        return None
    entidad = campo[: -len("_id")]
    if entidad not in entidades:
        return None
    referencia = {"entidad": entidad, **listados.get(entidad, {})}
    if entidad not in listados and entidad in (cabeceras or {}):
        # F10 (OE4): la linea de una venta se elige desde la venta, no por su numero interno.
        referencia["cabecera"] = cabeceras[entidad]
    return referencia


def _elementos_del_contrato(
    operacion: dict[str, Any],
    entrada: dict[str, Any],
    pim: dict[str, Any],
    psm: dict[str, Any],
    entidades: set[str],
    listados: dict[str, Any],
    validaciones: dict[str, dict[str, dict[str, Any]]],
    terminos: dict[str, str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]] | None:
    """Campos y formulas de cada linea de una lista, con el mismo contrato que la API (C2, C6)."""
    from services.transformaciones.detalle import elemento_de

    contrato = elemento_de(operacion, entrada, pim, psm)
    if contrato is None:
        return None
    reglas = validaciones.get(contrato.tabla or "", {})
    terminos = terminos or terminos_de(None, pim)
    campos = []
    for campo in contrato.campos:
        tipo = "entero" if campo.origen == "foranea" else _tipo_ui(tipo_python_logico(campo.tipo_logico))
        campos.append({
            "nombre": campo.nombre,
            "tipo": tipo,
            "obligatorio": campo.obligatorio,
            "opciones": _valores_admitidos(pim, contrato.entidad, campo.nombre),
            "descripcion": campo.nota or _descripcion(pim, {}, contrato.entidad, campo.nombre),
            "referencia": (
                _referencia(campo.nombre, entidades, listados)
                if campo.origen == "foranea" and campo.nombre.endswith("_id")
                else None
            ),
            "validacion": reglas.get(campo.nombre) or None,
            # Si falta, el sistema lo copia de la fila referenciada (el precio del producto).
            "copia_de": (
                {"foranea": campo.foranea, "atributo": campo.atributo_referenciado}
                if campo.origen == "de_referencia"
                else None
            ),
            "etiqueta": etiqueta_de_campo(
                campo.nombre, _descripcion(pim, {}, contrato.entidad, campo.nombre), terminos
            ),
        })
    # F2/F3 (OE4): el precio y el costo vigentes los pone el sistema; la pantalla los muestra
    # (para ver el importe) pero no los pide.
    for calculado in contrato.calculados:
        copia = _copia_de(calculado, contrato)
        if copia is None:
            continue
        campos.append({
            "nombre": calculado.nombre,
            "tipo": "decimal",
            "obligatorio": False,
            "opciones": [],
            "descripcion": f"Lo pone el sistema: el {copia['atributo']} vigente.",
            "referencia": None,
            "validacion": None,
            "copia_de": copia,
            "solo_lectura": True,
            "etiqueta": etiqueta_de_campo(
                calculado.nombre, _descripcion(pim, {}, contrato.entidad, calculado.nombre), terminos
            ),
        })
    calculados = [f for f in (_formula(c) for c in contrato.calculados) if f]
    for formula in calculados:
        formula["etiqueta"] = etiqueta_de_campo(
            formula["campo"], _descripcion(pim, {}, contrato.entidad, formula["campo"]), terminos
        )
    return campos, calculados


def _copia_de(calculado: Any, contrato: Any) -> dict[str, str] | None:
    """`self.product.sale_price` -> {'foranea': 'product_id', 'atributo': 'sale_price'}."""
    from services.ocl.sintaxis import Navegacion

    nodo = calculado.expresion
    if getattr(calculado, "regla", None) != "copia" or not isinstance(nodo, Navegacion):
        return None
    rol = getattr(nodo.origen, "nombre", None)
    foranea = next(
        (c.nombre for c in contrato.campos if c.origen == "foranea" and c.entidad_referenciada == rol), None
    )
    return {"foranea": foranea, "atributo": nodo.nombre} if foranea else None


def _elementos(
    pim: dict[str, Any], entrada: dict[str, Any], entidades: set[str], listados: dict[str, Any]
) -> list[dict[str, Any]]:
    """Campos de cada elemento de una lista de una entidad."""
    elemento = entrada.get("tipo_elemento")
    entidad = next((e for e in pim.get("entidades", []) if e.get("identificador") == elemento), None)
    if entidad is None:
        return []
    campos: list[dict[str, Any]] = []
    for relacion in pim.get("relaciones", []):
        if relacion.get("origen") == elemento and relacion.get("cardinalidad") in ("muchos_a_uno", "uno_a_uno"):
            nombre = f"{relacion['destino']}_id"
            campos.append(
                {
                    "nombre": nombre,
                    "tipo": "entero",
                    "obligatorio": bool(relacion.get("obligatoria", True)),
                    "opciones": [],
                    "descripcion": relacion.get("descripcion", ""),
                    "referencia": _referencia(nombre, entidades, listados),
                }
            )
    for atributo in entidad.get("atributos", []):
        if atributo.get("tipo_logico") in ("lista", "referencia"):
            continue
        campos.append(
            {
                "nombre": atributo["nombre"],
                "tipo": _tipo_ui(tipo_python_logico(atributo["tipo_logico"])),
                "obligatorio": bool(atributo.get("obligatorio", True)),
                "opciones": list(atributo.get("valores_admitidos") or []),
                "descripcion": atributo.get("descripcion", ""),
                "referencia": None,
            }
        )
    return campos


# C6: validaciones del lado del cliente sacadas de los CHECK simples del PSM.
_COMPARACION = re.compile(r"^\(*\s*(\w+)\s*(>=|<=|>|<)\s*(-?\d+(?:\.\d+)?)\s*\)*$")
_NO_VACIO = re.compile(r"^\(*\s*(\w+)\s*<>\s*''\s*\)*$")
# Longitud que fija el negocio (pim_a_psm._check_de_longitud): `char_length(tax_id) = 13`.
_LONGITUD = re.compile(r"^\(*\s*char_length\((\w+)\)\s*(=|>=)\s*(\d+)\s*\)*$", re.IGNORECASE)


def _conjunciones(expresion: str) -> list[str]:
    """Los terminos de un AND de primer nivel (sin entrar en OR ni NOT)."""
    texto = expresion.strip()
    while texto.startswith("(") and texto.endswith(")") and _balanceado(texto[1:-1]):
        texto = texto[1:-1].strip()
    if re.search(r"\bOR\b|\bNOT\b", texto, re.IGNORECASE):
        return []
    partes, nivel, inicio = [], 0, 0
    for i, caracter in enumerate(texto):
        nivel += caracter == "("
        nivel -= caracter == ")"
        if nivel == 0 and texto[i:i + 5].upper() == " AND ":
            partes.append(texto[inicio:i])
            inicio = i + 5
    partes.append(texto[inicio:])
    if len(partes) == 1:
        return [texto] if texto else []
    # Un termino entre parentesis puede ser a su vez un AND: se descompone tambien.
    return [t for p in partes if p.strip() for t in _conjunciones(p)]


def _balanceado(texto: str) -> bool:
    nivel = 0
    for caracter in texto:
        nivel += caracter == "("
        nivel -= caracter == ")"
        if nivel < 0:
            return False
    return nivel == 0


def validaciones_de(psm: dict[str, Any]) -> dict[str, dict[str, dict[str, Any]]]:
    """tabla -> columna -> {min, min_exclusivo, max, max_exclusivo, no_vacio, longitud_minima, longitud_maxima}."""
    resultado: dict[str, dict[str, dict[str, Any]]] = {}
    for tabla in psm.get("tablas", []):
        columnas = resultado.setdefault(tabla["nombre"], {})
        for restriccion in tabla.get("restricciones", []):
            if restriccion.get("tipo") == "unica":
                continue
            for termino in _conjunciones(str(restriccion.get("expresion", ""))):
                if (m := _LONGITUD.match(termino)):
                    regla = columnas.setdefault(m.group(1), {})
                    regla["longitud_minima"] = int(m.group(3))
                    if m.group(2) == "=":
                        regla["longitud_maxima"] = int(m.group(3))
                    else:
                        longitud = next((c.get("longitud") for c in tabla["columnas"] if c["nombre"] == m.group(1)), None)
                        if longitud:
                            regla["longitud_maxima"] = int(longitud)
                elif (m := _COMPARACION.match(termino)):
                    columna, operador, numero = m.group(1), m.group(2), float(m.group(3))
                    regla = columnas.setdefault(columna, {})
                    if operador in (">", ">="):
                        regla["min"], regla["min_exclusivo"] = numero, operador == ">"
                    else:
                        regla["max"], regla["max_exclusivo"] = numero, operador == "<"
                elif (m := _NO_VACIO.match(termino)):
                    columnas.setdefault(m.group(1), {})["no_vacio"] = True
    return resultado


_ETIQUETA_NATURALEZA = {
    "creacion": "Registrar",
    "consulta": "Consultar",
    "listado": "Listar",
    "actualizacion": "Modificar",
    "eliminacion": "Eliminar",
    "accion": "Acción",
}


def _etiqueta(operacion: dict[str, Any], naturaleza: str) -> str:
    """Lo que dice el menu: la primera frase de la descripcion, corta."""
    descripcion = str(operacion.get("descripcion") or "").strip()
    frase = re.split(r"[.;:(]", descripcion, maxsplit=1)[0].strip()
    if frase:
        return _recortar(frase, 55)
    return f"{_ETIQUETA_NATURALEZA.get(naturaleza, 'Acción')} {operacion['nombre'].replace('_', ' ')}"


def _formula(calculado: Any) -> dict[str, Any] | None:
    """`self.a * self.b` -> {'operador': '*', 'operandos': ['a', 'b']}; si no, None."""
    from services.ocl.sintaxis import Binaria, Navegacion, Variable

    nodo = calculado.expresion
    if not (isinstance(nodo, Binaria) and nodo.operador in ("*", "+", "-")):
        return None
    operandos = []
    for lado in (nodo.izquierda, nodo.derecha):
        if not (isinstance(lado, Navegacion) and isinstance(lado.origen, Variable) and lado.origen.nombre == "self"):
            return None
        operandos.append(lado.nombre)
    return {"campo": calculado.nombre, "operador": nodo.operador, "operandos": operandos}


def _recortar(texto: str, limite: int = 80) -> str:
    """Recorta en una palabra completa, con puntos suspensivos si hizo falta."""
    texto = texto.strip()
    if len(texto) <= limite:
        return texto
    return texto[:limite].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def construir_modelo(
    psm: dict[str, Any], pim: dict[str, Any] | None = None, cim: dict[str, Any] | None = None
) -> dict[str, Any]:
    """El `modelo.json` del frontend generado, deducido solo del PSM (M1)."""
    from services.transformaciones.pim_a_psm import naturaleza_de
    from services.vista_psm import logico_de, permisos_del_psm

    pim = logico_de(psm, pim)
    presentacion = psm.get("presentacion") or {}
    indices = indexar(psm, pim)
    entidades_pim = {e["identificador"]: e for e in pim.get("entidades", [])}
    listados = _listados(psm, indices, pim)
    cabeceras = _cabeceras_de_lineas(psm, indices, listados)
    nombres = set(entidades_pim)
    validaciones = validaciones_de(psm)
    tabla_de = {t["origen_pim"]: t["nombre"] for t in psm.get("tablas", [])}
    # El nombre del negocio de cada entidad: el termino del glosario, que el PSM trae.
    terminos = presentacion.get("etiquetas") or {
        t.get("identificador"): t.get("termino") for t in (cim or {}).get("glosario", [])
    }
    terminos_campos = {**terminos_de(cim, pim), **{k: v for k, v in terminos.items() if v}}
    palabras_cim = _palabras_con_tilde(cim)

    por_entidad: dict[str, list[dict[str, Any]]] = {}
    for ruta in psm.get("rutas", []):
        operacion = indices["operaciones"].get(ruta["origen_pim"])
        if operacion is None:
            continue
        entidad = operacion["entidad_propietaria"]
        tipos = columnas_para_tipos(indices, entidad)
        obligatorias = {e["nombre"]: e.get("obligatorio", True) for e in operacion.get("entradas", [])}
        entradas_por_nombre = {e["nombre"]: e for e in operacion.get("entradas", [])}

        reglas = validaciones.get(tabla_de.get(entidad, ""), {})

        detalles = {d["campo"]: d for d in ruta.get("detalles", [])}

        def campo(nombre: str, salida: bool = False) -> dict[str, Any]:
            if salida and nombre in detalles:
                # Las lineas de la cabecera (F10): una tabla dentro de la respuesta.
                detalle = detalles[nombre]
                entidad_linea = entidades_pim.get(detalle["entidad"], {})
                columnas = next(
                    (t["columnas"] for t in psm.get("tablas", []) if t["nombre"] == detalle["tabla"]), []
                )
                return {
                    "nombre": nombre,
                    "tipo": "lista",
                    "obligatorio": False,
                    "opciones": [],
                    "descripcion": entidad_linea.get("descripcion", ""),
                    "referencia": None,
                    "elementos": [
                        {
                            "nombre": c["nombre"], "tipo": _tipo_ui(_python_de_sql(c["tipo_sql"])),
                            "obligatorio": False, "opciones": [], "descripcion": "",
                            "referencia": _referencia(c["nombre"], nombres, listados),
                            "etiqueta": etiqueta_de_campo(
                                c["nombre"], _descripcion(pim, {}, detalle["entidad"], c["nombre"]), terminos_campos
                            ),
                        }
                        for c in columnas
                    ],
                    "calculados": [],
                    "validacion": None,
                    "etiqueta": (terminos_campos.get(detalle["entidad"]) or nombre).capitalize(),
                }
            anotacion = resolver_tipo_campo(nombre, operacion, tipos, ruta)
            tipo = _tipo_ui(anotacion)
            opciones = _valores_admitidos(pim, entidad, nombre)
            linea = (
                None if salida or tipo != "lista" or nombre not in entradas_por_nombre
                else _elementos_del_contrato(
                    operacion, entradas_por_nombre[nombre], pim, psm, nombres, listados, validaciones,
                    terminos_campos,
                )
            )
            return {
                "nombre": nombre,
                "opciones_etiquetas": {o: palabras_cim.get(_plano(o), o) for o in opciones} if opciones else {},
                "tipo": "opcion" if opciones and tipo == "texto" else tipo,
                "obligatorio": bool(obligatorias.get(nombre, True)) and not salida,
                "opciones": opciones,
                "descripcion": _descripcion(pim, operacion, entidad, nombre),
                "referencia": None if salida else _referencia(nombre, nombres, listados, cabeceras),
                "elementos": (
                    linea[0] if linea is not None
                    else _elementos(pim, entradas_por_nombre[nombre], nombres, listados)
                    if tipo == "lista" and anotacion == "list[dict]" and nombre in entradas_por_nombre
                    else []
                ),
                "calculados": linea[1] if linea is not None else [],
                "validacion": None if salida else (reglas.get(nombre) or None),
                "etiqueta": etiqueta_de_campo(nombre, _descripcion_de_salida(operacion, nombre) or _descripcion(
                    pim, operacion, entidad, nombre
                ), terminos_campos),
            }

        naturaleza = naturaleza_de(operacion)[0].value
        propias = set(tipos)
        salida_ruta = ruta.get("esquema_salida", [])
        por_entidad.setdefault(entidad, []).append(
            {
                "identificador": operacion["identificador"],
                "nombre": operacion["nombre"],
                "naturaleza": naturaleza,
                "etiqueta": _etiqueta(operacion, naturaleza),
                # Un informe: una lectura que devuelve campos calculados, no la entidad.
                "informe": naturaleza in ("consulta", "listado", "accion") and ruta["metodo"] == "GET"
                and bool(salida_ruta) and any(c not in propias for c in salida_ruta),
                "origen_cim": operacion.get("origen_cim"),
                "descripcion": ruta.get("descripcion") or operacion.get("descripcion", ""),
                "metodo": ruta["metodo"],
                "ruta": ruta["ruta"],
                "parametros_ruta": _PARAMETRO_RUTA.findall(ruta["ruta"]),
                "envio": "query" if envia_por_query(ruta, operacion) else "cuerpo",
                "coleccion": bool(operacion.get("salida_es_coleccion")),
                "codigo_exito": ruta.get("codigo_exito", 200),
                "entrada": [campo(c) for c in ruta.get("esquema_entrada", [])],
                "salida": [campo(c, salida=True) for c in ruta.get("esquema_salida", [])],
            }
        )

    _orden = {"GET": 0, "POST": 1, "PUT": 2, "PATCH": 3, "DELETE": 4}
    resumen = (
        presentacion.get("resumen") or (cim or {}).get("resumen") or pim.get("resumen") or ""
    ).strip()
    dominio = (presentacion.get("dominio") or (cim or {}).get("dominio") or "").strip()
    titulo = dominio or _recortar(resumen.split(".")[0]) or "Sistema generado"
    # Acceso por roles (C5), desde la seguridad del PSM (M1): sin roles, no hay sesion.
    permisos = permisos_del_psm(psm, cim, pim)
    acceso = (
        {
            "roles": [{"identificador": r.identificador, "nombre": r.nombre} for r in permisos.roles],
            "administrador": permisos.administrador,
            "permisos": {o["identificador"]: permisos.de(o["identificador"]) for o in pim.get("operaciones", [])},
        }
        if permisos
        else None
    )
    return {
        "version": 1,
        "titulo": titulo[:1].upper() + titulo[1:],
        "resumen": resumen,
        "estilo": psm.get("estilo_arquitectonico") or "por_capas",
        "api_base": "/api",
        "acceso": acceso,
        "entidades": [
            {
                "id": entidad,
                "nombre": terminos.get(entidad) or entidad.replace("_", " ").capitalize(),
                "descripcion": entidades_pim.get(entidad, {}).get("descripcion", ""),
                "operaciones": sorted(operaciones, key=lambda o: _orden.get(o["metodo"], 9)),
            }
            for entidad, operaciones in sorted(por_entidad.items())
        ],
    }
