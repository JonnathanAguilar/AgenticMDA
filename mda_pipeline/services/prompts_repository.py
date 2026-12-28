"""Prompts de los agentes en MongoDB Atlas, versionados como paquetes.

Modelo de datos, en dos colecciones:

* `prompts`            - un documento por agente: la version activa y el historial de activaciones. Es lo unico que cambia al publicar o al reactivar una version anterior.
* `prompts_versiones`  - una fila por version del paquete (las ocho piezas de `agents.prompts.PIEZAS`), con su estado:
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pymongo import ASCENDING, DESCENDING
from pymongo.collection import Collection
from pymongo.errors import DuplicateKeyError, PyMongoError

from agents.prompts import (
    AGENTES,
    BORRADOR,
    PUBLICADA,
    JuegoDePrompts,
    Paquete,
    calcular_hash,
    validar_piezas,
)
from config.logging_config import get_logger
from schemas.state import LayerName, utc_now_iso
from services.state_repository import PersistenceNotConfiguredError, get_database

logger = get_logger(__name__)

PROMPTS_COLLECTION = "prompts"
VERSIONES_COLLECTION = "prompts_versiones"

# Seleccion de version al ejecutar: un numero, "borrador" o None (la activa).
Seleccion = int | str | None


class PromptInexistente(LookupError):
    """No existe el agente, la version pedida o el borrador."""


class BorradorExistente(RuntimeError):
    """El agente ya tiene un borrador; hay que publicarlo o descartarlo antes."""


class ConflictoDeEdicion(RuntimeError):
    """El borrador cambio desde que el editor lo cargo."""


class SinCambios(ValueError):
    """El borrador es identico a una version publicada."""


class PromptsNoDisponibles(RuntimeError):
    """No se pudieron leer los prompts de Atlas: la ejecucion no puede empezar."""


def agente_de(valor: str | LayerName) -> LayerName:
    """Normaliza el nombre de un agente y rechaza los que no tienen prompts."""
    try:
        agente = LayerName(
            str(valor.value if isinstance(valor, LayerName) else valor).upper()
        )
    except ValueError as exc:
        raise PromptInexistente(f"Agente desconocido: {valor!r}.") from exc
    if agente not in AGENTES:
        raise PromptInexistente(f"El agente {agente.value} no tiene prompts.")
    return agente


def _prompts() -> Collection:
    return get_database()[PROMPTS_COLLECTION]


def _versiones() -> Collection:
    return get_database()[VERSIONES_COLLECTION]


def ensure_indexes() -> None:
    """Indices de los prompts. Idempotente, se llama al arrancar la API."""
    _prompts().create_index(
        [("agente", ASCENDING)], unique=True, name="uq_prompt_agente"
    )
    _versiones().create_index(
        [("agente", ASCENDING), ("version", ASCENDING)],
        unique=True,
        name="uq_prompt_version",
    )


def _documento(agente: LayerName) -> dict[str, Any]:
    documento = _prompts().find_one({"agente": agente.value}, {"_id": False})
    if documento is None:
        raise PromptInexistente(
            f"El agente {agente.value} no tiene prompts en Atlas. "
            "Restaura el respaldo con `python scripts/importar_prompts.py`."
        )
    return documento


def _fila(agente: LayerName, version: int) -> dict[str, Any]:
    fila = _versiones().find_one(
        {"agente": agente.value, "version": version}, {"_id": False}
    )
    if fila is None:
        raise PromptInexistente(
            f"El agente {agente.value} no tiene la version {version}."
        )
    return fila


def _borrador(agente: LayerName) -> dict[str, Any] | None:
    return _versiones().find_one(
        {"agente": agente.value, "estado": BORRADOR}, {"_id": False}
    )


def _ultima_version(agente: LayerName) -> int:
    cursor = (
        _versiones()
        .find({"agente": agente.value}, {"_id": False, "version": True})
        .sort("version", DESCENDING)
        .limit(1)
    )
    ultima = next(iter(cursor), None)
    return ultima["version"] if ultima else 0


def _detalle(fila: dict[str, Any], activa: int) -> dict[str, Any]:
    return {**fila, "activa": fila["estado"] == PUBLICADA and fila["version"] == activa}


def listar() -> list[dict[str, Any]]:
    """Un resumen por agente: version activa, borrador pendiente y ultima edicion."""
    resumen = []
    vigentes = {agente.value for agente in AGENTES}
    for documento in _prompts().find({}, {"_id": False}):
        if documento["agente"] not in vigentes:
            continue
        agente = LayerName(documento["agente"])
        borrador = _borrador(agente)
        resumen.append(
            {
                "agente": agente.value,
                "version_activa": documento["version_activa"],
                "borrador": borrador["version"] if borrador else None,
                "actualizado": documento.get("actualizado"),
            }
        )
    orden = {agente.value: indice for indice, agente in enumerate(AGENTES)}
    return sorted(resumen, key=lambda fila: orden.get(fila["agente"], 99))


def obtener(agente: str | LayerName, version: Seleccion = None) -> dict[str, Any]:
    """Una version con sus piezas: la activa, un numero concreto o el borrador.

    Raises:
        PromptInexistente: si no existe el agente, la version o el borrador.
    """
    agente = agente_de(agente)
    activa = _documento(agente)["version_activa"]
    if version == BORRADOR:
        fila = _borrador(agente)
        if fila is None:
            raise PromptInexistente(f"El agente {agente.value} no tiene borrador.")
    else:
        fila = _fila(agente, activa if version is None else int(version))
    return _detalle(fila, activa)


def versiones(agente: str | LayerName) -> list[dict[str, Any]]:
    """Historial de un agente, de la mas reciente a la primera, sin las piezas."""
    agente = agente_de(agente)
    activa = _documento(agente)["version_activa"]
    filas = _versiones().find({"agente": agente.value}, {"_id": False, "piezas": False})
    return [_detalle(fila, activa) for fila in filas.sort("version", DESCENDING)]


def activaciones(agente: str | LayerName) -> list[dict[str, Any]]:
    """Que version estuvo activa desde cuando: la bitacora del rollback."""
    return list(_documento(agente_de(agente)).get("activaciones", []))

def resolver(
    agente: str | LayerName, seleccion: Seleccion = None, permitir_borrador: bool = True
) -> Paquete:
    """El paquete con que correra un agente.

    Raises:
        PromptInexistente: la version o el borrador no existen.
        ValueError: se pidio un borrador y no esta permitido (el arnes de
            experimentos solo acepta versiones publicadas).
    """
    if seleccion == BORRADOR and not permitir_borrador:
        raise ValueError(
            "Los experimentos solo aceptan versiones publicadas: publica el borrador "
            "o fija una version."
        )
    fila = obtener(agente, seleccion)
    return Paquete(
        agente=LayerName(fila["agente"]),
        piezas=dict(fila["piezas"]),
        version=fila["version"],
        estado=fila["estado"],
        hash=fila["hash"],
    )


def resolver_juego(
    fijadas: dict[str, Seleccion] | None = None, permitir_borrador: bool = True
) -> JuegoDePrompts:
    """Un paquete por agente: el fijado para cada uno o, si no, el activo.

    Se llama una vez al arrancar la ejecucion: publicar otra version mientras corre
    no le cambia los prompts.

    Raises:
        PromptsNoDisponibles: Atlas no respondio.
        PromptInexistente: una version fijada no existe.
        ValueError: un borrador fijado sin permitirlo, o un agente desconocido.
    """
    fijadas = {agente_de(nombre): valor for nombre, valor in (fijadas or {}).items()}
    try:
        return {
            agente: resolver(agente, fijadas.get(agente), permitir_borrador)
            for agente in AGENTES
        }
    except (PyMongoError, PersistenceNotConfiguredError) as exc:
        raise _no_disponibles() from exc


def paquete_activo(agente: str | LayerName) -> Paquete:
    """El paquete activo de un agente, para ejecutarlo de forma aislada.

    Raises:
        PromptsNoDisponibles: Atlas no respondio.
        PromptInexistente: el agente no tiene prompts (falta sembrar).
    """
    try:
        return resolver(agente)
    except (PyMongoError, PersistenceNotConfiguredError) as exc:
        raise _no_disponibles() from exc


def _no_disponibles() -> PromptsNoDisponibles:
    return PromptsNoDisponibles(
        "No se pudieron leer los prompts de MongoDB Atlas; la ejecucion no se inicia "
        "sin un prompt registrable."
    )


# --------------------------------------------------------------------------
# Escritura
# --------------------------------------------------------------------------


def crear_borrador(agente: str | LayerName, desde: int | None = None) -> dict[str, Any]:
    """Abre un borrador copiando una version publicada (por defecto, la activa).

    Raises:
        BorradorExistente: ya hay uno abierto.
        PromptInexistente: la version de partida no existe.
    """
    agente = agente_de(agente)
    documento = _documento(agente)
    if _borrador(agente) is not None:
        raise BorradorExistente(
            f"El agente {agente.value} ya tiene un borrador; publicalo o descartalo."
        )
    base = _fila(agente, desde or documento["version_activa"])
    ahora = utc_now_iso()
    version = _ultima_version(agente) + 1
    try:
        _versiones().insert_one(
            {
                "agente": agente.value,
                "version": version,
                "estado": BORRADOR,
                "piezas": dict(base["piezas"]),
                "hash": base["hash"],
                "nota": "",
                "base": base["version"],
                "creado": ahora,
                "actualizado": ahora,
            }
        )
    except DuplicateKeyError as exc:
        raise BorradorExistente(
            f"Otro editor abrio un borrador de {agente.value} al mismo tiempo."
        ) from exc
    logger.info(
        "Prompts %s: borrador v%d abierto desde v%d",
        agente.value,
        version,
        base["version"],
    )
    return obtener(agente, BORRADOR)


def guardar_borrador(
    agente: str | LayerName, piezas: dict[str, str], hash_base: str, nota: str = ""
) -> dict[str, Any]:
    """Reemplaza las piezas del borrador tras validarlas.

    Raises:
        PromptInexistente: no hay borrador.
        ConflictoDeEdicion: el borrador ya no tiene el hash del que partio el editor.
        PromptInvalido: alguna pieza no compila o viola su contrato de variables.
    """
    agente = agente_de(agente)
    borrador = _borrador(agente)
    if borrador is None:
        raise PromptInexistente(f"El agente {agente.value} no tiene borrador.")
    if borrador["hash"] != hash_base:
        raise ConflictoDeEdicion(
            f"El borrador de {agente.value} cambio desde que lo abriste; recargalo."
        )
    normalizadas = validar_piezas(agente, piezas)
    _versiones().update_one(
        {"agente": agente.value, "version": borrador["version"]},
        {
            "$set": {
                "piezas": normalizadas,
                "hash": calcular_hash(normalizadas),
                "nota": nota.strip(),
                "actualizado": utc_now_iso(),
            }
        },
    )
    return obtener(agente, BORRADOR)


def _activar(agente: LayerName, version: int, documento: dict[str, Any]) -> None:
    ahora = utc_now_iso()
    historial = [
        *documento.get("activaciones", []),
        {"version": version, "fecha": ahora},
    ]
    _prompts().update_one(
        {"agente": agente.value},
        {
            "$set": {
                "version_activa": version,
                "activaciones": historial,
                "actualizado": ahora,
            }
        },
    )


def publicar(agente: str | LayerName, nota: str | None = None) -> dict[str, Any]:
    """Congela el borrador y lo deja activo.

    La nota es obligatoria: es lo unico que explica, meses despues, por que cambio
    un prompt entre dos experimentos.

    Raises:
        PromptInexistente: no hay borrador.
        SinCambios: el borrador es identico a una version publicada.
        ValueError: sin nota.
        PromptInvalido: el borrador no valida (p. ej. si se edito a mano en Atlas).
    """
    agente = agente_de(agente)
    documento = _documento(agente)
    borrador = _borrador(agente)
    if borrador is None:
        raise PromptInexistente(f"El agente {agente.value} no tiene borrador.")
    nota = (nota if nota is not None else borrador.get("nota", "")).strip()
    if not nota:
        raise ValueError("Publicar exige una nota que explique el cambio.")
    validar_piezas(agente, borrador["piezas"])

    igual = _versiones().find_one(
        {"agente": agente.value, "estado": PUBLICADA, "hash": borrador["hash"]},
        {"_id": False, "version": True},
    )
    if igual is not None:
        raise SinCambios(
            f"El borrador es identico a la version {igual['version']}; reactivala en "
            "lugar de publicar una copia."
        )

    ahora = utc_now_iso()
    _versiones().update_one(
        {"agente": agente.value, "version": borrador["version"]},
        {
            "$set": {
                "estado": PUBLICADA,
                "nota": nota,
                "publicado": ahora,
                "actualizado": ahora,
            }
        },
    )
    _activar(agente, borrador["version"], documento)
    logger.info("Prompts %s: v%d publicada y activa", agente.value, borrador["version"])
    return obtener(agente)


def activar(agente: str | LayerName, version: int) -> dict[str, Any]:
    """Reactiva una version publicada (rollback) sin crear una nueva.

    Raises:
        PromptInexistente: la version no existe.
        ValueError: la version es un borrador.
    """
    agente = agente_de(agente)
    documento = _documento(agente)
    fila = _fila(agente, version)
    if fila["estado"] != PUBLICADA:
        raise ValueError("Solo se puede activar una version publicada.")
    if documento["version_activa"] != version:
        _activar(agente, version, documento)
        logger.info("Prompts %s: v%d reactivada", agente.value, version)
    return obtener(agente)


def descartar_borrador(agente: str | LayerName) -> None:
    """Borra el borrador. Las versiones publicadas no se borran nunca.

    Una ejecucion que corrio con el borrador conserva su copia de las piezas.
    """
    agente = agente_de(agente)
    borrador = _borrador(agente)
    if borrador is None:
        raise PromptInexistente(f"El agente {agente.value} no tiene borrador.")
    _versiones().delete_one({"agente": agente.value, "version": borrador["version"]})
    logger.info(
        "Prompts %s: borrador v%d descartado", agente.value, borrador["version"]
    )


# --------------------------------------------------------------------------
# Carga inicial y respaldo
# --------------------------------------------------------------------------


def sembrar(paquetes: Mapping[LayerName, dict[str, str]], nota: str) -> list[str]:
    """Carga como v1 publicada y activa los paquetes de los agentes que no tengan prompts.

    Idempotente y nunca sobrescribe: un agente que ya tiene prompts, en cualquier
    version, se deja intacto.

    Returns:
        Los agentes sembrados.
    """
    sembrados = []
    for agente, piezas in paquetes.items():
        if _prompts().find_one({"agente": agente.value}) is not None:
            continue
        piezas = validar_piezas(agente, piezas)
        # Versiones huerfanas de una siembra interrumpida bloquearian la v1.
        _versiones().delete_many({"agente": agente.value})
        ahora = utc_now_iso()
        _versiones().insert_one(
            {
                "agente": agente.value,
                "version": 1,
                "estado": PUBLICADA,
                "piezas": piezas,
                "hash": calcular_hash(piezas),
                "nota": nota,
                "base": None,
                "creado": ahora,
                "actualizado": ahora,
                "publicado": ahora,
            }
        )
        _prompts().insert_one(
            {
                "agente": agente.value,
                "version_activa": 1,
                "activaciones": [{"version": 1, "fecha": ahora}],
                "creado": ahora,
                "actualizado": ahora,
            }
        )
        sembrados.append(agente.value)
    if sembrados:
        logger.info("Prompts sembrados: %s", sembrados)
    return sembrados


def exportar() -> dict[str, Any]:
    """Todas las versiones de todos los agentes, con su historial de activaciones.

    Es el respaldo de Atlas: un archivo que `restaurar` vuelve a cargar tal cual, con
    los mismos numeros de version y los mismos hashes que registraron las ejecuciones.
    """
    return {
        "exportado": utc_now_iso(),
        "prompts": sorted(
            _prompts().find({}, {"_id": False}), key=lambda d: d["agente"]
        ),
        "versiones": sorted(
            _versiones().find({}, {"_id": False}),
            key=lambda v: (v["agente"], v["version"]),
        ),
    }


class RespaldoInvalido(ValueError):
    """El respaldo no se puede restaurar sin romper el historial."""


def restaurar(respaldo: Mapping[str, Any], reemplazar: bool = False) -> list[str]:
    """Carga un respaldo de `exportar`.

    Sin `reemplazar`, solo sobre una base sin prompts: mezclar un respaldo con versiones
    ya existentes duplicaria numeros de version. Con `reemplazar`, borra antes todo.

    Returns:
        Los agentes restaurados.

    Raises:
        RespaldoInvalido: la base ya tiene prompts, o una version activa no existe.
    """
    documentos = list(respaldo.get("prompts", []))
    versiones = list(respaldo.get("versiones", []))
    existentes = {(v["agente"], v["version"]) for v in versiones}
    for documento in documentos:
        if (documento["agente"], documento["version_activa"]) not in existentes:
            raise RespaldoInvalido(
                f"{documento['agente']}: la version activa v{documento['version_activa']} "
                "no esta en el respaldo."
            )
    if not reemplazar and _prompts().find_one({}) is not None:
        raise RespaldoInvalido(
            "Atlas ya tiene prompts. Usa la opcion de reemplazar para borrarlos antes."
        )

    _prompts().delete_many({})
    _versiones().delete_many({})
    for version in versiones:
        _versiones().insert_one(dict(version))
    for documento in documentos:
        _prompts().insert_one(dict(documento))
    restaurados = sorted(d["agente"] for d in documentos)
    logger.info("Prompts restaurados: %s", restaurados)
    return restaurados
