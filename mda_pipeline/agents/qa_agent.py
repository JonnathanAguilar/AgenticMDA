"""Macro-QA: prueba el sistema generado mientras se ejecuta.

El Micro-QA revisa artefactos (JSON, codigo). La Macro-QA levanta el sistema en Docker, aplica el
DDL y prueba cada ruta del PSM con sondas, el oraculo OCL y los criterios de aceptacion. El
resultado es un informe con un nivel de 0 a 4.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from schemas.layers.docker import (
    Atribucion,
    ClasificacionSonda,
    DockerReport,
    Etapa,
    NombreEtapa,
    ResultadoDueno,
    ResultadoPermiso,
    ResultadoSonda,
    Veredicto,
    VerificacionPostcondicion,
    MotivoRechazo,
    clasificar_codigo,
    metricas_de,
    motivo_de_rechazo,
)
from services.docker_service import (
    Ejecutor,
    PUERTO_WEB,
    EntornoCompose,
    docker_disponible,
    entorno_compose,
    recortar,
)
from services.m2t_filtros import envia_por_query, nombre_proyecto_compose, tipo_python_logico
from services.m2t_service import (
    ErrorDePlantillas,
    columnas_para_tipos,
    escribir_en_disco,
    indexar,
    render_docker,
    resolver_tipo_campo,
)
from services.ocl.satisfacer import satisfacer
from services.oraculo import Contrato, Oraculo, OraculoProceso, contratos, programa_oraculo
from services.transformaciones.crud import maestras
from services.transformaciones.tacticas import consultar_tacticas, verificar_tacticas
from services.trazabilidad import trazar_rechazo

logger = logging.getLogger(__name__)

# Fases de las sondas (R2-F1). Primero todas las altas, en orden de dependencias,
# para que las demas rutas encuentren las filas que necesitan; despues lecturas,
# acciones y actualizaciones; los borrados al final, en orden inverso, para no
# retirar lo que otras rutas usan.
_FASE_ALTA, _FASE_LECTURA, _FASE_ACCION, _FASE_ACTUALIZACION, _FASE_BORRADO = range(5)

_PARAMETRO_RUTA = re.compile(r"\{([^{}]+)\}")

# UUID fijo: las sondas deben ser reproducibles entre ejecuciones.
_UUID_SINTETICO = "00000000-0000-4000-8000-000000000001"

# R3-F3: una fecha que el OCL compara como posterior a `ahora` (`vence > ahora`) recibe
# hoy mas estos dias; con la fecha de hoy, la sonda caia justo en el limite de la regla.
_DIAS_FECHA_FUTURA = 30
_FUTURA_IZQUIERDA = re.compile(r"(\w+)\s*>=?\s*ahora\b")
_FUTURA_DERECHA = re.compile(r"\bahora\s*<=?\s*(?:\w+\.)*(\w+)")

# R3-F3: la fila desechable de un borrado cambia el prefijo de sus textos sinteticos por
# otro del mismo largo: no choca con las columnas unicas ni con sus longitudes.
_PREFIJO_SONDA, _PREFIJO_DESECHABLE = "sonda-", "borra-"

# Directorio de trabajo del servicio dentro de la imagen (WORKDIR del Dockerfile).
_RAIZ_EN_CONTENEDOR = "/app/"


# --------------------------------------------------------------------------
# Planificacion de las sondas
# --------------------------------------------------------------------------


Capturados = dict[str, dict[str, Any]]
"""Valores devueltos por las sondas conformes, por entidad del PIM: `{"invoice": {...}}`.

Por entidad y no en un diccionario plano (R2-F1): con uno plano, el `id` de un
producto recien creado pisaba el de la factura y la sonda siguiente operaba sobre
la fila equivocada.
"""


@dataclass(frozen=True)
class Referencia:
    """Un valor que debe salir de una fila ya creada por otra sonda: entidad, campo y si es obligatorio."""

    entidad: str
    campo: str
    obligatoria: bool

    def etiqueta(self) -> str:
        return f"{self.entidad}.{self.campo}"


@dataclass(frozen=True)
class CampoSonda:
    """Campo del cuerpo de una sonda, con su valor sintetico por defecto."""

    nombre: str
    valor: Any
    referencia: Referencia | None = None


def _resolver(campo: CampoSonda, capturados: Capturados) -> Any:
    """Valor del campo: el capturado si es una referencia que existe; si no, el sintetico."""
    valor = _materializar(campo.valor, capturados)
    if campo.referencia is None:
        return valor
    fila = capturados.get(campo.referencia.entidad, {})
    if campo.referencia.campo in fila:
        return fila[campo.referencia.campo]
    return valor if campo.referencia.obligatoria else None


@dataclass(frozen=True)
class _Anidada:
    """Referencia dentro de un elemento de una lista (p. ej. la linea de una venta)."""

    referencia: Referencia
    defecto: Any


def _materializar(valor: Any, capturados: Capturados) -> Any:
    if isinstance(valor, _Anidada):
        fila = capturados.get(valor.referencia.entidad, {})
        if valor.referencia.campo in fila:
            return fila[valor.referencia.campo]
        return valor.defecto if valor.referencia.obligatoria else None
    if isinstance(valor, list):
        return [_materializar(v, capturados) for v in valor]
    if isinstance(valor, dict):
        return {k: _materializar(v, capturados) for k, v in valor.items()}
    return valor


def _anidadas(valor: Any) -> list[Referencia]:
    if isinstance(valor, _Anidada):
        return [valor.referencia]
    if isinstance(valor, list):
        return [r for v in valor for r in _anidadas(v)]
    if isinstance(valor, dict):
        return [r for v in valor.values() for r in _anidadas(v)]
    return []


@dataclass(frozen=True)
class Sonda:
    """Invocacion planificada de una ruta del PSM."""

    metodo: str
    ruta: str
    origen_pim: str
    codigo_esperado: int
    campos: tuple[CampoSonda, ...] = ()
    # Parametros de la ruta que no estan en el cuerpo, con su referencia.
    parametros_ruta: tuple[CampoSonda, ...] = ()
    # Las entradas viajan por query (GET sin listas), como las espera el router.
    por_query: bool = False
    # Entidad propietaria de la operacion: sus respuestas alimentan `capturados`.
    entidad: str = ""
    fase: int = _FASE_ACCION
    # Campos que se ajustaron para cumplir las invariantes simples, y si se logro.
    ajustados: tuple[str, ...] = ()
    invariantes_cumplidas: bool = True
    # R3-F3: el alta que crea, justo antes de un borrado, una fila que nada usa. Las bajas
    # de catalogo exigen que ningun documento use la fila (crud.py), y las sondas
    # anteriores ya la usaron: borrar esa fila mediria la precondicion, no la baja.
    preparacion: Sonda | None = None
    # R3-F3: la misma alta con otro valor admitido en sus enumeraciones, para reintentarla si
    # choca con una fila unica que ya existia (el rol 'dueno' sembrado para iniciar sesion).
    alternativa: Sonda | None = None

    def cuerpo(self, capturados: Capturados) -> dict[str, Any] | None:
        """Cuerpo JSON de la peticion, o None si la ruta no recibe entrada.

        Un valor capturado de una respuesta anterior tiene prioridad sobre el sintetico.
        """
        if not self.campos:
            return None
        return {c.nombre: _resolver(c, capturados) for c in self.campos}

    def ruta_invocada(self, capturados: Capturados) -> str:
        """Ruta con sus parametros sustituidos."""
        valores = {c.nombre: _resolver(c, capturados) for c in self.parametros_ruta}
        valores.update(self.cuerpo(capturados) or {})

        def sustituir(coincidencia: re.Match[str]) -> str:
            valor = valores.get(coincidencia.group(1))
            return quote(str(1 if valor is None else valor), safe="")

        return _PARAMETRO_RUTA.sub(sustituir, self.ruta)

    def referencias(self) -> list[Referencia]:
        """Filas de otras sondas que la peticion usa: parametros, campos y lineas."""
        return [
            referencia
            for campo in (*self.parametros_ruta, *self.campos)
            for referencia in ([campo.referencia] if campo.referencia else []) + _anidadas(campo.valor)
        ]

    def dependencia_faltante(
        self, capturados: Capturados, altas_fallidas: frozenset[str] | set[str] = frozenset()
    ) -> str | None:
        """La primera fila obligatoria que ninguna sonda anterior pudo crear."""
        for referencia in self.referencias():
            if not referencia.obligatoria:
                continue
            if referencia.entidad in altas_fallidas:
                return f"{referencia.etiqueta()} (su alta fallo)"
            if referencia.campo not in capturados.get(referencia.entidad, {}):
                return referencia.etiqueta()
        return None


def ahora_del_negocio() -> datetime:
    """La hora local del negocio (`ZONA_HORARIA`), sin zona: la que guarda el servicio generado (M4)."""
    from config.settings import get_settings

    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo(get_settings().zona_horaria)).replace(tzinfo=None)
    except Exception:  # noqa: BLE001
        return datetime.now()


def valor_sintetico(
    anotacion: str,
    indice: int,
    valores_admitidos: list[str] | None = None,
    longitud: int | None = None,
    minima: int | None = None,
    futura: bool = False,
) -> Any:
    """Valor valido para un campo segun su anotacion de Python.

    Los textos llevan el indice de la sonda para no chocar en columnas unicas, y se
    rellenan hasta la longitud minima que fija el negocio (un RUC de 13 caracteres).
    Una fecha `futura` es la que el OCL exige posterior a `ahora` (un vencimiento).
    """
    if valores_admitidos:
        return valores_admitidos[0]
    if anotacion == "int":
        return 1
    if anotacion == "Decimal":
        return "10.00"
    if anotacion == "bool":
        return True
    desfase = timedelta(days=_DIAS_FECHA_FUTURA if futura else 0)
    if anotacion == "date":
        return (ahora_del_negocio() + desfase).date().isoformat()
    if anotacion == "datetime":
        return (ahora_del_negocio() + desfase).replace(microsecond=0).isoformat()
    if anotacion == "Mes":
        # M2: un mes AAAA-MM; antes un 'texto' sin formato recibia 'sonda-N' (D9).
        return ahora_del_negocio().strftime("%Y-%m")
    if anotacion == "UUID":
        return _UUID_SINTETICO
    if anotacion == "dict":
        return {}
    texto = f"sonda-{indice}"
    if minima and len(texto) < minima:
        # Un texto que el negocio obliga a tener N caracteres es un numero de documento (RUC,
        # cedula, celular): solo digitos. Antes 'sonda-6000' cumplia la longitud pero no los
        # digitos, y el alta del proveedor se rechazaba arrastrando 5 rutas (F12, OE4).
        texto = str(indice).rjust(minima, "0")
    return texto[:longitud] if longitud else texto


def valor_de_lista(
    anotacion: str,
    entrada: dict[str, Any],
    pim: dict[str, Any],
    indice: int,
    psm: dict[str, Any] | None = None,
    operacion: dict[str, Any] | None = None,
    efectos: EfectosDeExistencia | None = None,
) -> list[Any]:
    """Lista de un elemento para una entrada de tipo lista: de escalares o de objetos con los campos del contrato."""
    if anotacion != "list[dict]":
        return [valor_sintetico(anotacion[len("list["):-1], indice)]
    if operacion is not None and psm:
        from services.transformaciones.detalle import elemento_de

        contrato = elemento_de(operacion, entrada, pim, psm)
        if contrato is not None:
            return [_elemento_segun_contrato(contrato, pim, psm, indice, efectos, operacion.get("identificador", ""))]
    elemento = entrada.get("tipo_elemento")
    entidad = next(
        (e for e in pim.get("entidades", []) if e.get("identificador") == elemento), {}
    )
    atributos = entidad.get("atributos", [])
    anotaciones = {a["nombre"]: tipo_python_logico(a["tipo_logico"]) for a in atributos}
    objeto = {
        a["nombre"]: valor_sintetico(
            anotaciones[a["nombre"]], indice, a.get("valores_admitidos") or None
        )
        for a in atributos
    }
    objeto = satisfacer(objeto, _invariantes(pim, elemento or ""), anotaciones).valores
    for atributo in atributos:
        referencia = referencia_de(
            atributo["nombre"], elemento or "", pim, psm or {},
            es_parametro=False,
            obligatorio=bool(atributo.get("obligatorio")),
            es_alta=True,
        )
        if referencia is not None:
            objeto[atributo["nombre"]] = _Anidada(referencia, objeto[atributo["nombre"]])
    return [objeto]


def _elemento_segun_contrato(
    contrato: Any,
    pim: dict[str, Any],
    psm: dict[str, Any],
    indice: int,
    efectos: EfectosDeExistencia | None = None,
    operacion: str = "",
) -> dict[str, Any]:
    """Un elemento con los campos obligatorios de su contrato (C2)."""
    entidad = next((e for e in pim.get("entidades", []) if e.get("identificador") == contrato.entidad), {})
    admitidos = {a["nombre"]: a.get("valores_admitidos") for a in entidad.get("atributos", [])}
    atributos = [c for c in contrato.campos if c.origen == "atributo" and c.obligatorio]
    anotaciones = {c.nombre: tipo_python_logico(c.tipo_logico) for c in atributos}
    objeto: dict[str, Any] = {
        c.nombre: valor_sintetico(anotaciones[c.nombre], indice, admitidos.get(c.nombre) or None)
        for c in atributos
    }
    if efectos is not None:
        for nombre, anotacion in anotaciones.items():
            cantidad = efectos.cantidad(operacion, nombre, anotacion, es_alta=False)
            if cantidad is not None:
                objeto[nombre] = cantidad
    # Solo las invariantes que hablan de los campos enviados: las demas las cumple el
    # sistema al completar el elemento (valores copiados y calculados).
    propias = [
        ocl for ocl in _invariantes(pim, contrato.entidad)
        if set(re.findall(r"self\.(\w+)", ocl)) <= set(objeto)
    ]
    objeto = satisfacer(objeto, propias, anotaciones).valores
    for campo in contrato.campos:
        if campo.origen == "foranea" and campo.entidad_referenciada:
            objeto[campo.nombre] = _Anidada(
                Referencia(campo.entidad_referenciada, "id", campo.obligatorio), 1
            )
        elif campo.nombre in objeto:
            # Un atributo que nombra otra fila (`customer_id`) sin clave en el PSM.
            referencia = referencia_de(
                campo.nombre, contrato.entidad, pim, psm,
                es_parametro=False, obligatorio=campo.obligatorio, es_alta=True,
            )
            if referencia is not None:
                objeto[campo.nombre] = _Anidada(referencia, objeto[campo.nombre])
    return objeto


def _valores_admitidos(pim: dict[str, Any], entidad: str, campo: str) -> list[str]:
    """Valores de enumeracion de un campo, buscando primero en su entidad."""
    entidades = sorted(
        pim.get("entidades", []), key=lambda e: e.get("identificador") != entidad
    )
    for ent in entidades:
        for atributo in ent.get("atributos", []):
            if atributo.get("nombre") == campo and atributo.get("valores_admitidos"):
                return list(atributo["valores_admitidos"])
    return []


def _entidad_de_tabla(psm: dict[str, Any]) -> dict[str, str]:
    return {t["nombre"]: t["origen_pim"] for t in psm.get("tablas", [])}


def _claves_foraneas(psm: dict[str, Any], entidad: str) -> dict[str, Referencia]:
    """Columna local -> fila referenciada, en todas las tablas de una entidad."""
    entidades = _entidad_de_tabla(psm)
    claves: dict[str, Referencia] = {}
    for tabla in psm.get("tablas", []):
        if tabla["origen_pim"] != entidad:
            continue
        nulables = {c["nombre"] for c in tabla["columnas"] if c.get("nulable")}
        for clave in tabla.get("claves_foraneas", []):
            destino = entidades.get(clave["tabla_referenciada"])
            if destino and destino != entidad:
                claves[clave["columna"]] = Referencia(
                    destino, clave["columna_referenciada"], clave["columna"] not in nulables
                )
    return claves


def _entidad_por_prefijo(campo: str, pim: dict[str, Any], psm: dict[str, Any]) -> str | None:
    """`product_id` -> 'product' si existe esa entidad (o una tabla 'products')."""
    if not campo.endswith("_id"):
        return None
    prefijo = campo[: -len("_id")]
    identificadores = {e["identificador"] for e in pim.get("entidades", [])}
    if prefijo in identificadores:
        return prefijo
    return _entidad_de_tabla(psm).get(prefijo) or _entidad_de_tabla(psm).get(f"{prefijo}s")


def referencia_de(
    campo: str,
    entidad: str,
    pim: dict[str, Any],
    psm: dict[str, Any],
    es_parametro: bool,
    obligatorio: bool,
    es_alta: bool,
) -> Referencia | None:
    """Si el campo debe tomarse de una fila ya creada, cual: clave foranea del PSM, `id` o `<entidad>_id`."""
    claves = _claves_foraneas(psm, entidad)
    if campo in claves:
        destino = claves[campo]
        return Referencia(destino.entidad, destino.campo, es_parametro or obligatorio)
    if campo == "id" and not es_alta:
        return Referencia(entidad, "id", True)
    destino_prefijo = _entidad_por_prefijo(campo, pim, psm)
    if destino_prefijo and (destino_prefijo != entidad or not es_alta):
        return Referencia(destino_prefijo, "id", es_parametro or obligatorio)
    if es_parametro:
        return Referencia(entidad, campo, True)
    natural = next(
        (e.get("identificador_natural") or [] for e in pim.get("entidades", []) if e["identificador"] == entidad),
        [],
    )
    if campo in natural and not es_alta:
        return Referencia(entidad, campo, False)
    return None


def _invariantes(pim: dict[str, Any], entidad: str) -> list[str]:
    for ent in pim.get("entidades", []):
        if ent["identificador"] == entidad:
            return [i.get("ocl", "") for i in ent.get("invariantes", []) if i.get("ocl")]
    return []


def _textos_ocl(nodo: Any) -> list[str]:
    if isinstance(nodo, dict):
        return [t for clave, v in nodo.items()
                for t in ([v] if clave == "ocl" and isinstance(v, str) else _textos_ocl(v))]
    if isinstance(nodo, list):
        return [t for v in nodo for t in _textos_ocl(v)]
    return []


def fechas_futuras(pim: dict[str, Any]) -> frozenset[str]:
    """Atributos que algun OCL del PIM exige posteriores a `ahora` (`b.expiry_date > ahora`)."""
    nombres: set[str] = set()
    for texto in _textos_ocl(pim):
        nombres.update(m.rsplit(".", 1)[-1] for m in _FUTURA_IZQUIERDA.findall(texto))
        nombres.update(_FUTURA_DERECHA.findall(texto))
    return frozenset(nombres)


def _desechable(valor: Any) -> Any:
    """El mismo valor con otros textos sinteticos: la fila que crea no choca con la original."""
    if isinstance(valor, str) and valor.startswith(_PREFIJO_SONDA):
        return _PREFIJO_DESECHABLE + valor[len(_PREFIJO_SONDA):]
    if isinstance(valor, str) and len(valor) >= 8 and valor.isdigit():
        # Un numero de documento sintetico (F12): otro con los mismos digitos de largo.
        return "9" + valor[1:]
    if isinstance(valor, list):
        return [_desechable(v) for v in valor]
    if isinstance(valor, dict):
        return {k: _desechable(v) for k, v in valor.items()}
    return valor


def _orden_topologico(
    psm: dict[str, Any],
    pim: dict[str, Any],
    dependencias: dict[str, dict[str, bool]] | None = None,
) -> list[str]:
    """Entidades ordenadas para que una fila exista antes que las que la referencian."""
    entidades = [e["identificador"] for e in pim.get("entidades", [])]
    for tabla in psm.get("tablas", []):
        if tabla["origen_pim"] not in entidades:
            entidades.append(tabla["origen_pim"])
    aristas: dict[str, dict[str, bool]] = {e: {} for e in entidades}  # e -> {depende_de: fuerte}
    for entidad in entidades:
        for referencia in _claves_foraneas(psm, entidad).values():
            if referencia.entidad in aristas:
                previo = aristas[entidad].get(referencia.entidad, False)
                aristas[entidad][referencia.entidad] = previo or referencia.obligatoria
    for entidad, destinos in (dependencias or {}).items():
        for destino, fuerte in destinos.items():
            if entidad in aristas and destino in aristas and destino != entidad:
                aristas[entidad][destino] = aristas[entidad].get(destino, False) or fuerte

    orden: list[str] = []
    pendientes = list(entidades)
    while pendientes:
        listas = [
            e for e in pendientes if all(d in orden or d == e for d in aristas[e])
        ] or [
            e for e in pendientes
            if all(d in orden or d == e or not fuerte for d, fuerte in aristas[e].items())
        ] or pendientes[:1]
        orden.append(listas[0])
        pendientes.remove(listas[0])
    return orden


# Cantidades de las sondas que mueven una existencia (M5): se resta poco y se repone
# mucho. Con la misma cantidad para todo, la primera salida dejaba la existencia en 0 y
# la perdida o la venta siguiente se rechazaba por la regla de stock: un dato de la
# sonda, no un defecto del codigo (regresion de M4, complejo c6).
_CANTIDAD_CONSUMO = {"int": 1, "Decimal": "1.00"}
_CANTIDAD_REPOSICION = {"int": 100, "Decimal": "100.00"}
# Un umbral con que se compara la existencia (`stock < minimum_quantity`) nace por encima
# de lo repuesto: la operacion que exige la existencia baja (un aviso de reposicion)
# tambien se ejerce, y las que consumen siguen teniendo existencia.
_CANTIDAD_UMBRAL = {"int": 1000, "Decimal": "1000.00"}


@dataclass(frozen=True)
class EfectosDeExistencia:
    """Que entradas restan o suman a un atributo acumulado, segun las postcondiciones (M5): `x = x@pre - e` consume y `x = x@pre + e` repone."""

    consumen: dict[str, frozenset[str]]
    reponen: dict[str, frozenset[str]]
    acumulados: frozenset[str]
    umbrales: frozenset[str] = frozenset()

    def cantidad(self, operacion: str, campo: str, anotacion: str, es_alta: bool) -> Any | None:
        """La cantidad de la sonda para ese campo, o None si no mueve una existencia."""
        if anotacion not in _CANTIDAD_CONSUMO:
            return None
        if campo in self.consumen.get(operacion, ()):
            return _CANTIDAD_CONSUMO[anotacion]
        if campo in self.reponen.get(operacion, ()) or (es_alta and campo in self.acumulados):
            return _CANTIDAD_REPOSICION[anotacion]
        if es_alta and campo in self.umbrales:
            return _CANTIDAD_UMBRAL[anotacion]
        return None


def _hijos(nodo: Any) -> list[Any]:
    return [
        getattr(nodo, campo) for campo in ("origen", "izquierda", "derecha", "operando", "argumento")
        if getattr(nodo, campo, None) is not None
    ]


def efectos_de_existencia(pim: dict[str, Any]) -> EfectosDeExistencia:
    """Lee en las postcondiciones OCL que operaciones consumen y cuales reponen (M5)."""
    from services.ocl.sintaxis import Binaria, ErrorOCL, Navegacion, Variable, analizar

    consumen: dict[str, set[str]] = {}
    reponen: dict[str, set[str]] = {}
    acumulados: set[str] = set()

    def nombres(nodo: Any) -> set[str]:
        propios = {nodo.nombre} if isinstance(nodo, (Variable, Navegacion)) else set()
        return propios.union(*(nombres(h) for h in _hijos(nodo)))

    def previo(nodo: Any) -> bool:
        return isinstance(nodo, Navegacion) and nodo.pre

    def recorrer(nodo: Any, operacion: str) -> None:
        if isinstance(nodo, Binaria) and nodo.operador == "-" and previo(nodo.izquierda):
            consumen.setdefault(operacion, set()).update(nombres(nodo.derecha))
            acumulados.add(nodo.izquierda.nombre)
        elif isinstance(nodo, Binaria) and nodo.operador == "+" and (previo(nodo.izquierda) or previo(nodo.derecha)):
            otro = nodo.derecha if previo(nodo.izquierda) else nodo.izquierda
            reponen.setdefault(operacion, set()).update(nombres(otro))
        for hijo in _hijos(nodo):
            recorrer(hijo, operacion)

    def arboles(seccion: str) -> list[tuple[str, Any]]:
        resultado = []
        for operacion in pim.get("operaciones", []):
            for condicion in operacion.get(seccion, []):
                ocl = condicion.get("ocl") if isinstance(condicion, dict) else None
                if not ocl:
                    continue
                try:
                    resultado.append((operacion["identificador"], analizar(ocl)))
                except ErrorOCL:
                    continue
        return resultado

    for identificador, arbol in arboles("postcondiciones"):
        recorrer(arbol, identificador)

    umbrales: set[str] = set()
    menor = {"<": True, "<=": True, ">": False, ">=": False}

    def comparaciones(nodo: Any) -> None:
        if isinstance(nodo, Binaria) and nodo.operador in menor:
            izquierda, derecha = nodo.izquierda, nodo.derecha
            if not menor[nodo.operador]:
                izquierda, derecha = derecha, izquierda
            # `acumulado < umbral`: la existencia por debajo de otro atributo.
            if isinstance(izquierda, Navegacion) and isinstance(derecha, Navegacion) and izquierda.nombre in acumulados:
                umbrales.add(derecha.nombre)
        for hijo in _hijos(nodo):
            comparaciones(hijo)

    for _, arbol in arboles("precondiciones"):
        comparaciones(arbol)
    return EfectosDeExistencia(
        consumen={o: frozenset(n) for o, n in consumen.items()},
        reponen={o: frozenset(n) for o, n in reponen.items()},
        acumulados=frozenset(acumulados),
        umbrales=frozenset(umbrales - acumulados),
    )


def _fase(ruta: dict[str, Any]) -> int:
    metodo = ruta["metodo"]
    if metodo == "DELETE":
        return _FASE_BORRADO
    if metodo == "GET":
        return _FASE_LECTURA
    if metodo in ("PUT", "PATCH"):
        return _FASE_ACTUALIZACION
    segmentos = [s for s in ruta["ruta"].strip("/").split("/") if s]
    if metodo == "POST" and len(segmentos) == 1 and not _PARAMETRO_RUTA.search(ruta["ruta"]):
        return _FASE_ALTA
    return _FASE_ACCION


def planificar_sondas(psm: dict[str, Any], pim: dict[str, Any]) -> list[Sonda]:
    """Una sonda por ruta del PSM, ordenadas y con datos coherentes (R2-F1)."""
    indices = indexar(psm, pim)
    efectos = efectos_de_existencia(pim)
    futuras = fechas_futuras(pim)
    # Una entrada acotada por la fila que referencia (lo devuelto frente a lo vendido) se
    # sondea con lo minimo: la cantidad de reposicion excedia la linea y la devolucion se
    # rechazaba con razon (corrida 2 del OE4).
    from services.sondas_negativas import _acotadas

    acotadas = set(_acotadas(pim))

    sondas: list[Sonda] = []
    # El indice es la posicion de la ruta en el PSM: hace unicos los textos sinteticos.
    for indice, ruta in enumerate(psm.get("rutas", []), start=1):
        operacion = indices["operaciones"].get(ruta["origen_pim"], {})
        entidad = operacion.get("entidad_propietaria", "")
        fase = _fase(ruta)
        es_alta = fase == _FASE_ALTA
        # Las mismas columnas que uso el generador de esquemas: si la entidad tiene
        # varias tablas, el campo puede venir de cualquiera de ellas.
        tabla = columnas_para_tipos(indices, entidad)
        longitudes = {
            c["nombre"]: c.get("longitud")
            for c in tabla["columnas"]
            if c.get("longitud")
        }
        minimas = {
            a["nombre"]: a["longitud_minima"]
            for e in pim.get("entidades", []) if e.get("identificador") == entidad
            for a in e.get("atributos", []) if a.get("longitud_minima")
        }
        entradas = {e["nombre"]: e for e in operacion.get("entradas", [])}
        parametros = _PARAMETRO_RUTA.findall(ruta["ruta"])

        def anotacion_de(campo: str) -> str:
            try:
                return resolver_tipo_campo(campo, operacion, tabla, ruta)
            except ErrorDePlantillas:
                # Un parametro de ruta que no es entrada ni columna viaja como texto.
                return "str"

        def valor(campo: str, anotacion: str) -> Any:
            if anotacion.startswith("list["):
                return valor_de_lista(anotacion, entradas[campo], pim, indice, psm, operacion, efectos)
            cantidad = efectos.cantidad(ruta["origen_pim"], campo, anotacion, es_alta)
            if cantidad is not None and ruta["origen_pim"] in acotadas:
                return _CANTIDAD_CONSUMO.get(anotacion, cantidad)
            if cantidad is not None:
                return cantidad
            return valor_sintetico(
                anotacion,
                indice,
                _valores_admitidos(pim, entidad, campo),
                longitudes.get(campo),
                minimas.get(campo),
                futura=campo in futuras,
            )

        anotaciones = {c: anotacion_de(c) for c in ruta.get("esquema_entrada", [])}
        valores = {c: valor(c, a) for c, a in anotaciones.items()}
        # Solo se ajustan los escalares: las listas ajustan sus elementos al crearse.
        escalares = {c: v for c, v in valores.items() if not isinstance(v, list)}
        ajuste = satisfacer(escalares, _invariantes(pim, entidad), anotaciones)
        valores.update(ajuste.valores)

        def campo_sonda(nombre: str, valor_: Any) -> CampoSonda:
            entrada = entradas.get(nombre, {})
            return CampoSonda(
                nombre=nombre,
                valor=valor_,
                referencia=referencia_de(
                    nombre, entidad, pim, psm,
                    es_parametro=nombre in parametros,
                    obligatorio=bool(entrada.get("obligatorio", False)),
                    es_alta=es_alta,
                ),
            )

        campos = tuple(campo_sonda(c, valores[c]) for c in ruta.get("esquema_entrada", []))
        en_cuerpo = {c.nombre for c in campos}
        parametros_ruta = tuple(
            campo_sonda(p, valor_sintetico(anotacion_de(p), indice))
            for p in parametros
            if p not in en_cuerpo
        )
        sondas.append(
            Sonda(
                metodo=ruta["metodo"],
                ruta=ruta["ruta"],
                origen_pim=ruta["origen_pim"],
                codigo_esperado=ruta["codigo_exito"],
                campos=campos,
                parametros_ruta=parametros_ruta,
                por_query=envia_por_query(ruta, operacion),
                entidad=entidad,
                fase=fase,
                ajustados=tuple(ajuste.ajustados),
                invariantes_cumplidas=ajuste.cumplidas,
            )
        )

    # Lo que cada alta necesita, incluidas las referencias dentro de sus listas.
    dependencias: dict[str, dict[str, bool]] = {}
    for sonda in sondas:
        if sonda.fase != _FASE_ALTA:
            continue
        for campo in sonda.campos:
            for referencia in ([campo.referencia] if campo.referencia else []) + _anidadas(campo.valor):
                destinos = dependencias.setdefault(sonda.entidad, {})
                destinos[referencia.entidad] = destinos.get(referencia.entidad, False) or referencia.obligatoria
    # Una linea la crea el alta de su cabecera (F10): quien usa una linea (la devolucion)
    # depende de la cabecera (la venta), y va despues aunque la venta consuma existencia.
    cabecera_de = {
        d["entidad"]: indices["operaciones"].get(r["origen_pim"], {}).get("entidad_propietaria")
        for r in psm.get("rutas", []) for d in r.get("detalles", [])
    }
    for destinos in dependencias.values():
        for destino in list(destinos):
            cabecera = cabecera_de.get(destino)
            if cabecera:
                destinos[cabecera] = destinos.get(cabecera, False) or destinos[destino]
    posicion = {e: i for i, e in enumerate(_orden_topologico(psm, pim, dependencias))}

    # M5: dentro de cada fase, lo que consume una existencia va despues de lo que la
    # repone, y con ello las altas de entidades que dependen de un consumo.
    diferidas = {s.entidad for s in sondas if s.fase == _FASE_ALTA and s.origen_pim in efectos.consumen}
    cambio = True
    while cambio:
        cambio = False
        for entidad, destinos in dependencias.items():
            if entidad not in diferidas and diferidas & set(destinos):
                diferidas.add(entidad)
                cambio = True

    def clave(par: tuple[int, Sonda]) -> tuple[int, int, int, int]:
        orden, sonda = par
        lugar = posicion.get(sonda.entidad, len(posicion))
        consume = sonda.origen_pim in efectos.consumen or (sonda.fase == _FASE_ALTA and sonda.entidad in diferidas)
        return sonda.fase, int(consume), (-lugar if sonda.fase == _FASE_BORRADO else lugar), orden

    # Solo las bajas de catalogo (los mismos que completa crud.py): la anulacion de un
    # documento sigue sobre el documento que crearon las sondas.
    catalogos = set(maestras(pim))
    altas_por_entidad: dict[str, Sonda] = {}
    for sonda in sondas:
        if sonda.fase == _FASE_ALTA and sonda.entidad in catalogos:
            altas_por_entidad.setdefault(sonda.entidad, sonda)

    def variante(alta: Sonda) -> Sonda:
        """La misma alta con otros textos sinteticos y, en cada enumeracion, otro valor admitido."""

        def otro(campo: CampoSonda) -> CampoSonda:
            # Una enumeracion puede ser unica (un rol 'dueno'): la variante usa otro valor.
            admitidos = _valores_admitidos(pim, alta.entidad, campo.nombre)
            if campo.valor in admitidos and len(admitidos) > 1:
                return replace(campo, valor=next(v for v in admitidos if v != campo.valor))
            return replace(campo, valor=_desechable(campo.valor))

        return replace(alta, campos=tuple(otro(c) for c in alta.campos))

    def con_preparacion(sonda: Sonda) -> Sonda:
        if sonda.fase == _FASE_ALTA and any(
            len(_valores_admitidos(pim, sonda.entidad, c.nombre)) > 1 for c in sonda.campos
        ):
            return replace(sonda, alternativa=variante(sonda))
        alta = altas_por_entidad.get(sonda.entidad) if sonda.fase == _FASE_BORRADO else None
        if alta is None:
            return sonda
        return replace(sonda, preparacion=variante(alta))

    return [con_preparacion(sonda) for _, sonda in sorted(enumerate(sondas), key=clave)]


def entidades_sin_alta(psm: dict[str, Any], pim: dict[str, Any], sondas: list[Sonda]) -> list[str]:
    """Entidades con tabla a las que ninguna ruta del PSM puede dar de alta."""
    con_alta = {s.entidad for s in sondas if s.fase == _FASE_ALTA}
    # Solo el detalle de la cabecera (relacion uno_a_muchos desde ella): una lista de
    # productos existentes que la operacion referencia no los crea.
    detalles = {
        (r.get("origen"), r.get("destino"))
        for r in pim.get("relaciones", [])
        if str(r.get("cardinalidad")) == "uno_a_muchos"
    }
    con_alta |= {
        str(entrada.get("tipo_elemento"))
        for operacion in pim.get("operaciones", [])
        if operacion.get("entidad_propietaria") in con_alta
        for entrada in operacion.get("entradas", [])
        if str(entrada.get("tipo_logico")) == "lista"
        and (operacion.get("entidad_propietaria"), entrada.get("tipo_elemento")) in detalles
    }
    return [
        e for e in _orden_topologico(psm, pim)
        if e not in con_alta and any(t["origen_pim"] == e for t in psm.get("tablas", []))
    ]


def entidades_sembradas(psm: dict[str, Any], pim: dict[str, Any], siembra: tuple[str, dict[str, str]]) -> list[str]:
    """Las entidades con una fila sembrada: las que no tienen alta y las que sus tablas referencian."""
    sembradas = set(siembra[1].values())
    return [e for e in _orden_topologico(psm, pim) if e in sembradas]


def catalogos_requeridos(psm: dict[str, Any], sin_alta: list[str]) -> set[str]:
    """Entidades sin alta a las que un alta apunta con una clave foranea obligatoria; se siembran."""
    entidad_de = {t["nombre"]: t["origen_pim"] for t in psm.get("tablas", [])}
    requeridos: set[str] = set()
    for tabla in psm.get("tablas", []):
        if tabla["origen_pim"] in sin_alta:
            continue
        nulables = {c["nombre"] for c in tabla.get("columnas", []) if c.get("nulable")}
        for clave in tabla.get("claves_foraneas", []):
            destino = entidad_de.get(clave["tabla_referenciada"])
            if destino in sin_alta and clave["columna"] not in nulables:
                requeridos.add(destino)
    return requeridos


def entidades_del_escenario(escenario: Any, sin_alta: list[str], requeridos: set[str]) -> list[str]:
    """Lo que se siembra para un escenario: los catalogos requeridos y lo que usa con `$existente`."""
    from schemas.layers.aceptacion import REFERENCIA_EXISTENTE, _referencias

    usadas = {
        coincidencia.group(1)
        for paso in getattr(escenario, "pasos", [])
        for referencia in _referencias([paso.entradas, paso.campos_esperados])
        if (coincidencia := REFERENCIA_EXISTENTE.match(referencia))
    }
    return [e for e in sin_alta if e in requeridos or e in usadas]


def sql_de_siembra(
    psm: dict[str, Any], entidades: list[str], pim: dict[str, Any] | None = None
) -> tuple[str, dict[str, str]]:
    """INSERT de una fila para las tablas de esas entidades y la consulta que las lee."""
    from services.despliegue import sql_de_ejemplo

    por_nombre = {t["nombre"]: t for t in psm.get("tablas", [])}
    pendientes = [t["nombre"] for t in psm.get("tablas", []) if t["origen_pim"] in entidades]
    elegidas: list[str] = []
    while pendientes:
        nombre = pendientes.pop()
        if nombre in elegidas or nombre not in por_nombre:
            continue
        elegidas.append(nombre)
        pendientes.extend(fk["tabla_referenciada"] for fk in por_nombre[nombre].get("claves_foraneas", []))
    if not elegidas:
        return "", {}
    tablas = [t for t in psm.get("tablas", []) if t["nombre"] in elegidas]
    # Con el PIM, cada fila cumple las invariantes simples de su entidad (M5b5).
    invariantes = {e["identificador"]: _invariantes(pim, e["identificador"]) for e in (pim or {}).get("entidades", [])}
    insercion = sql_de_ejemplo({**psm, "tablas": tablas}, filas=1, invariantes=invariantes)
    lectura = "".join(
        f"SELECT '{t['nombre']}' || chr(9) || row_to_json(f)::text FROM (SELECT * FROM {t['nombre']} ORDER BY 1 LIMIT 1) f;\n"
        for t in tablas
    )
    return insercion + lectura, {t["nombre"]: t["origen_pim"] for t in tablas}


def leer_siembra(salida: str, tablas: dict[str, str]) -> Capturados:
    """Filas sembradas, por entidad, a partir de la salida de `psql -tA`."""
    capturados: Capturados = {}
    for linea in salida.splitlines():
        tabla, _, fila = linea.partition("\t")
        if tabla not in tablas or not fila:
            continue
        try:
            datos = json.loads(fila)
        except ValueError:
            continue
        if isinstance(datos, dict):
            capturar(datos, capturados, tablas[tabla], es_alta=tablas[tabla] not in capturados)
    return capturados


def evaluar_frontend(
    entorno: EntornoCompose,
    tiempo_maximo: float,
    transporte: httpx.BaseTransport | None = None,
) -> Etapa:
    """Comprueba que el frontend arranca, sirve la app y su modelo, y alcanza la API."""
    inicio = time.perf_counter()
    arranque = entorno.levantar_web()
    if not arranque.exito:
        return arranque.model_copy(
            update={"segundos": round(time.perf_counter() - inicio, 3)}
        )
    url = entorno.url_de("web", PUERTO_WEB)
    if url is None:
        return Etapa(
            nombre=NombreEtapa.FRONTEND,
            exito=False,
            segundos=round(time.perf_counter() - inicio, 3),
            detalle="No se pudo resolver el puerto publicado del frontend.",
        )

    problemas: list[str] = []
    with httpx.Client(base_url=url, timeout=tiempo_maximo, transport=transporte) as cliente:
        comprobaciones = (
            ("/", lambda r: 'id="raiz"' in r.text, "la pagina no contiene la app"),
            ("/modelo.json", lambda r: "entidades" in r.json(), "el modelo no es valido"),
            ("/api/health", lambda r: r.json().get("status") == "ok", "el proxy no alcanza al servicio"),
        )
        for ruta, valida, error in comprobaciones:
            try:
                respuesta = cliente.get(ruta)
                if respuesta.status_code != 200 or not valida(respuesta):
                    problemas.append(f"{ruta}: {error} (HTTP {respuesta.status_code})")
            except (httpx.HTTPError, ValueError) as exc:
                problemas.append(f"{ruta}: {type(exc).__name__}: {exc}")

    return Etapa(
        nombre=NombreEtapa.FRONTEND,
        exito=not problemas,
        segundos=round(time.perf_counter() - inicio, 3),
        detalle=(
            "; ".join(problemas)
            if problemas
            else f"App, modelo y proxy de la API responden en {url}"
        ),
    )


def _como_query(cuerpo: dict[str, Any] | None) -> dict[str, str]:
    """Valores de la sonda como parametros de URL: los booleanos, en minusculas."""
    return {
        clave: ("true" if valor else "false") if isinstance(valor, bool) else str(valor)
        for clave, valor in (cuerpo or {}).items()
        if valor is not None
    }


def capturar(
    respuesta: Any,
    capturados: Capturados,
    entidad: str,
    es_alta: bool = False,
    anidadas: dict[str, str] | None = None,
) -> None:
    """Guarda los valores escalares de una respuesta para las sondas siguientes, bajo la entidad propietaria de la operacion.

    Las lineas que la respuesta trae dentro (`sale_lines`, F10) se guardan bajo su entidad: asi
    la devolucion encuentra la linea que creo la venta.
    """
    if isinstance(respuesta, list):
        respuesta = respuesta[0] if respuesta else None
    if not isinstance(respuesta, dict):
        return
    fila = capturados.setdefault(entidad, {})
    for clave, valor in respuesta.items():
        if isinstance(valor, (str, int, float, bool)) and (es_alta or clave not in fila):
            fila[clave] = valor
    for clave, entidad_linea in (anidadas or {}).items():
        lineas = respuesta.get(clave)
        if isinstance(lineas, list) and lineas and isinstance(lineas[0], dict):
            capturar(lineas[0], capturados, entidad_linea, es_alta)


def lineas_anidadas(psm: dict[str, Any] | None) -> dict[str, str]:
    """Campo de la respuesta -> entidad de sus lineas (F10)."""
    return {d["campo"]: d["entidad"] for r in (psm or {}).get("rutas", []) for d in r.get("detalles", [])}


# --------------------------------------------------------------------------
# Atribucion de fallos de ejecucion
# --------------------------------------------------------------------------

_MARCO = re.compile(r'File "(?P<ruta>[^"]+)", line \d+')
_INICIO_TRAZA = "Traceback (most recent call last)"
_LINEA_DE_LOG = re.compile(r"^(INFO|WARNING|ERROR|DEBUG|CRITICAL)\b:?")


def atribuir_fallo(
    log: str, origenes: dict[str, str]
) -> tuple[Atribucion, str | None, str | None]:
    """Atribuye una excepcion al modelo o a la plantilla segun donde ocurrio: toma el marco mas profundo del proyecto generado en la ultima traza."""
    if _INICIO_TRAZA not in log:
        return Atribucion.INDETERMINADA, None, None
    traza = log[log.rindex(_INICIO_TRAZA) :]

    excepcion = None
    for linea in traza.splitlines()[1:]:
        # La linea de la excepcion es la primera no indentada tras los marcos. Las
        # lineas del log de acceso de uvicorn se intercalan con la traza y no lo son
        # (C1: el diagnostico guardo «INFO: ... 500» como excepcion).
        if _LINEA_DE_LOG.match(linea):
            continue
        if linea and not linea.startswith((" ", "\t")) and not linea.startswith(_INICIO_TRAZA):
            excepcion = linea.strip()[:500]
            break

    for coincidencia in reversed(list(_MARCO.finditer(traza))):
        ruta = coincidencia.group("ruta").replace("\\", "/")
        if ruta.startswith(_RAIZ_EN_CONTENEDOR):
            relativa = ruta[len(_RAIZ_EN_CONTENEDOR) :]
            origen = origenes.get(relativa)
            if origen == "mixto":
                return Atribucion.MODELO, relativa, excepcion
            if origen == "plantilla":
                return Atribucion.PLANTILLA, relativa, excepcion
    return Atribucion.INDETERMINADA, None, excepcion


def archivos_de_la_traza(log: str) -> list[str]:
    """Los archivos del proyecto generado en la ultima traza, del marco mas profundo al primero."""
    if _INICIO_TRAZA not in log:
        return []
    traza = log[log.rindex(_INICIO_TRAZA) :]
    archivos: list[str] = []
    for coincidencia in reversed(list(_MARCO.finditer(traza))):
        ruta = coincidencia.group("ruta").replace("\\", "/")
        if ruta.startswith(_RAIZ_EN_CONTENEDOR):
            archivos.append(ruta[len(_RAIZ_EN_CONTENEDOR) :])
    return archivos


def extracto_de_traza(log: str, limite: int = 1800) -> str | None:
    """La ultima traza del log reducida a los marcos del proyecto generado y la excepcion (M4)."""
    if _INICIO_TRAZA not in log:
        return None
    lineas = log[log.rindex(_INICIO_TRAZA) :].splitlines()
    conservadas: list[str] = []
    for indice, linea in enumerate(lineas[1:], start=1):
        if _LINEA_DE_LOG.match(linea):
            continue
        marco = _MARCO.search(linea)
        if marco is not None:
            if marco.group("ruta").replace("\\", "/").startswith(_RAIZ_EN_CONTENEDOR):
                conservadas.append(linea.strip())
                siguiente = lineas[indice + 1].strip() if indice + 1 < len(lineas) else ""
                if siguiente and not _MARCO.search(siguiente):
                    conservadas.append("    " + siguiente)
            continue
        if linea and not linea[:1].isspace():
            conservadas.append(linea.strip())
            # El detalle de la excepcion sigue en las lineas siguientes: en un
            # ValidationError de Pydantic, que campo fallo y por que. Sin el, el agente
            # reparo a ciegas dos rondas un diccionario al que le faltaba un campo (M4).
            for detalle in lineas[indice + 1 : indice + 13]:
                if not detalle.strip() or _LINEA_DE_LOG.match(detalle) or detalle.startswith(_INICIO_TRAZA):
                    break
                if "For further information visit" not in detalle:
                    conservadas.append("  " + detalle.strip())
            break
    texto = "\n".join(conservadas)
    return texto[-limite:] or None


Cuerpos = dict[str, tuple[str, str]]
"""Por operacion del PIM: (nombre, origen del cuerpo: 'plantilla', 'ocl' o 'llm')."""

# Un `response_model` que rechaza lo que devolvio el cuerpo.
_SALIDA_FUERA_DE_CONTRATO = re.compile(r"\b(Response)?ValidationError\b")
# La base rechazo la fila: los datos los armo el cuerpo que llamo a la persistencia.
_FILA_RECHAZADA = re.compile(
    r"\b(IntegrityError|DataError|NotNullViolation|ForeignKeyViolation|UniqueViolation|CheckViolation)\b"
)


def cuerpos_de(code: dict[str, Any] | None) -> Cuerpos:
    """El origen de cada cuerpo, segun `CodeArtifact.cuerpos` (R2-F3)."""
    return {
        c["operacion"]: (c["nombre"], c["origen"])
        for c in (code or {}).get("cuerpos", []) or []
        if c.get("operacion") and c.get("nombre") and c.get("origen")
    }


def _por_origen(origen: str) -> Atribucion:
    return Atribucion.MODELO if origen == "llm" else Atribucion.DERIVADO


def atribuir_por_cuerpo(
    atribucion: Atribucion,
    archivo: str | None,
    excepcion: str | None,
    operacion: str,
    cuerpos: Cuerpos,
    marcos: list[str] | None = None,
) -> Atribucion:
    """Refina la atribucion por ubicacion con el origen de los cuerpos (C1): si el fallo esta en el cuerpo de una operacion, es de quien lo escribio."""
    if not cuerpos:
        return atribucion
    if archivo:
        stem = Path(archivo).stem
        dueno = next((origen for nombre, origen in cuerpos.values() if nombre == stem), None)
        if dueno is not None:
            return _por_origen(dueno)
    if (
        atribucion in (Atribucion.PLANTILLA, Atribucion.INDETERMINADA)
        and excepcion
        and _SALIDA_FUERA_DE_CONTRATO.search(excepcion)
        and operacion in cuerpos
    ):
        return _por_origen(cuerpos[operacion][1])
    if atribucion is Atribucion.PLANTILLA and excepcion and _FILA_RECHAZADA.search(excepcion):
        origen_por_nombre = {nombre: origen for nombre, origen in cuerpos.values()}
        for marco in marcos or []:
            if (dueno := origen_por_nombre.get(Path(marco).stem)) is not None:
                return _por_origen(dueno)
    return atribucion


# --------------------------------------------------------------------------
# Orquestacion
# --------------------------------------------------------------------------

Notificador = Callable[[Etapa], None]


@dataclass
class _Acumulador:
    """Etapas registradas durante la ejecucion, notificadas en cuanto ocurren."""

    notificar: Notificador | None = None
    etapas: list[Etapa] = field(default_factory=list)

    def registrar(self, etapa: Etapa) -> Etapa:
        self.etapas.append(etapa)
        if self.notificar is not None:
            try:
                self.notificar(etapa)
            except Exception as exc:  # noqa: BLE001
                # Una bitacora caida no debe interrumpir la Macro-QA.
                logger.warning("No se pudo notificar la etapa %s: %s", etapa.nombre.value, exc)
        return etapa


def _informe(
    veredicto: Veredicto,
    nivel: int,
    motivo: str,
    acumulador: _Acumulador,
    inicio: float,
    **extra: Any,
) -> dict[str, Any]:
    sondas: list[ResultadoSonda] = extra.pop("sondas", [])
    informe = DockerReport(
        veredicto=veredicto,
        nivel_alcanzado=nivel,
        motivo=motivo,
        etapas=acumulador.etapas,
        sondas=sondas,
        metricas=metricas_de(sondas),
        segundos_totales=round(time.perf_counter() - inicio, 3),
        **extra,
    )
    return informe.model_dump(mode="json")


def informe_omitido(motivo: str) -> dict[str, Any]:
    """Informe de una Macro-QA que no se ejecuto."""
    return _informe(Veredicto.OMITIDO, 0, motivo, _Acumulador(), time.perf_counter())


# Una referencia que no es la del dueno: si la app la usara, la precondicion o la clave
# foranea la rechazarian; si manda la sesion, la operacion queda sobre su registro (M6g).
REFERENCIA_AJENA = 999_999


def preparar_duenos(entorno: Any, psm: dict[str, Any], pim: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """El registro propio de cada rol dueno de su instancia (M6g)."""
    propios: dict[str, dict[str, Any]] = {}
    for rol, dueno in ((psm.get("seguridad") or {}).get("duenos") or {}).items():
        if not dueno.get("entradas"):
            continue
        sql, _ = sql_de_siembra(psm, [dueno["entidad"]], pim)
        lectura = (
            f"SELECT 'dueno' || chr(9) || id || chr(9) || {dueno['columna']} "
            f"FROM {dueno['tabla']} ORDER BY id LIMIT 1;"
        )
        salida = entorno.ejecutar_sql(sql + lectura)
        if salida is None or not salida.exito:
            continue
        for linea in (salida.salida or "").splitlines():
            partes = linea.split("\t")
            if len(partes) == 3 and partes[0] == "dueno":
                propios[rol] = {
                    "usuario": partes[2], "id": int(partes[1]),
                    "entidad": dueno["entidad"], "entradas": dueno["entradas"],
                }
    return propios


def iniciar_sesiones(
    url_base: str,
    permisos: Any,
    tiempo_maximo: float,
    transporte: httpx.BaseTransport | None = None,
    duenos: dict[str, str] | None = None,
) -> dict[str, str]:
    """Un token por rol, con los usuarios de prueba de la plantilla (C5)."""
    tokens: dict[str, str] = {}
    if permisos is None:
        return tokens
    duenos = duenos or {}
    with httpx.Client(base_url=url_base, timeout=tiempo_maximo, transport=transporte) as cliente:
        for rol in permisos.identificadores:
            usuario = duenos.get(rol, rol)
            # Los usuarios de prueba se llaman como su rol, con la misma clave; la cuenta
            # propia que activa la sonda lleva una que cumple el minimo de 6 caracteres.
            clave = f"qa-{rol}" if rol in duenos else rol
            try:
                if rol in duenos:
                    # 201 la primera vez; 409 si ya estaba activada (otra etapa la activo).
                    cliente.post("/auth/activar", json={"rol": rol, "usuario": usuario, "clave": clave})
                respuesta = cliente.post("/auth/login", json={"usuario": usuario, "clave": clave})
                if respuesta.status_code == 200:
                    tokens[rol] = respuesta.json()["token"]
            except (httpx.HTTPError, ValueError, KeyError):
                continue
    return tokens


def cabeceras_de_acceso(permisos: Any, tokens: dict[str, str]) -> tuple[
    Callable[[str], dict[str, str]] | None, Callable[[str], tuple[str, dict[str, str]] | None] | None
]:
    """(cabeceras de un rol permitido, rol y cabeceras de uno NO permitido) por operacion."""
    if permisos is None:
        return None, None

    def permitido(operacion: str) -> dict[str, str]:
        rol = next((r for r in permisos.de(operacion) if r in tokens), None)
        return {"Authorization": f"Bearer {tokens[rol]}"} if rol else {}

    def negado(operacion: str) -> tuple[str, dict[str, str]] | None:
        rol = next((r for r in permisos.identificadores if r not in permisos.de(operacion) and r in tokens), None)
        return (rol, {"Authorization": f"Bearer {tokens[rol]}"}) if rol else None

    return permitido, negado


def sondear(
    url_base: str,
    sondas: list[Sonda],
    tiempo_maximo: float,
    transporte: httpx.BaseTransport | None = None,
    logs: Callable[[], str] | None = None,
    origenes: dict[str, str] | None = None,
    capturados_iniciales: Capturados | None = None,
    oraculo: Oraculo | None = None,
    contratos_por_op: dict[str, Contrato] | None = None,
    pim: dict[str, Any] | None = None,
    psm: dict[str, Any] | None = None,
    cuerpos: Cuerpos | None = None,
    encabezados: Callable[[str], dict[str, str]] | None = None,
    negado: Callable[[str], tuple[str, dict[str, str]] | None] | None = None,
    permisos_probados: list[ResultadoPermiso] | None = None,
    propios: dict[str, tuple[str, dict[str, str], list[str], int]] | None = None,
    duenos_probados: list[ResultadoDueno] | None = None,
    negativas: list[dict[str, Any]] | None = None,
) -> list[ResultadoSonda]:
    """Invoca cada sonda en orden y clasifica su respuesta."""
    from services import sondas_negativas

    capturados: Capturados = {e: dict(f) for e, f in (capturados_iniciales or {}).items()}
    resultados: list[ResultadoSonda] = []
    # Para las sondas negativas (OE4): las altas aceptadas y la fila que cada baja dejo.
    aceptadas: list[sondas_negativas.Aceptada] = []
    bajas: dict[str, Any] = {}
    # Por entidad, si cada una de sus altas fue conforme (C1, F15).
    altas: dict[str, list[bool]] = {}

    with httpx.Client(base_url=url_base, timeout=tiempo_maximo, transport=transporte) as cliente:
        for sonda in sondas:
            ruta = sonda.ruta_invocada(capturados)
            fallidas = {e for e, conformes in altas.items() if conformes and not any(conformes)}
            faltante = sonda.dependencia_faltante(capturados, fallidas)
            if faltante is not None:
                if sonda.fase == _FASE_ALTA:
                    altas.setdefault(sonda.entidad, []).append(False)
                # Enviarla con un identificador inventado mediria a la sonda: se
                # registra sin enviar, y no cuenta como fallo del servicio.
                resultados.append(
                    ResultadoSonda(
                        metodo=sonda.metodo,
                        ruta=sonda.ruta,
                        ruta_invocada=sonda.ruta,
                        origen_pim=sonda.origen_pim,
                        codigo_esperado=sonda.codigo_esperado,
                        clasificacion=ClasificacionSonda.SIN_DEPENDENCIA,
                        segundos=0.0,
                        extracto=f"No se envio: ninguna sonda anterior creo {faltante}.",
                        dependencia_faltante=faltante,
                    )
                )
                continue
            if sonda.preparacion is not None:
                _preparar_borrado(cliente, sonda.preparacion, capturados, encabezados)
                ruta = sonda.ruta_invocada(capturados)
            cuerpo = sonda.cuerpo(capturados)
            entradas = {
                **{c.nombre: _resolver(c, capturados) for c in sonda.parametros_ruta},
                **(cuerpo or {}),
            }
            propio = (propios or {}).get(sonda.origen_pim)
            # R3-F3: en un borrado, la prueba del dueno borraba la fila de la sonda principal.
            if propio is not None and duenos_probados is not None and sonda.fase != _FASE_BORRADO:
                # M6g: antes del oraculo, para que su fila no cuente en la sonda principal.
                duenos_probados.extend(_sonda_del_dueno(cliente, sonda, ruta, cuerpo, propio))
            contrato = (contratos_por_op or {}).get(sonda.origen_pim)
            ficha = len(resultados)
            if oraculo is not None and contrato is not None:
                oraculo.previo(sonda.origen_pim, entradas, ficha)
            inicio = time.perf_counter()
            codigo: int | None = None
            extracto = ""
            contenido: Any = None
            prohibido = negado(sonda.origen_pim) if negado else None
            if prohibido is not None and permisos_probados is not None:
                rol, cabeceras = prohibido
                codigo_negado: int | None = None
                try:
                    if sonda.por_query:
                        negada = cliente.request(sonda.metodo, ruta, params=_como_query(cuerpo), headers=cabeceras)
                    else:
                        negada = cliente.request(sonda.metodo, ruta, json=cuerpo, headers=cabeceras)
                    codigo_negado = negada.status_code
                except httpx.HTTPError:
                    pass
                permisos_probados.append(ResultadoPermiso(
                    origen_pim=sonda.origen_pim, metodo=sonda.metodo, ruta=sonda.ruta, rol=rol,
                    codigo_obtenido=codigo_negado, conforme=codigo_negado == 403,
                ))
            cabeceras_sonda = encabezados(sonda.origen_pim) if encabezados else None
            try:
                if sonda.por_query:
                    respuesta = cliente.request(
                        sonda.metodo, ruta, params=_como_query(cuerpo), headers=cabeceras_sonda
                    )
                else:
                    respuesta = cliente.request(sonda.metodo, ruta, json=cuerpo, headers=cabeceras_sonda)
                codigo = respuesta.status_code
                extracto = respuesta.text
                try:
                    contenido = respuesta.json()
                except ValueError:
                    contenido = None
                if (
                    codigo != sonda.codigo_esperado
                    and sonda.alternativa is not None
                    and isinstance(contenido, dict)
                    and str(contenido.get("restriccion") or "").startswith("uq_")
                ):
                    cuerpo = sonda.alternativa.cuerpo(capturados)
                    # El oraculo compara el estado con lo que se envio de verdad: las entradas del
                    # reintento, no las del alta rechazada (antes daba falso negativo en un rol unico).
                    entradas = {
                        **{c.nombre: _resolver(c, capturados) for c in sonda.parametros_ruta},
                        **(cuerpo or {}),
                    }
                    if oraculo is not None and contrato is not None:
                        oraculo.previo(sonda.origen_pim, entradas, ficha)
                    respuesta = cliente.request(sonda.metodo, ruta, json=cuerpo, headers=cabeceras_sonda)
                    codigo = respuesta.status_code
                    extracto = respuesta.text
                    try:
                        contenido = respuesta.json()
                    except ValueError:
                        contenido = None
                if codigo == sonda.codigo_esperado:
                    capturar(contenido, capturados, sonda.entidad, sonda.fase == _FASE_ALTA, lineas_anidadas(psm))
            except httpx.HTTPError as exc:
                extracto = f"{type(exc).__name__}: {exc}"

            motivo = motivo_de_rechazo(codigo, contenido)
            regla = contenido.get("regla") if motivo and isinstance(contenido, dict) else None
            traza = (
                trazar_rechazo(contenido, sonda.origen_pim, pim or {}, psm)
                if motivo is MotivoRechazo.REGLA_NEGOCIO
                else None
            )
            clasificacion = clasificar_codigo(
                sonda.codigo_esperado, codigo, motivo, trazable=traza is not None
            )
            if sonda.fase == _FASE_ALTA:
                altas.setdefault(sonda.entidad, []).append(clasificacion is ClasificacionSonda.CONFORME)
            if clasificacion is ClasificacionSonda.CONFORME and isinstance(cuerpo, dict):
                if sonda.fase == _FASE_ALTA and sonda.metodo == "POST" and not sonda.por_query:
                    aceptadas.append(sondas_negativas.Aceptada(
                        sonda.origen_pim, sonda.entidad, sonda.metodo, ruta, dict(cuerpo), contenido
                    ))
            if clasificacion is ClasificacionSonda.CONFORME and sonda.fase == _FASE_BORRADO and sonda.parametros_ruta:
                bajas[sonda.entidad] = _resolver(sonda.parametros_ruta[0], capturados)
            postcondiciones: list[VerificacionPostcondicion] = []
            if oraculo is not None and contrato is not None and clasificacion is ClasificacionSonda.CONFORME:
                postcondiciones = verificar_postcondiciones(oraculo, contrato, entradas, contenido, ficha)
            atribucion = archivo = excepcion = traza_5xx = None
            if clasificacion is ClasificacionSonda.ERROR_5XX:
                log = logs() if logs else ""
                atribucion, archivo, excepcion = atribuir_fallo(log, origenes or {})
                traza_5xx = extracto_de_traza(log)
                atribucion = atribuir_por_cuerpo(
                    atribucion, archivo, excepcion, sonda.origen_pim, cuerpos or {}, archivos_de_la_traza(log)
                )

            resultados.append(
                ResultadoSonda(
                    metodo=sonda.metodo,
                    ruta=sonda.ruta,
                    ruta_invocada=ruta,
                    origen_pim=sonda.origen_pim,
                    codigo_esperado=sonda.codigo_esperado,
                    codigo_obtenido=codigo,
                    clasificacion=clasificacion,
                    segundos=round(time.perf_counter() - inicio, 3),
                    extracto=recortar(extracto, 1000),
                    atribucion=atribucion,
                    archivo_del_fallo=archivo,
                    excepcion=excepcion,
                    motivo_rechazo=motivo,
                    regla=regla if isinstance(regla, str) else None,
                    traza_regla=traza,
                    postcondiciones=postcondiciones,
                    peticion=_peticion_breve(cuerpo),
                    traza=traza_5xx,
                )
            )

        if negativas is not None and pim:
            def enviar(metodo: str, camino: str, cuerpo_: dict[str, Any] | None, origen: str) -> tuple[int | None, Any]:
                try:
                    respuesta_ = cliente.request(
                        metodo, camino, json=cuerpo_, headers=encabezados(origen) if encabezados else None
                    )
                except httpx.HTTPError as exc:
                    return None, f"{type(exc).__name__}: {exc}"
                try:
                    return respuesta_.status_code, respuesta_.json()
                except ValueError:
                    return respuesta_.status_code, respuesta_.text

            contexto = sondas_negativas.Contexto(pim, psm or {}, aceptadas, bajas, ahora_del_negocio())
            try:
                negativas.extend(r.como_dict() for r in sondas_negativas.ejecutar(contexto, enviar))
            except Exception as exc:  # noqa: BLE001 - un fallo del instrumento no tumba el informe
                negativas.append({
                    "familia": "instrumento", "origen_pim": "-", "metodo": "-", "ruta": "-",
                    "mutacion": "", "codigo_obtenido": None, "conforme": False,
                    "detalle": f"las sondas negativas no pudieron ejecutarse: {type(exc).__name__}: {exc}"[:500],
                })
    return resultados


def _preparar_borrado(
    cliente: httpx.Client,
    alta: Sonda,
    capturados: Capturados,
    encabezados: Callable[[str], dict[str, str]] | None,
) -> None:
    """Crea la fila desechable del borrado y la deja capturada; si el alta falla, el borrado usa la de antes."""
    cuerpo = alta.cuerpo(capturados)
    cabeceras = encabezados(alta.origen_pim) if encabezados else None
    try:
        if alta.por_query:
            respuesta = cliente.request(alta.metodo, alta.ruta_invocada(capturados),
                                        params=_como_query(cuerpo), headers=cabeceras)
        else:
            respuesta = cliente.request(alta.metodo, alta.ruta_invocada(capturados), json=cuerpo, headers=cabeceras)
    except httpx.HTTPError:
        return
    if respuesta.status_code != alta.codigo_esperado:
        return
    try:
        capturar(respuesta.json(), capturados, alta.entidad, es_alta=True)
    except ValueError:
        return


def _sonda_del_dueno(
    cliente: httpx.Client,
    sonda: Sonda,
    ruta: str,
    cuerpo: dict[str, Any] | None,
    propio: tuple[str, dict[str, str], list[str], int],
) -> list[ResultadoDueno]:
    """El dueno envia una referencia ajena: la operacion debe quedar sobre su registro (M6g)."""
    rol, cabeceras, entradas, propio_id = propio
    ajeno = {**(cuerpo or {}), **{e: REFERENCIA_AJENA for e in entradas}}
    codigo: int | None = None
    contenido: Any = None
    try:
        if sonda.por_query:
            respuesta = cliente.request(sonda.metodo, ruta, params=_como_query(ajeno), headers=cabeceras)
        else:
            respuesta = cliente.request(sonda.metodo, ruta, json=ajeno, headers=cabeceras)
        codigo = respuesta.status_code
        try:
            contenido = respuesta.json()
        except ValueError:
            contenido = None
    except httpx.HTTPError as exc:
        contenido = f"{type(exc).__name__}: {exc}"
    resultados: list[ResultadoDueno] = []
    for entrada in entradas:
        exito = codigo is not None and 200 <= codigo < 300
        devuelto = contenido.get(entrada) if isinstance(contenido, dict) else None
        conforme = exito and devuelto in (None, propio_id)
        if not exito:
            detalle = f"respondio {codigo}: la app uso la referencia enviada ({REFERENCIA_AJENA}) en vez de la de la sesion"
        elif devuelto not in (None, propio_id):
            detalle = f"la operacion quedo sobre {entrada}={devuelto}, no sobre el registro propio ({propio_id})"
        else:
            detalle = f"quedo sobre el registro propio ({entrada}={propio_id})" if devuelto is not None else "la sesion puso la referencia"
        resultados.append(ResultadoDueno(
            origen_pim=sonda.origen_pim, rol=rol, entrada=entrada, codigo_obtenido=codigo,
            conforme=conforme, detalle=detalle,
        ))
    return resultados


def _peticion_breve(cuerpo: Any) -> dict[str, Any] | None:
    """El cuerpo enviado, si es un objeto y cabe en el informe (M4)."""
    if not isinstance(cuerpo, dict) or not cuerpo:
        return None
    return cuerpo if len(json.dumps(cuerpo, ensure_ascii=False, default=str)) <= 1500 else None


def reclasificar_sondas(
    sondas: list[dict[str, Any]],
    psm: dict[str, Any],
    pim: dict[str, Any],
    cuerpos: Cuerpos,
) -> list[ResultadoSonda]:
    """Las sondas de un informe guardado, reclasificadas con las reglas actuales y sin volver a ejecutar."""
    planificadas = {(s.metodo, s.ruta, s.origen_pim): s for s in planificar_sondas(psm, pim)}
    altas: dict[str, list[bool]] = {}
    resultado: list[ResultadoSonda] = []
    for guardada in sondas:
        datos = dict(guardada)
        plan = planificadas.get((datos["metodo"], datos["ruta"], datos["origen_pim"]))
        fallidas = {e for e, conformes in altas.items() if conformes and not any(conformes)}
        dependencia = None
        if plan is not None and not datos.get("dependencia_faltante"):
            dependencia = next(
                (
                    f"{r.etiqueta()} (su alta fallo)"
                    for r in plan.referencias()
                    if r.obligatoria and r.entidad in fallidas
                ),
                None,
            )
        if dependencia is not None:
            obtenido = datos.get("codigo_obtenido")
            datos.update(
                codigo_obtenido=None,
                clasificacion=ClasificacionSonda.SIN_DEPENDENCIA,
                dependencia_faltante=dependencia,
                extracto=recortar(
                    f"Recalculado (C1): se envio y obtuvo {obtenido}, pero su alta fallo. "
                    + (datos.get("extracto") or ""),
                    1000,
                ),
                motivo_rechazo=None, regla=None, traza_regla=None,
                atribucion=None, archivo_del_fallo=None, excepcion=None, postcondiciones=[],
            )
        elif datos.get("dependencia_faltante"):
            datos["clasificacion"] = ClasificacionSonda.SIN_DEPENDENCIA
        else:
            try:
                contenido = json.loads(datos.get("extracto") or "null")
            except ValueError:
                contenido = None
            motivo = motivo_de_rechazo(datos.get("codigo_obtenido"), contenido)
            traza = (
                trazar_rechazo(contenido, datos["origen_pim"], pim, psm)
                if motivo is MotivoRechazo.REGLA_NEGOCIO
                else None
            )
            datos.update(
                motivo_rechazo=motivo,
                traza_regla=traza,
                clasificacion=clasificar_codigo(
                    datos["codigo_esperado"], datos.get("codigo_obtenido"), motivo,
                    trazable=traza is not None,
                ),
            )
            if datos["clasificacion"] is ClasificacionSonda.ERROR_5XX and datos.get("atribucion"):
                datos["atribucion"] = atribuir_por_cuerpo(
                    Atribucion(datos["atribucion"]), datos.get("archivo_del_fallo"),
                    datos.get("excepcion"), datos["origen_pim"], cuerpos,
                )
        sonda = ResultadoSonda.model_validate(datos)
        if plan is not None and plan.fase == _FASE_ALTA:
            altas.setdefault(plan.entidad, []).append(sonda.clasificacion is ClasificacionSonda.CONFORME)
        resultado.append(sonda)
    return resultado


def verificar_postcondiciones(
    oraculo: Oraculo, contrato: Contrato, entradas: dict[str, Any], contenido: Any, ficha: int
) -> list[VerificacionPostcondicion]:
    """Las postcondiciones de la operacion, evaluadas por el oraculo (R2-F3b)."""
    evaluadas = {fila[0]: fila for fila in (oraculo.verificar(contrato.identificador, entradas, contenido, ficha) or [])}
    falla = getattr(oraculo, "error", None)
    verificaciones = []
    for post in contrato.postcondiciones:
        if post.codigo is None:
            cumple, detalle = None, post.motivo
        elif post.indice in evaluadas:
            _, cumple, detalle = evaluadas[post.indice]
        else:
            cumple, detalle = None, f"el oraculo no respondio: {falla}" if falla else "sin respuesta del oraculo"
        verificaciones.append(
            VerificacionPostcondicion(
                indice=post.indice, texto=post.texto, ocl=post.ocl, cumple=cumple,
                detalle=recortar(detalle, 500) if detalle else None,
            )
        )
    return verificaciones


def ejecutar_macro_qa(
    state: dict[str, Any],
    ejecutor: Ejecutor | None = None,
    transporte: httpx.BaseTransport | None = None,
    directorio_base: str | Path | None = None,
    notificar: Notificador | None = None,
    notificar_log: Callable[[NombreEtapa, str], None] | None = None,
    paquete_aceptacion: Any = None,
    llm: Any = None,
    plan_previo: dict[str, Any] | None = None,
    al_planificar: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Ejecuta la Macro-QA completa y devuelve el informe como diccionario.

    No lanza por fallos del sistema generado ni del entorno: son veredictos del informe. Solo lanza
    `ErrorDePlantillas` si las plantillas de Docker estan mal.
    """
    from config.settings import get_settings

    settings = get_settings()
    inicio = time.perf_counter()
    acumulador = _Acumulador(notificar)

    run_id = state.get("run_id") or ""
    if not run_id:
        # Mismo interruptor que el resto del pipeline: sin run_id, sin efectos
        # externos. La suite ejecuta asi el grafo completo sin Docker.
        return informe_omitido("Ejecucion sin efectos externos (run_id vacio).")

    code = state.get("code") or {}
    psm = state.get("psm") or {}
    pim = state.get("pim") or {}
    archivos = code.get("archivos", [])
    if not archivos:
        return informe_omitido("No hay codigo generado que contenedorizar.")

    # --- Disponibilidad -------------------------------------------------
    t0 = time.perf_counter()
    disponible, diagnostico = docker_disponible(ejecutor)
    acumulador.registrar(
        Etapa(
            nombre=NombreEtapa.DISPONIBILIDAD,
            exito=disponible,
            segundos=round(time.perf_counter() - t0, 3),
            detalle=recortar(diagnostico),
        )
    )
    if not disponible:
        return _informe(
            Veredicto.ENTORNO_NO_DISPONIBLE,
            0,
            f"Docker no esta disponible: {diagnostico}",
            acumulador,
            inicio,
        )

    # --- Plantillas y materializacion -----------------------------------
    t0 = time.perf_counter()
    archivos_docker = render_docker(psm.get("pila", "fastapi_postgresql"), run_id)
    # El codigo se reescribe aunque `on_success` de la capa de codigo ya lo hubiera
    # hecho: asi la Macro-QA es autosuficiente y puede repetirse sobre una ejecucion
    # anterior. La escritura es idempotente.
    destino = escribir_en_disco(
        archivos + [{"ruta": r, "contenido": c} for r, c in archivos_docker.items()],
        run_id,
        directorio_base,
    )
    acumulador.registrar(
        Etapa(
            nombre=NombreEtapa.PLANTILLAS,
            exito=True,
            segundos=round(time.perf_counter() - t0, 3),
            detalle=f"{len(archivos_docker)} archivos de contenedorizacion en {destino}",
        )
    )

    proyecto = nombre_proyecto_compose(run_id)
    origenes = {a["ruta"]: a.get("origen", "plantilla") for a in archivos}
    ddl = next((a["contenido"] for a in archivos if a["ruta"] == "sql/schema.sql"), "")
    comunes = {"proyecto_compose": proyecto, "archivos_docker": sorted(archivos_docker)}

    sondas = planificar_sondas(psm, pim)
    sin_alta = entidades_sin_alta(psm, pim, sondas)
    siembra = sql_de_siembra(psm, sin_alta, pim)
    # El plan puede usar una fila de cada entidad sin alta ("$existente.x.id"); se siembra
    # por escenario, solo si la usa (ademas de los catalogos que exige un alta).
    existentes_plan = sin_alta

    # Plan de aceptacion (R2-F3b): antes de levantar nada, porque solo depende de los
    # modelos; si el agente no logra un plan valido, el informe lo dice y sigue.
    plan, error_plan, tokens_plan, intentos_plan = None, None, {}, 0
    descartados: dict[tuple[str, int], str] = {}
    cim = state.get("cim") or {}
    # M5: con criterios congelados del caso, el plan se arma sobre ellos y no sobre las
    # historias del CIM de esta corrida; el resto del CIM (actores) sigue igual.
    congelados = state.get("criterios_aceptacion")
    if congelados:
        from services.aceptacion_congelada import como_historias

        cim_aceptacion = {**cim, "historias_usuario": como_historias(congelados)}
    else:
        cim_aceptacion = cim
    # Acceso por roles (C5): se sondea con la seguridad del PSM, la misma que aplica el
    # codigo (M1); sin ella (PSM anterior), la de los actores del CIM.
    from services.vista_psm import permisos_del_psm

    permisos = permisos_del_psm(psm, cim, pim)
    if plan_previo is not None:
        from schemas.layers.aceptacion import PlanAceptacion

        plan = PlanAceptacion.model_validate(plan_previo)
    elif paquete_aceptacion is not None and cim_aceptacion.get("historias_usuario"):
        from agents.aceptacion_agent import planificar

        try:
            resultado_plan = planificar(
                cim_aceptacion, pim, psm, existentes_plan, paquete_aceptacion, run_id=run_id, llm=llm
            )
            tokens_plan = dict(resultado_plan.token_usage)
            intentos_plan = resultado_plan.attempts
            if resultado_plan.artifact is not None:
                from schemas.layers.aceptacion import PlanAceptacion

                plan = PlanAceptacion.model_validate(resultado_plan.artifact)
                if al_planificar is not None:
                    al_planificar(resultado_plan.artifact)
            else:
                from agents.aceptacion_agent import hoy_del_negocio
                from schemas.layers.aceptacion import contexto_aceptacion, rescatar_plan

                rescate = rescatar_plan(
                    resultado_plan.ultimo_rechazado,
                    contexto_aceptacion(cim_aceptacion, pim, psm, existentes_plan, hoy=hoy_del_negocio()),
                )
                if rescate is not None:
                    # M5b: los escenarios incoherentes quedan como no ejecutados; el resto se mide.
                    plan, descartados = rescate
                    if al_planificar is not None:
                        al_planificar(plan.model_dump(mode="json"))
                else:
                    error_plan = recortar("; ".join(resultado_plan.errors[-2:]) or "sin plan", 1500)
        except Exception as exc:  # noqa: BLE001 - el plan no condiciona la Macro-QA
            error_plan = recortar(f"{type(exc).__name__}: {exc}", 1500)

    with entorno_compose(
        destino, proyecto, ejecutor=ejecutor, al_linea=notificar_log
    ) as entorno:
        resultado = _evaluar(
            entorno, acumulador, sondas, ddl, origenes,
            settings.docker_probe_timeout_s, transporte, siembra, psm, pim,
            cuerpos=cuerpos_de(code),
            permisos=permisos,
        )
        aceptacion = None
        if plan is not None or error_plan is not None:
            aceptacion = _aceptacion(
                entorno, acumulador, plan, error_plan, tokens_plan, cim_aceptacion, pim, psm, siembra,
                settings.docker_probe_timeout_s, transporte, alcanzado=resultado[0] is Veredicto.EVALUADO,
                intentos=intentos_plan, permisos=permisos, congelados=congelados,
                descartados=descartados,
                sin_alta=sin_alta,
            )
        # M6d: lo que solo se ve con la base en marcha (indices creados, filas de la bitacora).
        en_la_base = consultar_tacticas(entorno, psm) if resultado[0] is Veredicto.EVALUADO else None
    # La limpieza la registro el gestor de contexto al salir.
    if entorno.etapas and entorno.etapas[-1].nombre is NombreEtapa.LIMPIEZA:
        acumulador.registrar(entorno.etapas[-1])

    veredicto, nivel, motivo, extra = resultado
    if aceptacion is not None:
        extra = {**extra, "aceptacion": aceptacion}
    if psm.get("tacticas"):
        extra = {**extra, "tacticas": verificar_tacticas(
            psm, archivos, extra.get("sondas") or [], extra.get("permisos") or [], aceptacion, en_la_base,
        )}
    return _informe(veredicto, nivel, motivo, acumulador, inicio, **comunes, **extra)


def _aceptacion(
    entorno: EntornoCompose,
    acumulador: _Acumulador,
    plan: Any,
    error_plan: str | None,
    tokens: dict[str, int],
    cim: dict[str, Any],
    pim: dict[str, Any],
    psm: dict[str, Any],
    siembra: tuple[str, dict[str, str]],
    tiempo: float,
    transporte: httpx.BaseTransport | None,
    alcanzado: bool,
    intentos: int = 0,
    permisos: Any = None,
    congelados: dict[str, Any] | None = None,
    descartados: dict[tuple[str, int], str] | None = None,
    sin_alta: list[str] | None = None,
) -> Any:
    """Ejecuta el plan de aceptacion, con la base limpia en cada escenario (R2-F3b)."""
    from agents.aceptacion_agent import ejecutar_plan
    from schemas.layers.aceptacion import EstadoCriterio, ResultadoCriterio, resumir

    t0 = time.perf_counter()
    url = entorno.url_base() if alcanzado else None
    if plan is None or url is None:
        criterios = [
            ResultadoCriterio(
                historia=h["identificador"], criterio=i + 1, texto=c, estado=EstadoCriterio.NO_EJECUTADO,
                motivo=error_plan and "el agente no produjo un plan valido" or "el servicio no llego a ejecutarse",
            )
            for h in cim.get("historias_usuario", [])
            for i, c in enumerate(h.get("criterios_aceptacion", []))
        ]
    else:
        tablas = [t["nombre"] for t in psm.get("tablas", [])]
        sin_alta = list(sin_alta or [])
        requeridos = catalogos_requeridos(psm, sin_alta)
        siembras: dict[tuple[str, ...], tuple[str, dict[str, str]]] = {}

        # M6g: un paso que ejecuta un rol dueno (el primer rol permitido de su operacion)
        # necesita su registro propio en ese escenario, y solo en ese.
        propios = preparar_duenos(entorno, psm, pim) if psm.get("seguridad") else {}
        del_dueno = {
            o["identificador"]: propios[rol]["entidad"]
            for o in pim.get("operaciones", [])
            for rol in [(permisos.de(o["identificador"]) or [None])[0] if permisos is not None else None]
            if rol in propios
        }

        def reiniciar(escenario: Any = None) -> dict[str, dict[str, Any]]:
            propias = {del_dueno[p.operacion] for p in getattr(escenario, "pasos", []) if p.operacion in del_dueno}
            entidades = tuple(sorted(set(entidades_del_escenario(escenario, sin_alta, requeridos)) | propias))
            if entidades not in siembras:
                siembras[entidades] = sql_de_siembra(psm, list(entidades), pim)
            sql_siembra, tablas_sembradas = siembras[entidades]
            limpieza = f"TRUNCATE {', '.join(tablas)} RESTART IDENTITY CASCADE;" if tablas else ""
            salida = entorno.ejecutar_sql("\n".join(p for p in (limpieza, sql_siembra) if p))
            if salida is None or not salida.exito:
                raise RuntimeError(salida.texto if salida else "Docker no respondio")
            return leer_siembra(salida.salida, tablas_sembradas) if sql_siembra else {}

        sesiones = iniciar_sesiones(url, permisos, tiempo, transporte, duenos={r: p["usuario"] for r, p in propios.items()})
        encabezados, _ = cabeceras_de_acceso(permisos, sesiones)
        criterios = ejecutar_plan(
            plan, cim, pim, psm, url, reiniciar, tiempo, transporte, encabezados=encabezados,
            descartados=descartados,
        )
    from services.aceptacion_congelada import referencia

    resumen = resumir(criterios, error_plan, tokens, intentos, referencia(congelados) if congelados else None)
    acumulador.registrar(
        Etapa(
            nombre=NombreEtapa.ACEPTACION,
            exito=plan is not None and url is not None,
            segundos=round(time.perf_counter() - t0, 3),
            detalle=recortar(
                f"{resumen.cumplidos} criterios cumplidos, {resumen.no_cumplidos} no cumplidos, "
                f"{resumen.no_verificables} no verificables, {resumen.no_ejecutados} no ejecutados"
                + (f"; {error_plan}" if error_plan else "")
            ),
        )
    )
    return resumen


def _evaluar(
    entorno: EntornoCompose,
    acumulador: _Acumulador,
    sondas: list[Sonda],
    ddl: str,
    origenes: dict[str, str],
    tiempo_sonda: float,
    transporte: httpx.BaseTransport | None,
    siembra: tuple[str, dict[str, str]] = ("", {}),
    psm: dict[str, Any] | None = None,
    pim: dict[str, Any] | None = None,
    oraculo: Oraculo | None = None,
    cuerpos: Cuerpos | None = None,
    permisos: Any = None,
) -> tuple[Veredicto, int, str, dict[str, Any]]:
    """Recorre la escala de niveles y se detiene en el primero que falla."""
    if not acumulador.registrar(entorno.construir()).exito:
        return Veredicto.IMAGEN_FALLIDA, 0, "La imagen del servicio no se construyo.", {}

    if not acumulador.registrar(entorno.levantar_base()).exito:
        # No es un fallo del codigo generado: la imagen de PostgreSQL es fija.
        return (
            Veredicto.ARRANQUE_FALLIDO,
            1,
            "PostgreSQL no llego a aceptar conexiones; el servicio no pudo probarse.",
            {"atribucion_arranque": Atribucion.INDETERMINADA},
        )

    arranque = acumulador.registrar(entorno.levantar_servicio())
    if not arranque.exito:
        atribucion, archivo, excepcion = atribuir_fallo(arranque.detalle, origenes)
        return (
            Veredicto.ARRANQUE_FALLIDO,
            1,
            "El servicio no arranco o su sonda de vida no respondio.",
            {
                "atribucion_arranque": atribucion,
                "archivo_del_fallo_arranque": archivo,
                "excepcion_arranque": excepcion,
            },
        )

    if not acumulador.registrar(entorno.aplicar_ddl(ddl)).exito:
        return Veredicto.DDL_FALLIDO, 2, "PostgreSQL rechazo el DDL generado desde el PSM.", {}

    # Las pruebas internas se registran pero no condicionan el nivel: la escala la
    # definen el arranque, el DDL y las rutas del PSM.
    acumulador.registrar(entorno.pruebas_internas())

    t0 = time.perf_counter()
    permisos_probados: list[ResultadoPermiso] = []
    duenos_probados: list[ResultadoDueno] = []
    negativas: list[dict[str, Any]] = []
    tokens: dict[str, str] = {}
    # Filas de las entidades que la API no puede crear (R2-F1). No condiciona el
    # nivel: si la siembra falla, esas sondas quedaran sin dependencia.
    sql_siembra, tablas_sembradas = siembra
    iniciales: Capturados = {}
    if sql_siembra:
        salida = entorno.ejecutar_sql(sql_siembra)
        if salida is not None and salida.exito:
            iniciales = leer_siembra(salida.salida, tablas_sembradas)
    url = entorno.url_base()
    if url is None:
        resultados = [
            ResultadoSonda(
                metodo=s.metodo,
                ruta=s.ruta,
                ruta_invocada=s.ruta,
                origen_pim=s.origen_pim,
                codigo_esperado=s.codigo_esperado,
                clasificacion=ClasificacionSonda.SIN_RESPUESTA,
                segundos=0.0,
                extracto="No se pudo resolver el puerto publicado del servicio.",
            )
            for s in sondas
        ]
    else:
        # Oraculo OCL (R2-F3b): las postcondiciones del PIM, evaluadas dentro del
        # contenedor de la app, que tiene el ORM y la conexion a la base.
        lista = contratos(psm, pim) if psm and pim else []
        if oraculo is None and lista and transporte is None:
            oraculo = _oraculo_en_contenedor(entorno, psm or {}, pim or {})
        # M6g: el registro propio de cada rol dueno de su instancia, antes de iniciar sesion.
        propios = preparar_duenos(entorno, psm or {}, pim) if (psm or {}).get("seguridad") else {}
        tokens = iniciar_sesiones(
            url, permisos, tiempo_sonda, transporte, duenos={r: p["usuario"] for r, p in propios.items()}
        )
        por_operacion = {
            operacion: (rol, {"Authorization": f"Bearer {tokens[rol]}"}, entradas, propio["id"])
            for rol, propio in propios.items() if rol in tokens
            for operacion, entradas in propio["entradas"].items()
        }
        encabezados, negado = cabeceras_de_acceso(permisos, tokens)
        try:
            resultados = sondear(
                url,
                sondas,
                tiempo_sonda,
                transporte=transporte,
                logs=lambda: entorno.logs("app", 200),
                origenes=origenes,
                capturados_iniciales=iniciales,
                oraculo=oraculo,
                contratos_por_op={c.identificador: c for c in lista},
                pim=pim,
                psm=psm,
                cuerpos=cuerpos,
                encabezados=encabezados,
                negado=negado,
                permisos_probados=permisos_probados,
                propios=por_operacion,
                duenos_probados=duenos_probados,
                negativas=negativas,
            )
        finally:
            if oraculo is not None:
                oraculo.cerrar()

    conformes = sum(r.clasificacion is ClasificacionSonda.CONFORME for r in resultados)
    metricas = metricas_de(resultados)
    acumulador.registrar(
        Etapa(
            nombre=NombreEtapa.SONDAS,
            exito=url is not None,
            segundos=round(time.perf_counter() - t0, 3),
            detalle=(
                f"{conformes} de {len(resultados)} rutas conformes en {url or '(sin URL)'}"
                f" (tasa real {metricas.tasa_real:.0%}; {metricas.rechazos_regla} rechazos de "
                f"regla verificados, {metricas.defectos_4xx} defectos 4xx, "
                f"{metricas.errores_5xx} 5xx, {metricas.sin_dependencia} sin dependencia)"
                + (
                    f"; postcondiciones del PIM: {metricas.postcondiciones_cumplidas} de "
                    f"{metricas.postcondiciones_evaluadas} cumplidas"
                    if metricas.postcondiciones_evaluadas else ""
                )
                + (f"; filas sembradas: {', '.join(sorted(iniciales))}" if iniciales else "")
                + (
                    f"; sesion iniciada con {len(tokens)} de {len(permisos.identificadores)} roles, "
                    f"{sum(p.conforme for p in permisos_probados)} de {len(permisos_probados)} "
                    "permisos negados con 403"
                    if permisos is not None else ""
                )
                + (
                    f"; dueno de la instancia: {sum(d.conforme for d in duenos_probados)} de "
                    f"{len(duenos_probados)} sondas sobre el registro propio"
                    if duenos_probados else ""
                )
                + (
                    f"; sondas negativas de las reglas: {sum(n['conforme'] for n in negativas)} de "
                    f"{len(negativas)} rechazadas como manda el negocio"
                    if negativas else ""
                )
            ),
        )
    )

    # El frontend se evalua pero no condiciona el nivel: la escala mide el backend.
    acumulador.registrar(evaluar_frontend(entorno, tiempo_sonda, transporte))

    todas = bool(resultados) and conformes == len(resultados)
    motivo = (
        "Todas las rutas del PSM respondieron con su codigo de exito."
        if todas
        else f"{len(resultados) - conformes} de {len(resultados)} rutas no fueron conformes."
    )
    return Veredicto.EVALUADO, 4 if todas else 3, motivo, {
        "sondas": resultados, "permisos": permisos_probados, "duenos": duenos_probados,
        "negativas": negativas,
    }


def _oraculo_en_contenedor(entorno: EntornoCompose, psm: dict[str, Any], pim: dict[str, Any]) -> Oraculo | None:
    """Copia el programa del oraculo al contenedor de la app y lo deja escuchando."""
    import tempfile

    with tempfile.TemporaryDirectory() as temporal:
        archivo = Path(temporal) / "oraculo.py"
        archivo.write_text(programa_oraculo(psm, pim), encoding="utf-8")
        if not entorno.copiar(archivo, "app", "/tmp/oraculo.py"):
            logger.warning("No se pudo copiar el oraculo OCL al contenedor; las sondas no lo usaran.")
            return None
    try:
        return OraculoProceso(entorno.comando_exec("app", "python", "-u", "/tmp/oraculo.py"))
    except OSError as exc:
        logger.warning("No se pudo iniciar el oraculo OCL: %s", exc)
        return None
