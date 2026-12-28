"""Diagramas UML del PIM y del PSM en Mermaid (M4b).

`diagrama_pim` es un diagrama de clases (entidades con atributos y operaciones, relaciones con
multiplicidad). `diagrama_psm` es el diagrama entidad-relacion del esquema fisico.
"""

from __future__ import annotations

from typing import Any

from services.transformaciones.pim_a_psm import composiciones

# Tipo con que se muestra un atributo o una entrada, si no es el tipo logico tal cual.
_LISTA = "lista"


def multiplicidades(relacion: dict[str, Any], compuestas: set[tuple[str, str]]) -> tuple[str, str, bool]:
    """(junto al origen, junto al destino, es composicion) de una relacion del PIM.

    La multiplicidad junto a una clase dice cuantas instancias suyas se relacionan con una del otro
    extremo.
    """
    cardinalidad = relacion.get("cardinalidad")
    obligatoria = bool(relacion.get("obligatoria"))
    if cardinalidad in ("muchos_a_uno", "uno_a_uno"):
        destino = "1" if obligatoria else "0..1"
        return ("*" if cardinalidad == "muchos_a_uno" else "0..1"), destino, False
    if cardinalidad == "uno_a_muchos":
        compuesta = (relacion.get("origen"), relacion.get("destino")) in compuestas
        return ("1" if compuesta else "0..1"), ("1..*" if obligatoria else "*"), compuesta
    return "*", ("1..*" if obligatoria else "*"), False


def _texto(valor: Any) -> str:
    """Un texto que Mermaid admite entre comillas: sin comillas dobles ni saltos de linea."""
    return " ".join(str(valor).replace('"', "'").split())


def _tipo_de_entrada(entrada: dict[str, Any]) -> str:
    tipo = str(entrada.get("tipo_logico", ""))
    return f"{_LISTA}~{entrada['tipo_elemento']}~" if tipo == _LISTA and entrada.get("tipo_elemento") else tipo


def _resultado(operacion: dict[str, Any]) -> str:
    base = "resultado" if operacion.get("resultado") else str(operacion.get("entidad_propietaria", ""))
    return f"{_LISTA}~{base}~" if operacion.get("salida_es_coleccion") else base


def atributo_uml(atributo: dict[str, Any]) -> str:
    """`+nombre: tipo [mult]`, con `= valor` si tiene valor inicial."""
    multiplicidad = "1" if atributo.get("obligatorio") else "0..1"
    texto = f"+{atributo['nombre']}: {atributo.get('tipo_logico')} [{multiplicidad}]"
    inicial = atributo.get("valor_inicial")
    return f"{texto} = {_texto(inicial)}" if inicial not in (None, "") else texto


def operacion_uml(operacion: dict[str, Any]) -> str:
    """`+nombre(entrada: tipo, ...) resultado`."""
    entradas = ", ".join(f"{e['nombre']}: {_tipo_de_entrada(e)}" for e in operacion.get("entradas", []))
    return f"+{operacion['nombre']}({entradas}) {_resultado(operacion)}"


def diagrama_pim(pim: dict[str, Any], politicas: list[dict[str, Any]] | None = None) -> str:
    """El diagrama de clases UML del PIM.

    Con `politicas`, marca con `strategy` la clase cuya operacion cubre una politica.
    """
    estrategias = {op for p in politicas or [] for op in p.get("operaciones", [])}
    operaciones = pim.get("operaciones", [])
    lineas = ["classDiagram", "  direction LR"]
    for entidad in pim.get("entidades", []):
        ident = entidad["identificador"]
        propias = [o for o in operaciones if o.get("entidad_propietaria") == ident]
        estrategia = any(o.get("identificador") in estrategias for o in propias)
        estereotipo = "entity, strategy" if estrategia else "entity"
        lineas.append(f"  class {ident} {{")
        lineas.append(f"    <<{estereotipo}>>")
        lineas += [f"    {atributo_uml(a)}" for a in entidad.get("atributos", [])]
        lineas += [f"    {operacion_uml(o)}" for o in propias]
        lineas.append("  }")
    compuestas = composiciones(pim)
    for relacion in pim.get("relaciones", []):
        origen, destino, compuesta = multiplicidades(relacion, compuestas)
        flecha = "*--" if compuesta else "-->"
        lineas.append(
            f'  {relacion["origen"]} "{origen}" {flecha} "{destino}" {relacion["destino"]} : {relacion["identificador"]}'
        )
    for entidad in pim.get("entidades", []):
        invariantes = [
            f"inv {i.get('origen_cim')}: {_texto(i.get('ocl', ''))}" for i in entidad.get("invariantes", [])
        ]
        if invariantes:
            # En una nota de Mermaid, `\n` (los dos caracteres) es un salto de linea.
            lineas.append(f'  note for {entidad["identificador"]} "' + "\\n".join(invariantes) + '"')
    return "\n".join(lineas) + "\n"


def _tipo_sql(columna: dict[str, Any]) -> str:
    tipo = str(columna.get("tipo_sql", ""))
    if columna.get("longitud"):
        return f"{tipo}_{columna['longitud']}"
    if columna.get("precision"):
        return f"{tipo}_{str(columna['precision']).replace(',', '_')}"
    return tipo


def diagrama_psm(psm: dict[str, Any]) -> str:
    """El diagrama entidad-relacion del esquema fisico del PSM."""
    lineas = ["erDiagram"]
    for tabla in psm.get("tablas", []):
        foraneas = {c["columna"] for c in tabla.get("claves_foraneas", [])}
        lineas.append(f"  {tabla['nombre']} {{")
        for columna in tabla.get("columnas", []):
            claves = [k for k, si in (("PK", columna.get("clave_primaria")), ("FK", columna["nombre"] in foraneas)) if si]
            comentario = "" if columna.get("nulable") or columna.get("clave_primaria") else ' "NOT NULL"'
            lineas.append(
                f"    {_tipo_sql(columna)} {columna['nombre']}{' ' + ','.join(claves) if claves else ''}{comentario}"
            )
        lineas.append("  }")
    for tabla in psm.get("tablas", []):
        nulables = {c["nombre"] for c in tabla.get("columnas", []) if c.get("nulable")}
        unicas = {
            r.get("expresion", "").strip()
            for r in tabla.get("restricciones", [])
            if r.get("tipo") == "unica"
        }
        for clave in tabla.get("claves_foraneas", []):
            hijo = "|o" if clave["columna"] in unicas else "}o"
            padre = "o|" if clave["columna"] in nulables else "||"
            lineas.append(f'  {tabla["nombre"]} {hijo}--{padre} {clave["tabla_referenciada"]} : "{clave["columna"]}"')
    return "\n".join(lineas) + "\n"
