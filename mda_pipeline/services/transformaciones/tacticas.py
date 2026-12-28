"""RNF -> tactica: los requisitos no funcionales del CIM llevados al PSM (M6d, ADR-048).

Antes los RNF se perdian despues de elegir el estilo. Esta transformacion determinista los convierte
en tacticas (por ejemplo, indices en la base) y luego se verifican en ejecucion.
"""

from __future__ import annotations

import re
from typing import Any

from schemas.layers.psm import RealizacionTactica, Tactica
from schemas.layers.requisitos import CategoriaCalidad

TABLA_BITACORA = "app_bitacora"
ARCHIVO_BITACORA = "app/core/bitacora.py"

# Operaciones de coleccion cuyo predicado filtra filas de la entidad recorrida.
_FILTRAN = {"select", "reject", "exists", "any", "one", "forAll", "isUnique", "count"}
_COMPARACIONES = {"=", "<>", "<", ">", "<=", ">="}
_LIMITE_PG = 63

_SEGUNDOS = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(milisegundos?|ms|segundos?|seg|s)\b", re.IGNORECASE
)

# Lo que cada tactica es, en palabras del negocio, y su evidencia en el sistema generado.
_DESCRIPCION: dict[Tactica, tuple[RealizacionTactica, str, list[str]]] = {
    Tactica.INDICES_DE_CONSULTA: (
        RealizacionTactica.DERIVADA,
        "Índices sobre las columnas por las que las operaciones buscan y sobre las claves foráneas.",
        [],
    ),
    Tactica.TIEMPO_DE_RESPUESTA: (
        RealizacionTactica.VERIFICADA,
        "La Macro-QA mide el tiempo de cada ruta y lo compara con la cifra del criterio medible.",
        ["Macro-QA: tiempo de cada sonda"],
    ),
    Tactica.BITACORA_DE_AUDITORIA: (
        RealizacionTactica.DERIVADA,
        "Cada escritura queda registrada con su usuario, rol, ruta, momento y resultado.",
        [TABLA_BITACORA, ARCHIVO_BITACORA],
    ),
    Tactica.CONTROL_DE_ACCESO: (
        RealizacionTactica.PLATAFORMA,
        "Inicio de sesión con token firmado y permisos por rol en cada ruta (401 y 403).",
        ["app/core/seguridad.py", "Macro-QA: permisos"],
    ),
    Tactica.CLAVES_CIFRADAS: (
        RealizacionTactica.PLATAFORMA,
        "Las claves se guardan con PBKDF2 y sal, nunca en claro.",
        ["app/core/seguridad.py"],
    ),
    Tactica.TRANSACCION_POR_OPERACION: (
        RealizacionTactica.PLATAFORMA,
        "Cada operación confirma sus cambios de una vez; si una regla falla, no queda nada a medias.",
        ["app/services/"],
    ),
    Tactica.VALIDACION_DE_ENTRADAS: (
        RealizacionTactica.PLATAFORMA,
        "Los datos se validan en la entrada (tipos y precondiciones) y en la base (CHECK, UNIQUE, claves).",
        ["app/schemas/", "sql/schema.sql"],
    ),
    Tactica.MENSAJES_DEL_NEGOCIO: (
        RealizacionTactica.PLATAFORMA,
        "Un rechazo responde con el texto de la regla del negocio que se incumplió.",
        ["app/main.py"],
    ),
    Tactica.CONTRATO_OPENAPI: (
        RealizacionTactica.PLATAFORMA,
        "La API publica su contrato OpenAPI, que otros sistemas pueden leer.",
        ["/openapi.json", "/docs"],
    ),
    Tactica.CONTENEDORES: (
        RealizacionTactica.PLATAFORMA,
        "La aplicación y su base corren en contenedores: se instalan igual en cualquier equipo.",
        ["Dockerfile", "docker-compose.yml"],
    ),
    Tactica.ESTILO_ARQUITECTONICO: (
        RealizacionTactica.PLATAFORMA,
        "El código sigue el estilo elegido en la capa ARQ y cada archivo cita el modelo del que sale.",
        [],
    ),
    Tactica.CRITERIOS_DE_ACEPTACION: (
        RealizacionTactica.VERIFICADA,
        "La Macro-QA ejecuta los criterios de aceptación del dueño sobre la aplicación en marcha.",
        ["Macro-QA: aceptacion"],
    ),
}

# Categoria de ISO/IEC 25010 -> tacticas, en orden. Proteccion no tiene ninguna.
CATALOGO: dict[CategoriaCalidad, tuple[Tactica, ...]] = {
    CategoriaCalidad.EFICIENCIA_DE_DESEMPENO: (Tactica.INDICES_DE_CONSULTA, Tactica.TIEMPO_DE_RESPUESTA),
    CategoriaCalidad.SEGURIDAD: (
        Tactica.CONTROL_DE_ACCESO, Tactica.CLAVES_CIFRADAS, Tactica.BITACORA_DE_AUDITORIA,
    ),
    CategoriaCalidad.FIABILIDAD: (Tactica.TRANSACCION_POR_OPERACION, Tactica.VALIDACION_DE_ENTRADAS),
    CategoriaCalidad.CAPACIDAD_DE_INTERACCION: (Tactica.MENSAJES_DEL_NEGOCIO,),
    CategoriaCalidad.COMPATIBILIDAD: (Tactica.CONTRATO_OPENAPI,),
    CategoriaCalidad.FLEXIBILIDAD: (Tactica.CONTENEDORES,),
    CategoriaCalidad.MANTENIBILIDAD: (Tactica.ESTILO_ARQUITECTONICO,),
    CategoriaCalidad.ADECUACION_FUNCIONAL: (Tactica.CRITERIOS_DE_ACEPTACION,),
    CategoriaCalidad.PROTECCION: (),
}

_SIN_TACTICA = {
    CategoriaCalidad.PROTECCION: (
        "El catálogo no tiene tácticas de protección (seguridad física de personas o bienes): "
        "queda como limitación declarada."
    ),
}


def umbral_en_segundos(criterio: str | None) -> float | None:
    """La cifra de tiempo del criterio medible ('menos de 2 segundos' -> 2.0), si la hay."""
    coincidencia = _SEGUNDOS.search(criterio or "")
    if not coincidencia:
        return None
    valor = float(coincidencia.group(1).replace(",", "."))
    unidad = coincidencia.group(2).casefold()
    segundos = valor / 1000 if unidad.startswith(("ms", "mili")) else valor
    return segundos if segundos > 0 else None


def columnas_de_consulta(pim: dict[str, Any]) -> dict[str, set[str]]:
    """Entidad -> atributos que el OCL compara al recorrer sus filas: son las busquedas que la base hara por esa columna."""
    from services.ocl.sintaxis import Binaria, Coleccion, ErrorOCL, Llamada, Navegacion, Variable, analizar
    from schemas.layers.pim import _nodos

    atributos = {
        e["identificador"]: {a["nombre"] for a in e.get("atributos", [])}
        for e in pim.get("entidades", [])
    }
    from schemas.layers.pim import Naturaleza
    from services.transformaciones.pim_a_psm import naturaleza_de

    columnas: dict[str, set[str]] = {}
    for operacion in pim.get("operaciones", []):
        # Las precondiciones se evaluan buscando filas; las postcondiciones solo son
        # busquedas en una consulta o un listado (en un alta describen lo que se crea).
        condiciones = list(operacion.get("precondiciones", []))
        if naturaleza_de(operacion)[0] in (Naturaleza.CONSULTA, Naturaleza.LISTADO):
            condiciones += operacion.get("postcondiciones", [])
        for condicion in condiciones:
            ocl = condicion.get("ocl") if isinstance(condicion, dict) else None
            if not ocl:
                continue
            try:
                arbol = analizar(ocl)
            except (ErrorOCL, Exception):  # noqa: BLE001 - un OCL invalido no aporta indices
                continue
            for nodo in _nodos(arbol):
                if not (
                    isinstance(nodo, Coleccion) and nodo.operacion in _FILTRAN and nodo.iterador
                    and isinstance(nodo.origen, Llamada) and nodo.origen.nombre == "allInstances"
                    and isinstance(nodo.origen.origen, Variable) and nodo.origen.origen.nombre in atributos
                ):
                    continue
                entidad = nodo.origen.origen.nombre
                def de_la_fila(n: Any) -> bool:
                    return any(isinstance(v, Variable) and v.nombre == nodo.iterador for v in _nodos(n))

                for interno in _nodos(nodo.argumento):
                    if not (isinstance(interno, Binaria) and interno.operador in _COMPARACIONES):
                        continue
                    # `e.a = x` busca por a; `e.stock <= e.minimo` compara dos columnas de
                    # la misma fila y ningun indice la acelera.
                    for lado, otro in ((interno.izquierda, interno.derecha), (interno.derecha, interno.izquierda)):
                        if (
                            isinstance(lado, Navegacion) and isinstance(lado.origen, Variable)
                            and lado.origen.nombre == nodo.iterador and lado.nombre in atributos[entidad]
                            and not de_la_fila(otro)
                        ):
                            columnas.setdefault(entidad, set()).add(lado.nombre)
    return columnas


def _nombre_indice(tabla: str, columna: str) -> str:
    return f"ix_{tabla}_{columna}"[:_LIMITE_PG]


def _ya_indexadas(tabla: dict[str, Any]) -> set[str]:
    """La clave primaria y la primera columna de cada UNIQUE: PostgreSQL ya las indexa."""
    ya = {c["nombre"] for c in tabla["columnas"] if c.get("clave_primaria")}
    for restriccion in tabla.get("restricciones", []):
        if restriccion.get("tipo") == "unica":
            ya.add(restriccion["expresion"].split(",")[0].strip())
    return ya


def indices_para(tablas: list[dict[str, Any]], pim: dict[str, Any], rnf: str) -> list[str]:
    """Agrega a las tablas los indices de consulta de un RNF y devuelve sus nombres, sin duplicar los que ya existen."""
    buscadas = columnas_de_consulta(pim)
    principal: dict[str, dict[str, Any]] = {}
    for tabla in tablas:
        principal.setdefault(tabla["origen_pim"], tabla)
    existentes = {i["nombre"] for t in tablas for i in t.get("indices", [])}
    nombres: list[str] = []
    for tabla in tablas:
        columnas = {c["nombre"] for c in tabla["columnas"]}
        candidatas = {f["columna"] for f in tabla.get("claves_foraneas", [])}
        if principal.get(tabla["origen_pim"]) is tabla:
            candidatas |= buscadas.get(tabla["origen_pim"], set()) & columnas
        for columna in sorted(candidatas - _ya_indexadas(tabla)):
            nombre = _nombre_indice(tabla["nombre"], columna)
            if nombre in existentes:
                nombres.append(nombre)
                continue
            tabla.setdefault("indices", []).append({"nombre": nombre, "columnas": [columna], "origen_rnf": rnf})
            existentes.add(nombre)
            nombres.append(nombre)
    return nombres


def derivar_tacticas(
    no_funcionales: list[dict[str, Any]] | None,
    tablas: list[dict[str, Any]],
    pim: dict[str, Any],
    estilo: str,
    retiradas: list[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(tacticas, rnf_sin_tactica) de los RNF del CIM; agrega los indices a las tablas."""
    retiradas = set(retiradas or [])
    con_acceso = bool((pim.get("acceso") or {}).get("roles"))
    tacticas: list[dict[str, Any]] = []
    sin_tactica: list[dict[str, Any]] = []
    for rnf in no_funcionales or []:
        identificador = rnf["identificador"]
        categoria = CategoriaCalidad(rnf["categoria"]) if not isinstance(rnf["categoria"], CategoriaCalidad) else rnf["categoria"]
        aplicadas = 0
        for tactica in CATALOGO.get(categoria, ()):
            if f"{identificador}:{tactica.value}" in retiradas:
                continue
            realizacion, descripcion, elementos = _DESCRIPCION[tactica]
            elementos = list(elementos)
            umbral = None
            if tactica in (Tactica.CONTROL_DE_ACCESO, Tactica.CLAVES_CIFRADAS) and not con_acceso:
                continue  # sin roles en el PIM no hay inicio de sesion que citar
            if tactica is Tactica.INDICES_DE_CONSULTA:
                elementos = indices_para(tablas, pim, identificador)
                if not elementos:
                    continue
            elif tactica is Tactica.TIEMPO_DE_RESPUESTA:
                umbral = umbral_en_segundos(rnf.get("criterio_medible")) or umbral_en_segundos(rnf.get("enunciado"))
                if umbral is None:
                    continue
                descripcion = f"{descripcion} Umbral: {umbral:g} s."
            elif tactica is Tactica.ESTILO_ARQUITECTONICO:
                elementos = [f"estilo {estilo}"]
            elif tactica in (Tactica.TRANSACCION_POR_OPERACION, Tactica.VALIDACION_DE_ENTRADAS):
                # La evidencia vive donde el estilo pone las operaciones y los esquemas.
                from services.disposicion import disposicion_de

                disposicion = disposicion_de(estilo)
                paquete = (
                    disposicion.paquete_operaciones if tactica is Tactica.TRANSACCION_POR_OPERACION
                    else disposicion.paquete_esquemas
                )
                elementos = [paquete.replace(".", "/") + "/", *elementos[1:]]
            tacticas.append({
                "rnf": identificador,
                "categoria": categoria.value,
                "tactica": tactica.value,
                "realizacion": realizacion.value,
                "descripcion": descripcion,
                "elementos": elementos,
                "umbral_segundos": umbral,
            })
            aplicadas += 1
        if not aplicadas:
            motivo = _SIN_TACTICA.get(categoria) or (
                "Las tácticas del catálogo para esta categoría no aplican a este sistema "
                "o el usuario las retiró."
            )
            sin_tactica.append({"rnf": identificador, "categoria": categoria.value, "motivo": motivo})
    return tacticas, sin_tactica


def usa_bitacora(psm: dict[str, Any]) -> bool:
    return any(t.get("tactica") == Tactica.BITACORA_DE_AUDITORIA.value for t in psm.get("tacticas") or [])


# --------------------------------------------------------------------------
# Verificacion en la Macro-QA
# --------------------------------------------------------------------------

_SQL_INDICES = "SELECT 'ix:' || indexname FROM pg_indexes WHERE schemaname = 'public';"
_SQL_BITACORA = f"SELECT 'bitacora:' || count(*) FROM {TABLA_BITACORA};"


def consultar_tacticas(entorno: Any, psm: dict[str, Any]) -> dict[str, Any] | None:
    """Lo que solo la base en marcha muestra: los indices creados y las filas de la bitacora."""
    if not psm.get("tacticas"):
        return None
    sql = _SQL_INDICES + ("\n" + _SQL_BITACORA if usa_bitacora(psm) else "")
    salida = entorno.ejecutar_sql(sql)
    if salida is None or not salida.exito:
        return {"indices": None, "bitacora": None}
    indices: set[str] = set()
    bitacora: int | None = None
    for linea in (salida.salida or "").splitlines():
        linea = linea.strip()
        if linea.startswith("ix:"):
            indices.add(linea[3:])
        elif linea.startswith("bitacora:"):
            bitacora = int(linea.split(":", 1)[1])
    return {"indices": indices, "bitacora": bitacora}


def _campo(objeto: Any, nombre: str, defecto: Any = None) -> Any:
    if isinstance(objeto, dict):
        return objeto.get(nombre, defecto)
    return getattr(objeto, nombre, defecto)


def verificar_tacticas(
    psm: dict[str, Any],
    archivos: list[dict[str, Any]],
    sondas: list[Any],
    permisos: list[Any],
    aceptacion: Any,
    en_la_base: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Cada tactica del PSM con su comprobacion (cumple: True, False o None si no se pudo)."""
    rutas = {a.get("ruta", "") for a in archivos}
    contenido = {a.get("ruta", ""): a.get("contenido", "") for a in archivos}
    corrio = en_la_base is not None
    escrituras = [s for s in sondas if str(_campo(_campo(s, "metodo"), "value", _campo(s, "metodo"))) != "GET"]

    def hay(prefijo: str) -> bool:
        return any(r == prefijo or r.startswith(prefijo) for r in rutas)

    resultado: list[dict[str, Any]] = []
    for tactica in psm.get("tacticas") or []:
        tipo = Tactica(tactica["tactica"])
        cumple: bool | None = None
        detalle = ""
        if tipo is Tactica.INDICES_DE_CONSULTA:
            esperados = set(tactica.get("elementos") or [])
            creados = (en_la_base or {}).get("indices")
            if creados is not None:
                faltan = sorted(esperados - creados)
                cumple = not faltan
                detalle = f"{len(esperados) - len(faltan)} de {len(esperados)} indices creados" + (
                    f"; faltan {faltan}" if faltan else ""
                )
        elif tipo is Tactica.TIEMPO_DE_RESPUESTA:
            umbral = tactica.get("umbral_segundos")
            tiempos = [float(_campo(s, "segundos", 0) or 0) for s in sondas]
            if tiempos and umbral:
                peor = max(tiempos)
                cumple = peor <= umbral
                detalle = f"la ruta mas lenta tardo {peor:.3f} s de {len(tiempos)} medidas (umbral {umbral:g} s)"
        elif tipo is Tactica.BITACORA_DE_AUDITORIA:
            filas = (en_la_base or {}).get("bitacora")
            if filas is not None:
                cumple = filas > 0 if escrituras else True
                detalle = f"{filas} filas en {TABLA_BITACORA} tras {len(escrituras)} sondas de escritura"
        elif tipo is Tactica.CONTROL_DE_ACCESO:
            if permisos:
                conformes = sum(1 for p in permisos if _campo(p, "conforme"))
                cumple = conformes == len(permisos)
                detalle = f"{conformes} de {len(permisos)} accesos no permitidos respondieron 403"
            elif corrio:
                cumple = hay("app/core/seguridad.py")
                detalle = "sin operaciones restringidas que probar; la app exige inicio de sesion"
        elif tipo is Tactica.CLAVES_CIFRADAS:
            cumple = "pbkdf2_hmac" in contenido.get("app/core/seguridad.py", "")
            detalle = "claves con PBKDF2 en app/core/seguridad.py" if cumple else "app/core/seguridad.py no cifra las claves"
        elif tipo is Tactica.CRITERIOS_DE_ACEPTACION:
            if aceptacion is not None:
                cumplidos = int(_campo(aceptacion, "cumplidos", 0) or 0)
                no_cumplidos = int(_campo(aceptacion, "no_cumplidos", 0) or 0)
                cumple = cumplidos > 0 and no_cumplidos == 0
                detalle = f"{cumplidos} criterios cumplidos, {no_cumplidos} no cumplidos"
        elif tipo is Tactica.CONTENEDORES:
            cumple = corrio or None
            detalle = "la aplicacion se construyo y corrio en contenedores" if corrio else ""
        else:
            evidencia = [e for e in tactica.get("elementos") or [] if "/" in e and not e.startswith("/")]
            if evidencia:
                presentes = [e for e in evidencia if hay(e)]
                cumple = len(presentes) == len(evidencia)
                detalle = f"evidencia en {', '.join(presentes) or 'ningun archivo'}"
            else:
                cumple = corrio or None
                detalle = "la garantiza la plataforma"
        resultado.append({
            "rnf": tactica["rnf"],
            "tactica": tipo.value,
            "realizacion": tactica["realizacion"],
            "cumple": cumple,
            "detalle": detalle[:500],
        })
    return resultado
