"""Motor Model-to-Text: del PSM al codigo fuente, con plantillas Jinja2 y sin intervencion del modelo.

Es la mitad determinista de la capa CODE: modelos del ORM, esquemas, routers, DDL y configuracion.
Deja puntos de extension para los cuerpos de las operaciones, que se rellenan con `ensamblar`.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jinja2 import ChoiceLoader, Environment, FileSystemLoader, StrictUndefined, TemplateError

from schemas.layers.pim import texto_condicion, valor_por_omision
from schemas.layers.psm import EstiloArquitectonico, PilaTecnologica, Tactica
from schemas.layers.patrones import estrategias_aplicadas, nombre_politica
from services.disposicion import disposicion_de
from services.transformaciones.detalle import elementos_de
from services.transformaciones.tacticas import ARCHIVO_BITACORA
from services.m2t_filtros import (
    FILTROS,
    a_pascal,
    anotacion_parametro,
    mapa_de_modelos,
    firma_operacion,
    importes_python,
    importes_sqlalchemy,
    envia_por_query,
    nombre_proyecto_compose,
    nombres_parametros,
    tipo_python_logico,
    tipo_python_sql,
)

logger = logging.getLogger(__name__)

RAIZ_PLANTILLAS = Path(__file__).resolve().parents[1] / "templates"

# App del frontend ya compilada (`frontend_base/`, ADR-021). Se copia tal cual a cada
# proyecto: no pasa por Jinja2, y el sistema concreto lo describe `modelo.json`.
RAIZ_FRONTEND = RAIZ_PLANTILLAS / "frontend" / "dist"

# Marca que permite al grafo distinguir un defecto de plantillas o de configuracion
# de un fallo de convergencia del modelo. La inspecciona el nodo terminal.
MARCA_DEFECTO_PLANTILLA = "[DEFECTO_DE_PLANTILLA]"

# Clave: (pila, estilo) -> directorio de plantillas bajo templates/.
REGISTRO_PLANTILLAS: dict[tuple[PilaTecnologica, EstiloArquitectonico], str] = {
    (PilaTecnologica.FASTAPI_POSTGRESQL, EstiloArquitectonico.POR_CAPAS): "python_fastapi",
    (PilaTecnologica.FASTAPI_POSTGRESQL, EstiloArquitectonico.HEXAGONAL): "python_fastapi_hexagonal",
}

# Directorio de plantillas -> directorio del que hereda. Una plantilla con el mismo
# nombre en el hijo sustituye a la del padre; las demas se heredan. Asi la variante
# hexagonal solo contiene lo que cambia (ADR-020): la configuracion, el ORM, los
# esquemas y el DDL son los mismos en ambos estilos y no se duplican.
HERENCIA_PLANTILLAS: dict[str, str] = {"python_fastapi_hexagonal": "python_fastapi"}

# Plantillas de contenedorizacion por pila. Se indexan solo por pila y no por
# (pila, estilo): el Dockerfile y el Compose dependen del lenguaje y de la base de
# datos, no de como se organice el codigo dentro de la imagen.
REGISTRO_DOCKER: dict[PilaTecnologica, str] = {
    PilaTecnologica.FASTAPI_POSTGRESQL: "docker/python_fastapi",
}

# Versiones de las imagenes base, fijadas por la misma razon que las dependencias:
# una etiqueta movil haria irreproducible la Macro-QA entre ejecuciones.
IMAGEN_PYTHON = "python:3.12-slim"
IMAGEN_POSTGRES = "postgres:16-alpine"
IMAGEN_NGINX = "nginx:1.27-alpine"

# `{product_id}` en una ruta del PSM.
PARAMETRO_RUTA = re.compile(r"{(\w+)}")

# Marcas que el esqueleto deja en los modulos de servicio para que `ensamblar`
# inyecte lo que el modelo produjo.
MARCA_IMPORTS = "# <<<IMPORTS>>>"
MARCA_CUERPO = "# <<<CUERPO>>>"


class ErrorDePlantillas(RuntimeError):
    """Fallo del motor de plantillas: plataforma sin plantillas o plantilla invalida.

    Ningun reintento lo corrige.
    """


@dataclass(frozen=True)
class PuntoDeExtension:
    """Operacion de dominio cuyo cuerpo algoritmico debe escribir el modelo."""

    identificador: str
    nombre: str
    archivo: str
    firma: str
    parametros: list[str]
    entidad: str
    tabla: str
    descripcion: str
    precondiciones: list[str] = field(default_factory=list)
    postcondiciones: list[str] = field(default_factory=list)
    columnas: list[str] = field(default_factory=list)
    # Tablas que la operacion lee o escribe: la de su entidad, las de los elementos de
    # sus listas y las que esas referencian. Es su "modulo" en la proyeccion de contexto
    # (fase C): el agente ve sus columnas y no las de todo el sistema.
    tablas_relacionadas: list[str] = field(default_factory=list)
    # "operacion" o "politica" (una regla de calculo encapsulada con Strategy).
    tipo: str = "operacion"
    # Modulos de politica que la operacion debe usar (`app.politicas.rn_01`).
    politicas: list[str] = field(default_factory=list)
    # Desde C2: que trae cada elemento de sus listas de una entidad (las lineas de una
    # venta), como dicts: [{entrada, entidad, campos: [{nombre, tipo, obligatorio, nota}]}].
    elementos: list[dict[str, Any]] = field(default_factory=list)


# --------------------------------------------------------------------------
# Plataformas disponibles
# --------------------------------------------------------------------------


def pilas_soportadas() -> list[PilaTecnologica]:
    """Pilas que tienen plantillas y por tanto son elegibles."""
    return sorted({pila for pila, _ in REGISTRO_PLANTILLAS}, key=lambda p: p.value)


def estilos_soportados(pila: PilaTecnologica) -> list[EstiloArquitectonico]:
    """Estilos arquitectonicos disponibles para una pila dada."""
    return sorted(
        {estilo for p, estilo in REGISTRO_PLANTILLAS if p is pila},
        key=lambda e: e.value,
    )


def directorio_de(pila: PilaTecnologica, estilo: EstiloArquitectonico) -> Path:
    """Directorio de plantillas de una combinacion, o error si no existe."""
    nombre = REGISTRO_PLANTILLAS.get((pila, estilo))
    if nombre is None:
        disponibles = sorted(f"{p.value}+{e.value}" for p, e in REGISTRO_PLANTILLAS)
        raise ErrorDePlantillas(
            f"{MARCA_DEFECTO_PLANTILLA} No hay plantillas para la combinacion "
            f"'{pila.value}' + '{estilo.value}'. Combinaciones disponibles: "
            f"{disponibles}. Es un defecto de configuracion del pipeline, no del "
            "modelo: revisa TARGET_STACK y TARGET_ARCHITECTURE."
        )

    ruta = RAIZ_PLANTILLAS / nombre
    if not ruta.is_dir():
        raise ErrorDePlantillas(
            f"{MARCA_DEFECTO_PLANTILLA} El registro declara el directorio de "
            f"plantillas '{nombre}' pero no existe en {RAIZ_PLANTILLAS}."
        )
    return ruta


def verificar_plataforma(pila: PilaTecnologica, estilo: EstiloArquitectonico) -> None:
    """Comprueba que la plataforma configurada se puede generar, antes de llamar al modelo, para no gastar tokens en una configuracion imposible."""
    directorio_de(pila, estilo)


def _entorno(directorio: Path) -> Environment:
    cadena = [FileSystemLoader(str(directorio))]
    padre = HERENCIA_PLANTILLAS.get(directorio.name)
    if padre:
        cadena.append(FileSystemLoader(str(RAIZ_PLANTILLAS / padre)))
    entorno = Environment(
        loader=ChoiceLoader(cadena),
        undefined=StrictUndefined,  # una variable ausente falla, no se omite
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    entorno.filters.update(FILTROS)
    return entorno


def entorno_de_estilo(estilo: EstiloArquitectonico | str | None) -> Environment:
    """Entorno de plantillas de la pila FastAPI en un estilo (lo usan los cuerpos derivados)."""
    estilo = EstiloArquitectonico(estilo or EstiloArquitectonico.POR_CAPAS)
    return _entorno(directorio_de(PilaTecnologica.FASTAPI_POSTGRESQL, estilo))


# --------------------------------------------------------------------------
# Resolucion de tipos de los campos de las rutas
# --------------------------------------------------------------------------


def resolver_tipo_campo(
    campo: str,
    operacion: dict[str, Any],
    tabla: dict[str, Any] | None,
    ruta: dict[str, Any] | None = None,
) -> str:
    """Anotacion de Python de un campo de `esquema_entrada` o `esquema_salida`, buscada entre las entradas de la operacion y las columnas del PSM."""
    # Defensa en profundidad: el esquema del PSM ya restringe estos nombres a
    # identificadores simples, pero el generador escribe el valor como atributo de
    # una clase y un nombre invalido produciria un archivo que no compila. Es mejor
    # diagnosticarlo aqui como defecto que emitir codigo roto.
    if not campo.isidentifier():
        raise ErrorDePlantillas(
            f"{MARCA_DEFECTO_PLANTILLA} El campo '{campo}' de la operacion "
            f"'{operacion.get('identificador')}' no es un identificador de Python "
            "valido y no puede escribirse como atributo de una clase."
        )

    for entrada in operacion.get("entradas", []):
        if entrada["nombre"] == campo:
            return anotacion_parametro(entrada)

    for columna in (tabla or {}).get("columnas", []):
        if columna["nombre"] == campo:
            return tipo_python_sql(columna["tipo_sql"])

    for derivado in (ruta or {}).get("campos_derivados", []):
        if derivado["nombre"] == campo:
            return tipo_python_logico(derivado["tipo_logico"])

    for detalle in (ruta or {}).get("detalles", []):
        if detalle["campo"] == campo:
            return "list[dict]"

    raise ErrorDePlantillas(
        f"{MARCA_DEFECTO_PLANTILLA} El campo '{campo}' de la operacion "
        f"'{operacion.get('identificador')}' no es entrada, ni columna, ni campo "
        "derivado: el PSM no debio aprobarse sin su procedencia."
    )


def _atributo_que_llena(
    pim: dict[str, Any], operacion: dict[str, Any], campo: str, requisito: str
) -> dict[str, Any] | None:
    """El atributo del PIM que llena una entrada, empezando por la entidad propietaria.

    Solo cuenta un atributo que declare `requisito` (sus valores admitidos o su longitud),
    porque otra entidad puede tener un atributo con el mismo nombre y sin la regla.
    """
    propia = operacion.get("entidad_propietaria")
    entidades = sorted(pim.get("entidades", []), key=lambda e: e.get("identificador") != propia)
    for entidad in entidades:
        for atributo in entidad.get("atributos", []):
            if atributo.get("nombre") == campo and atributo.get(requisito):
                return atributo
    return None


def _tipo_de_entrada(operacion: dict[str, Any], campo: str) -> str:
    entrada = next((e for e in operacion.get("entradas", []) if e["nombre"] == campo), {})
    return str(getattr(entrada.get("tipo_logico"), "value", entrada.get("tipo_logico")))


def _admitidos(pim: dict[str, Any], operacion: dict[str, Any], campo: str) -> list[str]:
    """Los valores admitidos de una entrada de enumeracion, segun el atributo que llena."""
    if _tipo_de_entrada(operacion, campo) != "enumeracion":
        return []
    atributo = _atributo_que_llena(pim, operacion, campo, "valores_admitidos")
    return list(atributo["valores_admitidos"]) if atributo else []


def _restricciones_publicadas(pim: dict[str, Any], operacion: dict[str, Any], campo: str) -> dict[str, Any]:
    """Lo que el contrato OpenAPI publica de una entrada: valores admitidos y longitudes.

    Revision de fallos del OE4 (R4): la aplicacion hacia cumplir en la base un valor de
    una enumeracion o un largo minimo (una cedula de 10 caracteres) que la especificacion
    no declaraba, de modo que un cliente de la API no podia saberlo. Solo se documenta:
    la regla la sigue haciendo cumplir el CHECK del PSM, con su mensaje del negocio.
    """
    publicadas: dict[str, Any] = {}
    if admitidos := _admitidos(pim, operacion, campo):
        publicadas["enum"] = admitidos
    if _tipo_de_entrada(operacion, campo) == "texto":
        minima = _atributo_que_llena(pim, operacion, campo, "longitud_minima")
        maxima = _atributo_que_llena(pim, operacion, campo, "longitud_maxima")
        if minima:
            publicadas["minLength"] = int(minima["longitud_minima"])
        if maxima:
            publicadas["maxLength"] = int(maxima["longitud_maxima"])
    return publicadas


def salida_opcional(
    campo: str, operacion: dict[str, Any], tabla: dict[str, Any] | None, ruta: dict[str, Any] | None = None
) -> bool:
    """Si un campo de `esquema_salida` puede faltar o ser nulo en la respuesta."""
    # Las lineas anidadas (F10): un cuerpo escrito por el modelo puede no devolverlas.
    if any(d["campo"] == campo for d in (ruta or {}).get("detalles", [])):
        return True
    for entrada in operacion.get("entradas", []):
        if entrada["nombre"] == campo:
            return not entrada.get("obligatorio", True)
    for columna in (tabla or {}).get("columnas", []):
        if columna["nombre"] == campo:
            return bool(columna.get("nulable"))
    return False


def indexar(psm: dict[str, Any], pim: dict[str, Any]) -> dict[str, Any]:
    """Construye los indices que las plantillas necesitan para no buscar en listas."""
    operaciones = {op["identificador"]: op for op in pim.get("operaciones", [])}
    entidades = {e["identificador"]: e for e in pim.get("entidades", [])}
    tabla_de_entidad = {t["origen_pim"]: t for t in psm.get("tablas", [])}
    # Una entidad puede materializarse en VARIAS tablas (una cabecera y su detalle),
    # y un campo de una ruta puede provenir de cualquiera de ellas. El validador del
    # PSM acepta el campo mirando todas, de modo que la resolucion de tipos tiene que
    # mirar las mismas: si no, un PSM aprobado falla al renderizar (Fase 8b).
    columnas: dict[str, list[dict[str, Any]]] = {}
    for tabla in psm.get("tablas", []):
        columnas.setdefault(tabla["origen_pim"], []).extend(tabla.get("columnas", []))
    return {
        "operaciones": operaciones,
        "entidades": entidades,
        "tabla_de_entidad": tabla_de_entidad,
        "columnas_de_entidad": columnas,
    }


def columnas_para_tipos(indices: dict[str, Any], entidad: str) -> dict[str, Any]:
    """Tabla ficticia con las columnas de todas las tablas de una entidad, solo para resolver tipos y longitudes."""
    return {"columnas": indices["columnas_de_entidad"].get(entidad, [])}


def _agrupar_rutas(psm: dict[str, Any], indices: dict[str, Any]) -> dict[str, list[dict]]:
    """Agrupa las rutas por la entidad propietaria de su operacion: un router por entidad."""
    grupos: dict[str, list[dict]] = {}
    for ruta in psm.get("rutas", []):
        operacion = indices["operaciones"].get(ruta["origen_pim"])
        if operacion is None:
            raise ErrorDePlantillas(
                f"{MARCA_DEFECTO_PLANTILLA} La ruta '{ruta['metodo']} {ruta['ruta']}' "
                f"cita la operacion '{ruta['origen_pim']}', ausente del PIM. El PSM "
                "no debio aprobarse con esa incoherencia."
            )
        grupos.setdefault(operacion["entidad_propietaria"], []).append(ruta)
    # FastAPI resuelve las rutas en el orden en que se registran: `/products/{product_id}`
    # delante de `/products/list-low-stock` capturaria la segunda con un id invalido. Las
    # rutas con menos parametros van primero (orden estable).
    for rutas in grupos.values():
        rutas.sort(key=lambda r: len(PARAMETRO_RUTA.findall(r["ruta"])))
    return grupos


# --------------------------------------------------------------------------
# Renderizado
# --------------------------------------------------------------------------


def render_esqueleto(
    psm: dict[str, Any],
    pim: dict[str, Any] | None = None,
    patrones: dict[str, Any] | None = None,
    cim: dict[str, Any] | None = None,
    derivadas: set[str] | None = None,
) -> dict[str, str]:
    """Genera el arbol completo del proyecto, con los cuerpos de las operaciones aun sin escribir."""
    pila = PilaTecnologica(psm["pila"])
    estilo = EstiloArquitectonico(psm.get("estilo_arquitectonico", "por_capas"))
    entorno = _entorno(directorio_de(pila, estilo))
    # Donde va cada pieza lo decide el estilo; las plantillas son las mismas por
    # papel (modelo, esquema, router, operacion) y el estilo hijo sustituye las que
    # cambian (`HERENCIA_PLANTILLAS`).
    disposicion = disposicion_de(estilo)
    hexagonal = disposicion.paquete_entidades is not None

    from services.vista_psm import logico_de, patrones_de, permisos_del_psm

    pim = logico_de(psm, pim)
    patrones = patrones_de(psm, patrones)
    indices = indexar(psm, pim)
    grupos = _agrupar_rutas(psm, indices)
    # RNF de seguridad con la tactica de bitacora (M6d): los que la piden, en orden.
    bitacora = sorted({
        t["rnf"] for t in psm.get("tacticas") or [] if t.get("tactica") == Tactica.BITACORA_DE_AUDITORIA.value
    })
    tablas = psm.get("tablas", [])
    # Acceso por roles (C5, ADR-036), desde la seguridad del PSM (M1): sin roles, la
    # app no pide sesion.
    permisos = permisos_del_psm(psm, cim, pim)
    acceso = (
        {
            "roles": permisos.identificadores,
            "nombres": {r.identificador: r.nombre for r in permisos.roles},
            # Quien crea, desactiva y restablece las cuentas (gestion de cuentas, 21-oct).
            "administrador": permisos.administrador,
            "permisos": {
                o["identificador"]: permisos.de(o["identificador"]) for o in pim.get("operaciones", [])
            },
            # M6g (P4): rol -> como se liga su usuario a su fila; operacion -> entrada -> entidad.
            "duenos": {
                rol: {k: d[k] for k in ("entidad", "tabla", "columna")}
                for rol, d in ((psm.get("seguridad") or {}).get("duenos") or {}).items()
            },
            "de_la_sesion": {
                op: {entrada: d["entidad"] for entrada in entradas}
                for d in ((psm.get("seguridad") or {}).get("duenos") or {}).values()
                for op, entradas in (d.get("entradas") or {}).items()
            },
        }
        if permisos
        else None
    )

    archivos: dict[str, str] = {}

    def render(plantilla: str, destino: str, **contexto: Any) -> None:
        try:
            archivos[destino] = entorno.get_template(plantilla).render(
                paquete_orm=disposicion.paquete_orm,
                paquete_rutas=disposicion.paquete_rutas,
                paquete_esquemas=disposicion.paquete_esquemas,
                paquete_operaciones=disposicion.paquete_operaciones,
                **contexto,
            )
        except TemplateError as exc:
            raise ErrorDePlantillas(
                f"{MARCA_DEFECTO_PLANTILLA} Fallo al renderizar '{plantilla}' hacia "
                f"'{destino}': {type(exc).__name__}: {exc}"
            ) from exc

    def paquete(ruta_init: str, descripcion: str) -> None:
        render("app/paquete.py.jinja2", ruta_init, descripcion=descripcion)

    # --- Modelos del ORM: uno por tabla -----------------------------------
    modulos_modelo: list[dict[str, str]] = []
    repositorios: list[dict[str, str]] = []
    modelos = mapa_de_modelos(psm)
    for tabla in tablas:
        modulo = modelos[tabla["nombre"]]["modulo"]
        clase = modelos[tabla["nombre"]]["clase"]
        clase_orm = disposicion.clase_orm(clase)
        anotaciones = [tipo_python_sql(c["tipo_sql"]) for c in tabla["columnas"]]
        render(
            "app/models/modelo.py.jinja2",
            disposicion.ruta(disposicion.paquete_orm, modulo),
            tabla=tabla,
            clase=clase_orm,
            importes=importes_sqlalchemy([tabla]),
            importes_python=importes_python(anotaciones),
            # Se calcula aqui y no en la plantilla: un artefacto editado a mano puede
            # omitir las claves opcionales, y `StrictUndefined` las exigiria.
            con_defectos=any(c.get("valor_por_defecto") for c in tabla["columnas"]),
        )
        modulos_modelo.append({"modulo": modulo, "clase": clase_orm})
        if hexagonal:
            # La entidad de dominio: los mismos campos que la tabla, sin ORM.
            render(
                "app/domain/entities/entidad.py.jinja2",
                disposicion.ruta(disposicion.paquete_entidades, modulo),
                tabla=tabla,
                clase=clase,
                campos=[
                    {
                        "nombre": c["nombre"],
                        "anotacion": tipo_python_sql(c["tipo_sql"]),
                        "descripcion": c.get("descripcion", ""),
                    }
                    for c in tabla["columnas"]
                ],
                importes_python=importes_python(anotaciones),
            )
            repositorios.append(
                {
                    "modulo": modulo,
                    "clase": clase,
                    "clase_orm": clase_orm,
                    # El repositorio se llama como la tabla: `uow.products`.
                    "atributo": tabla["nombre"],
                }
            )

    # --- Esquemas y routers: uno por entidad con rutas --------------------
    modulos_router: list[dict[str, str]] = []
    for entidad, rutas in sorted(grupos.items()):
        contratos = []
        anotaciones: list[str] = []
        for ruta in rutas:
            operacion = indices["operaciones"][ruta["origen_pim"]]
            tipos = columnas_para_tipos(indices, entidad)
            # Una entrada que el PIM declara opcional lo es tambien en el esquema de la
            # ruta: si no, el cliente debia enviar un valor que la operacion no exige.
            opcionales = {
                e["nombre"] for e in operacion.get("entradas", []) if not e.get("obligatorio", True)
            }
            # Un parametro de la ruta (`/products/{product_id}`) llega en la URL: la
            # funcion del endpoint lo declara y no se pide tambien en el cuerpo o la
            # consulta. Antes de R2-F3 el router no lo declaraba, y una consulta exigia
            # `?product_id=` ademas del valor en la ruta.
            en_ruta = PARAMETRO_RUTA.findall(ruta["ruta"])
            parametros_ruta = [
                {"nombre": c, "anotacion": resolver_tipo_campo(c, operacion, tipos, ruta)}
                for c in en_ruta
                if c in ruta.get("esquema_entrada", [])
            ]
            # Los elementos de una lista de una entidad (las lineas de una venta) tienen
            # su propio contrato desde C2: antes viajaban como `list[dict]` sin campos.
            elementos = []
            clase_de_lista: dict[str, str] = {}
            for elemento in elementos_de(operacion, pim, psm):
                clase = f"{a_pascal(operacion['nombre'])}{a_pascal(elemento.entrada)}Elemento"
                clase_de_lista[elemento.entrada] = clase
                elementos.append({
                    "clase": clase,
                    "entidad": elemento.entidad,
                    "campos": [
                        {
                            "nombre": c.nombre,
                            "anotacion": tipo_python_logico(c.tipo_logico),
                            "opcional": not c.obligatorio,
                            "nota": c.nota,
                        }
                        for c in elemento.campos
                    ],
                })
            entradas = [
                {
                    "nombre": c,
                    "anotacion": (
                        f"list[{clase_de_lista[c]}]"
                        if c in clase_de_lista
                        else resolver_tipo_campo(c, operacion, tipos, ruta)
                    ),
                    "opcional": c in opcionales,
                    # R4: una entrada opcional de un alta que no llega toma el valor_inicial
                    # de su atributo (el descuento que no se envia vale 0), no None.
                    "por_omision": valor_por_omision(pim, operacion, c) if c in opcionales else None,
                    # F13 (OE4): «galón» y «galon» son el mismo valor admitido.
                    "admitidos": _admitidos(pim, operacion, c),
                    "publicadas": _restricciones_publicadas(pim, operacion, c),
                }
                for c in ruta.get("esquema_entrada", [])
                if c not in en_ruta
            ]
            salidas = [
                {
                    "nombre": c,
                    "anotacion": resolver_tipo_campo(c, operacion, tipos, ruta),
                    "opcional": salida_opcional(c, operacion, tipos, ruta),
                }
                for c in ruta.get("esquema_salida", [])
            ]
            anotaciones.extend(c["anotacion"] for c in entradas + salidas)
            anotaciones.extend(c["anotacion"] for e in elementos for c in e["campos"])
            contratos.append(
                {
                    "ruta": ruta,
                    "operacion": operacion,
                    "elementos": elementos,
                    "listas_de_entidad": sorted(clase_de_lista),
                    "parametros_ruta": parametros_ruta,
                    "en_ruta": [p["nombre"] for p in parametros_ruta],
                    "clase_entrada": f"{a_pascal(operacion['nombre'])}Entrada",
                    "clase_salida": f"{a_pascal(operacion['nombre'])}Salida",
                    "entradas": entradas,
                    "salidas": salidas,
                    "por_query": envia_por_query(ruta, operacion),
                }
            )

        render(
            "app/schemas/esquema.py.jinja2",
            disposicion.ruta(disposicion.paquete_esquemas, entidad),
            entidad=entidad,
            contratos=contratos,
            importes_python=importes_python(anotaciones),
        )
        render(
            "app/routers/router.py.jinja2",
            disposicion.ruta(disposicion.paquete_rutas, entidad),
            entidad=entidad,
            contratos=contratos,
            acceso=acceso,
        )
        modulos_router.append({"modulo": entidad, "etiqueta": entidad})

    # --- Operaciones: una por operacion, con las marcas del cuerpo --------
    for operacion in pim.get("operaciones", []):
        entidad = operacion["entidad_propietaria"]
        tabla = indices["tabla_de_entidad"].get(entidad)
        render(
            "app/services/servicio.py.jinja2",
            disposicion.archivo_operacion(operacion["nombre"]),
            operacion=operacion,
            firma=firma_operacion(operacion, estilo.value),
            entidad=entidad,
            clase=modelos[tabla["nombre"]]["clase"] if tabla else "",
            modulo_modelo=modelos[tabla["nombre"]]["modulo"] if tabla else "",
            tabla=tabla,
            # La firma la escribe la plantilla, de modo que los tipos que usa los
            # importa la plantilla: dejarselo al modelo hacia que un `Decimal` en la
            # firma dependiera de que el modelo lo declarara (Fase 8b).
            importes_firma=importes_python(
                [anotacion_parametro(e) for e in operacion.get("entradas", [])]
            ),
            marca_imports=MARCA_IMPORTS,
            marca_cuerpo=MARCA_CUERPO,
            cuerpo_derivado=operacion["identificador"] in (derivadas or set()),
        )

    # --- Andamiaje comun --------------------------------------------------
    render("app/__init__.py.jinja2", "app/__init__.py")
    render("app/core/config.py.jinja2", "app/core/config.py")
    render("app/core/database.py.jinja2", "app/core/database.py")
    render("app/core/tipos.py.jinja2", "app/core/tipos.py")
    render(
        "app/models/__init__.py.jinja2",
        disposicion.ruta(disposicion.paquete_orm, "__init__"),
        modulos=modulos_modelo,
    )
    render(
        "app/routers/__init__.py.jinja2",
        disposicion.ruta(disposicion.paquete_rutas, "__init__"),
        modulos=modulos_router,
    )
    if hexagonal:
        _render_puertos_y_adaptadores(render, paquete, repositorios)
    else:
        render("app/schemas/__init__.py.jinja2", "app/schemas/__init__.py")
        render("app/services/__init__.py.jinja2", "app/services/__init__.py")
    # Se pasan los valores ya resueltos y no el PSM crudo: el artefacto puede
    # omitir el estilo —tiene valor por defecto— y `StrictUndefined` fallaria.
    # F13 (OE4): el rechazo de cada restriccion de la base en el idioma del negocio.
    mensajes_restricciones = {
        r["nombre"]: r["mensaje"]
        for t in tablas for r in t.get("restricciones", []) if r.get("mensaje")
    }
    render(
        "app/main.py.jinja2",
        "app/main.py",
        modulos=modulos_router,
        pila=pila.value,
        estilo=estilo.value,
        acceso=acceso,
        bitacora=bitacora,
        mensajes_restricciones=mensajes_restricciones,
    )
    if bitacora:
        render("app/core/bitacora.py.jinja2", ARCHIVO_BITACORA, rnfs=bitacora, acceso=acceso)
    if acceso:
        render(
            "app/core/seguridad.py.jinja2",
            "app/core/seguridad.py",
            roles=acceso["nombres"],
            permisos=acceso["permisos"],
            duenos=acceso["duenos"],
            administrador=acceso["administrador"],
        )
    # --- Politicas de calculo: una por estrategia activa (Strategy) -------
    estrategias = estrategias_aplicadas(patrones)
    if estrategias:
        paquete(
            disposicion.ruta(disposicion.paquete_politicas, "__init__"),
            "Politicas de calculo intercambiables (patron Strategy), una por regla del CIM.",
        )
    for estrategia in estrategias:
        modulo = nombre_politica(estrategia["regla"])
        render(
            "app/politicas/politica.py.jinja2",
            disposicion.archivo_politica(modulo),
            regla=estrategia["regla"],
            enunciado=estrategia.get("enunciado") or estrategia["regla"],
            operaciones=estrategia["operaciones"],
            funcion=f"{modulo}_estandar",
            marca_imports=MARCA_IMPORTS,
            marca_cuerpo=MARCA_CUERPO,
        )

    render("sql/schema.sql.jinja2", "sql/schema.sql", tablas=tablas, acceso=acceso, bitacora=bitacora)
    archivos.update(render_frontend(psm, pim, cim))
    render("requirements.txt.jinja2", "requirements.txt")
    render("env.example.jinja2", ".env.example")
    render("tests/__init__.py.jinja2", "tests/__init__.py")
    render("tests/test_salud.py.jinja2", "tests/test_salud.py")

    return archivos


def _render_puertos_y_adaptadores(render: Any, paquete: Any, repositorios: list[dict]) -> None:
    """Lo que solo tiene la hexagonal: puertos del dominio (protocolos) y adaptadores de salida (implementaciones)."""
    paquete("app/domain/__init__.py", "Nucleo del dominio: entidades y puertos, sin infraestructura.")
    render(
        "app/domain/entities/__init__.py.jinja2",
        "app/domain/entities/__init__.py",
        repositorios=repositorios,
    )
    paquete("app/domain/ports/__init__.py", "Puertos de salida que la aplicacion usa y los adaptadores implementan.")
    render("app/domain/ports/repositorio.py.jinja2", "app/domain/ports/repositorio.py")
    render(
        "app/domain/ports/unidad_de_trabajo.py.jinja2",
        "app/domain/ports/unidad_de_trabajo.py",
        repositorios=repositorios,
    )
    paquete("app/application/__init__.py", "Capa de aplicacion: los casos de uso del sistema.")
    paquete("app/application/use_cases/__init__.py", "Casos de uso, uno por operacion del PIM.")
    paquete("app/adapters/__init__.py", "Adaptadores: conectan el dominio con el mundo exterior.")
    paquete("app/adapters/inbound/__init__.py", "Adaptadores de entrada: por donde llegan las peticiones.")
    paquete("app/adapters/inbound/api/schemas/__init__.py", "Contratos de entrada y salida de la API HTTP.")
    paquete("app/adapters/outbound/__init__.py", "Adaptadores de salida: implementan los puertos del dominio.")
    paquete("app/adapters/outbound/persistence/__init__.py", "Persistencia en PostgreSQL mediante SQLAlchemy.")
    render(
        "app/adapters/outbound/persistence/repositorio_sqlalchemy.py.jinja2",
        "app/adapters/outbound/persistence/repositorio_sqlalchemy.py",
    )
    render(
        "app/adapters/outbound/persistence/unidad_de_trabajo.py.jinja2",
        "app/adapters/outbound/persistence/unidad_de_trabajo.py",
        repositorios=repositorios,
    )


def render_frontend(
    psm: dict[str, Any], pim: dict[str, Any] | None = None, cim: dict[str, Any] | None = None
) -> dict[str, str]:
    """La app del frontend (la misma para todo sistema) y su `modelo.json`, que se deduce del PSM (ADR-021)."""
    from services.modelo_frontend import construir_modelo

    if not (RAIZ_FRONTEND / "index.html").is_file():
        raise ErrorDePlantillas(
            f"{MARCA_DEFECTO_PLANTILLA} Falta la app del frontend compilada en "
            f"{RAIZ_FRONTEND}: ejecuta 'pnpm build' en frontend_base/."
        )
    archivos = {
        f"frontend/{ruta.relative_to(RAIZ_FRONTEND).as_posix()}": ruta.read_text(encoding="utf-8")
        for ruta in sorted(RAIZ_FRONTEND.rglob("*"))
        if ruta.is_file()
    }
    archivos["frontend/modelo.json"] = json.dumps(
        construir_modelo(psm, pim, cim), ensure_ascii=False, indent=2
    )
    return archivos


def _tablas_de_la_operacion(
    operacion: dict[str, Any], psm: dict[str, Any], tabla_de_entidad: dict[str, dict[str, Any]]
) -> list[str]:
    """El modulo de datos de una operacion: la tabla de su entidad, las de sus listas y las que referencian por clave foranea."""
    tablas = {t["nombre"]: t for t in psm.get("tablas", [])}
    entidades = [operacion["entidad_propietaria"]]
    entidades += [e.get("tipo_elemento") for e in operacion.get("entradas", []) if e.get("tipo_elemento")]
    propias = [
        (tabla_de_entidad.get(entidad) or {}).get("nombre")
        for entidad in entidades
    ]
    modulo: list[str] = []
    for nombre in propias:
        if not nombre or nombre in modulo:
            continue
        modulo.append(nombre)
        for clave in (tablas.get(nombre) or {}).get("claves_foraneas", []):
            referida = clave.get("tabla_referenciada")
            if referida in tablas and referida not in modulo:
                modulo.append(referida)
    return modulo


def puntos_de_extension(
    psm: dict[str, Any], pim: dict[str, Any] | None = None, patrones: dict[str, Any] | None = None
) -> list[PuntoDeExtension]:
    """Operaciones cuyo cuerpo debe escribir el modelo, con su contrato completo.

    Es lo unico que el modelo ve de la capa CODE.
    """
    from services.vista_psm import logico_de, patrones_de

    pim = logico_de(psm, pim)
    patrones = patrones_de(psm, patrones)
    indices = indexar(psm, pim)
    estilo = psm.get("estilo_arquitectonico") or EstiloArquitectonico.POR_CAPAS.value
    disposicion = disposicion_de(estilo)
    estrategias = estrategias_aplicadas(patrones)
    politicas_de: dict[str, list[str]] = {}
    for estrategia in estrategias:
        for operacion_id in estrategia["operaciones"]:
            politicas_de.setdefault(operacion_id, []).append(
                f"{disposicion.paquete_politicas}.{nombre_politica(estrategia['regla'])}"
            )
    puntos: list[PuntoDeExtension] = []
    for operacion in pim.get("operaciones", []):
        entidad = operacion["entidad_propietaria"]
        tabla = indices["tabla_de_entidad"].get(entidad) or {}
        tablas_relacionadas = _tablas_de_la_operacion(operacion, psm, indices["tabla_de_entidad"])
        puntos.append(
            PuntoDeExtension(
                identificador=operacion["identificador"],
                nombre=operacion["nombre"],
                archivo=disposicion.archivo_operacion(operacion["nombre"]),
                firma=firma_operacion(operacion, estilo),
                parametros=nombres_parametros(operacion),
                entidad=entidad,
                tabla=tabla.get("nombre", ""),
                descripcion=operacion["descripcion"],
                # Con su OCL: el agente de codigo recibe la condicion verificable (ADR-022).
                precondiciones=[texto_condicion(c) for c in operacion.get("precondiciones", [])],
                postcondiciones=[texto_condicion(c) for c in operacion.get("postcondiciones", [])],
                columnas=[c["nombre"] for c in tabla.get("columnas", [])],
                tablas_relacionadas=tablas_relacionadas,
                politicas=politicas_de.get(operacion["identificador"], []),
                elementos=[
                    {
                        "entrada": e.entrada,
                        "entidad": e.entidad,
                        "campos": [
                            {"nombre": c.nombre, "tipo": c.tipo_logico, "obligatorio": c.obligatorio, "nota": c.nota}
                            for c in e.campos
                        ],
                    }
                    for e in elementos_de(operacion, pim, psm)
                ],
            )
        )
    for estrategia in estrategias:
        modulo = nombre_politica(estrategia["regla"])
        puntos.append(
            PuntoDeExtension(
                identificador=estrategia["regla"],
                nombre=f"{modulo}_estandar",
                archivo=disposicion.archivo_politica(modulo),
                firma="",
                parametros=[],
                entidad="",
                tabla="",
                descripcion=estrategia.get("enunciado") or estrategia["regla"],
                tipo="politica",
            )
        )
    return puntos


# --------------------------------------------------------------------------
# Ensamblaje
# --------------------------------------------------------------------------


def _imports_nuevos(cuerpo: dict[str, Any], contenido: str) -> str:
    """Imports del modelo que la plantilla no haya puesto ya, para no duplicarlos."""
    presentes = {linea.strip() for linea in contenido.splitlines() if linea.strip()}
    nuevos: list[str] = []
    for linea in cuerpo.get("imports", []):
        limpia = linea.strip()
        if limpia and limpia not in presentes and limpia not in nuevos:
            nuevos.append(limpia)
    return "\n".join(nuevos)


def ensamblar(
    esqueleto: dict[str, str],
    cuerpos: list[dict[str, Any]],
    puntos: list[PuntoDeExtension],
) -> list[dict[str, str]]:
    """Inyecta los cuerpos en el esqueleto y marca de donde viene cada archivo (`origen`: plantilla, modelo o ambos)."""
    # Un cuerpo es de una operacion (origen_pim, OP-1) o de una politica de calculo
    # (origen_cim, RN-01); ambos se inyectan igual en su archivo.
    por_operacion = {
        cuerpo.get("origen_pim") or cuerpo.get("origen_cim"): cuerpo for cuerpo in cuerpos
    }
    archivo_de = {punto.identificador: punto.archivo for punto in puntos}

    archivos = dict(esqueleto)
    mixtos: set[str] = set()

    for identificador, archivo in archivo_de.items():
        cuerpo = por_operacion.get(identificador)
        if cuerpo is None or archivo not in archivos:
            # Se deja la marca intacta: el Micro-QA lo rechazara al no encontrar la
            # funcion esperada, con un mensaje que nombra la operacion ausente.
            continue

        contenido = archivos[archivo]
        contenido = contenido.replace(MARCA_IMPORTS, _imports_nuevos(cuerpo, contenido))
        contenido = contenido.replace(MARCA_CUERPO, cuerpo["codigo"].strip("\n"))
        archivos[archivo] = contenido
        if cuerpo.get("origen") in (None, "llm"):
            mixtos.add(archivo)

    # Las marcas sin sustituir quedarían como comentarios inertes y el archivo
    # compilaria, ocultando la ausencia. Se eliminan para que el Micro-QA vea el
    # archivo sin su funcion y lo rechace.
    return [
        {
            "ruta": ruta,
            "contenido": contenido.replace(MARCA_IMPORTS, "").replace(MARCA_CUERPO, ""),
            "origen": "mixto" if ruta in mixtos else "plantilla",
        }
        for ruta, contenido in sorted(archivos.items())
    ]


# --------------------------------------------------------------------------
# Contenedorizacion
# --------------------------------------------------------------------------


def render_docker(
    pila: PilaTecnologica | str,
    run_id: str,
    clave_etiqueta: str = "mda.run_id",
    autonomo: bool = False,
    usuarios_de_prueba: bool = True,
) -> dict[str, str]:
    """Genera el Dockerfile, el Compose y el `.dockerignore` del proyecto.

    Son de la capa DOCKER y no forman parte del artefacto `code`. Sin
    `usuarios_de_prueba`, la aplicacion arranca sin cuentas (despliegue normal).
    """
    from config.settings import get_settings

    pila = PilaTecnologica(pila)
    nombre = REGISTRO_DOCKER.get(pila)
    if nombre is None or not (RAIZ_PLANTILLAS / nombre).is_dir():
        raise ErrorDePlantillas(
            f"{MARCA_DEFECTO_PLANTILLA} No hay plantillas de contenedorizacion para "
            f"la pila '{pila.value}' en {RAIZ_PLANTILLAS}."
        )

    entorno = _entorno(RAIZ_PLANTILLAS / nombre)
    contexto = {
        "proyecto": nombre_proyecto_compose(run_id),
        "etiqueta": nombre_proyecto_compose(run_id),
        "imagen_python": IMAGEN_PYTHON,
        "imagen_postgres": IMAGEN_POSTGRES,
        "imagen_nginx": IMAGEN_NGINX,
        "clave_etiqueta": clave_etiqueta,
        "autonomo": autonomo,
        "usuarios_de_prueba": usuarios_de_prueba,
        "zona_horaria": get_settings().zona_horaria,
    }

    archivos: dict[str, str] = {}
    for plantilla, destino in (
        ("Dockerfile.jinja2", "Dockerfile"),
        ("docker-compose.yml.jinja2", "docker-compose.yml"),
        ("dockerignore.jinja2", ".dockerignore"),
        ("Dockerfile.web.jinja2", "Dockerfile.web"),
        ("nginx.conf.jinja2", "nginx.conf"),
    ):
        try:
            archivos[destino] = entorno.get_template(plantilla).render(**contexto)
        except TemplateError as exc:
            raise ErrorDePlantillas(
                f"{MARCA_DEFECTO_PLANTILLA} Fallo al renderizar '{plantilla}': "
                f"{type(exc).__name__}: {exc}"
            ) from exc
    return archivos


# --------------------------------------------------------------------------
# Escritura en disco
# --------------------------------------------------------------------------


def escribir_en_disco(
    archivos: list[dict[str, str]],
    run_id: str,
    directorio_base: str | Path | None = None,
) -> Path:
    """Escribe el codigo aprobado en `<generated>/<run_id>/`.

    Solo se llama despues del Micro-QA, asi no queda codigo rechazado en disco.
    """
    if directorio_base is None:
        from config.settings import get_settings

        directorio_base = get_settings().generated_output_dir

    if not run_id or Path(run_id).name != run_id or run_id in (".", ".."):
        # Sin un subdirectorio propio, la limpieza de obsoletos alcanzaria la raiz.
        raise ValueError(f"Identificador de ejecucion invalido para escribir: {run_id!r}.")
    destino = Path(directorio_base).resolve() / run_id
    destino.mkdir(parents=True, exist_ok=True)

    escritos: set[Path] = set()
    for archivo in archivos:
        ruta = (destino / archivo["ruta"]).resolve()
        # Defensa en profundidad: el esquema ya rechaza rutas absolutas y con '..',
        # pero la escritura en disco es irreversible y no debe depender de que la
        # validacion previa se haya ejecutado.
        if not ruta.is_relative_to(destino):
            raise ValueError(
                f"La ruta '{archivo['ruta']}' escapa del directorio de salida."
            )
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(archivo["contenido"], encoding="utf-8")
        escritos.add(ruta)

    retirados = _retirar_obsoletos(destino, escritos)
    logger.info(
        "Codigo generado escrito en %s (%d archivos, %d obsoletos retirados)",
        destino, len(archivos), retirados,
    )
    return destino


def _retirar_obsoletos(destino: Path, escritos: set[Path]) -> int:
    """Borra los archivos que una escritura anterior dejo y la actual ya no incluye (por ejemplo, tras renombrar una entidad)."""
    retirados = 0
    for ruta in sorted(destino.rglob("*"), reverse=True):
        if ruta.is_file() and ruta.resolve() not in escritos and ruta.is_relative_to(destino):
            ruta.unlink()
            retirados += 1
        elif ruta.is_dir() and not any(ruta.iterdir()):
            ruta.rmdir()
    return retirados
