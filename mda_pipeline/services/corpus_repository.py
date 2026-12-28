"""Corpus de casos de estudio en MongoDB Atlas, con versiones inmutables.

Modelo de datos, en dos colecciones:

* `casos`           - un documento por caso: nombre (clave estable), titulo,
                      descripcion y la version vigente. Es lo unico mutable.
* `casos_versiones` - una fila por version del texto de requisitos, append-only.
                      Editar un caso inserta la version N+1; ninguna version se
                      reescribe.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pymongo import ASCENDING, DESCENDING
from pymongo.collection import Collection
from pymongo.errors import DuplicateKeyError

from config.logging_config import get_logger
from schemas.state import utc_now_iso
from services.state_repository import get_database

logger = get_logger(__name__)

CASOS_COLLECTION = "casos"
VERSIONES_COLLECTION = "casos_versiones"

PATRON_NOMBRE = re.compile(r"^[a-z0-9_]{3,64}$")
DIRECTORIO_CASOS = Path(__file__).resolve().parent.parent / "corpus" / "casos"
MANIFIESTO_CASOS = "casos.json"


class CasoInexistente(LookupError):
    """No existe el caso (o la version) pedido."""


class CasoDuplicado(ValueError):
    """Ya existe un caso con ese nombre."""


class ConflictoDeVersion(RuntimeError):
    """La version base del guardado ya no es la vigente."""

    def __init__(self, nombre: str, version_base: int, vigente: int) -> None:
        super().__init__(
            f"El caso '{nombre}' esta en la version {vigente}; "
            f"el guardado partia de la version {version_base}."
        )
        self.vigente = vigente


@dataclass(frozen=True)
class CasoSemilla:
    nombre: str
    titulo: str
    descripcion: str
    requisitos: str
    nivel: str | None = None


def normalizar(requisitos: str) -> str:
    """Forma canonica del texto: saltos de linea Unix y sin blancos en los extremos. El navegador entrega el contenido de un `textarea` con `\\n`, y un archivo editado en Windows puede traer `\\r\\n`: sin normalizar, el mismo texto tendria dos hashes."""
    return requisitos.replace("\r\n", "\n").replace("\r", "\n").strip()


def calcular_hash(requisitos: str) -> str:
    """SHA-256 del texto normalizado: identifica la entrada exacta de una ejecucion."""
    return hashlib.sha256(normalizar(requisitos).encode("utf-8")).hexdigest()


def validar_nombre(nombre: str) -> None:
    if not PATRON_NOMBRE.fullmatch(nombre):
        raise ValueError(
            f"Nombre de caso invalido: {nombre!r}. Usa de 3 a 64 caracteres entre minusculas, digitos y guion bajo."
        )


def leer_semilla(directorio: Path = DIRECTORIO_CASOS) -> list[CasoSemilla]:
    """Casos de `corpus/casos/*/texto.md`, en orden de nombre; el manifiesto aporta los metadatos."""
    manifiesto = json.loads((directorio / MANIFIESTO_CASOS).read_text(encoding="utf-8"))
    metadatos = {entrada["nombre"]: entrada for entrada in manifiesto["casos"]}
    textos = {ruta.parent.name: ruta for ruta in sorted(directorio.glob("*/texto.md"))}
    if set(textos) != set(metadatos):
        raise ValueError(
            f"{directorio / MANIFIESTO_CASOS} no coincide con las carpetas de casos: sin metadatos "
            f"{sorted(set(textos) - set(metadatos))}, sin texto.md {sorted(set(metadatos) - set(textos))}."
        )
    return [
        CasoSemilla(
            nombre=nombre,
            titulo=metadatos[nombre]["titulo"],
            descripcion=metadatos[nombre].get("descripcion", ""),
            requisitos=normalizar(ruta.read_text(encoding="utf-8")),
            nivel=metadatos[nombre].get("nivel"),
        )
        for nombre, ruta in textos.items()
    ]


def _casos() -> Collection:
    return get_database()[CASOS_COLLECTION]


def _versiones() -> Collection:
    return get_database()[VERSIONES_COLLECTION]


def ensure_indexes() -> None:
    """Crea los indices del corpus. Idempotente, se llama al arrancar la API."""
    _casos().create_index([("nombre", ASCENDING)], unique=True, name="uq_caso_nombre")
    _versiones().create_index(
        [("caso", ASCENDING), ("version", ASCENDING)],
        unique=True,
        name="uq_caso_version",
    )


def _documento_caso(nombre: str) -> dict[str, Any]:
    documento = _casos().find_one({"nombre": nombre}, {"_id": False})
    if documento is None:
        raise CasoInexistente(f"No existe el caso '{nombre}'.")
    return documento


def _ultima_version(nombre: str) -> dict[str, Any] | None:
    cursor = (
        _versiones()
        .find({"caso": nombre}, {"_id": False})
        .sort("version", DESCENDING)
        .limit(1)
    )
    return next(iter(cursor), None)


def listar() -> list[dict[str, Any]]:
    """Casos ordenados por nombre, sin el texto de sus requisitos."""
    return list(_casos().find({}, {"_id": False}).sort("nombre", ASCENDING))


def obtener(nombre: str, version: int | None = None) -> dict[str, Any]:
    """Un caso con el texto de la version pedida, o de la vigente si no se indica.

    Raises:
        CasoInexistente: si no existe el caso o esa version.
    """
    caso = _documento_caso(nombre)
    ultima = _ultima_version(nombre)
    if version is None or (ultima and ultima["version"] == version):
        fila = ultima
    else:
        fila = _versiones().find_one(
            {"caso": nombre, "version": version}, {"_id": False}
        )
    if fila is None or ultima is None:
        raise CasoInexistente(f"El caso '{nombre}' no tiene la version {version}.")
    return {
        "nombre": nombre,
        "titulo": caso["titulo"],
        "descripcion": caso.get("descripcion", ""),
        "version": fila["version"],
        "version_vigente": ultima["version"],
        "requisitos": fila["requisitos"],
        "hash": fila["hash"],
        "nota": fila.get("nota", ""),
        "creado": fila["creado"],
    }


def cargar_para_script(
    nombre: str, version: int | None = None, semilla: bool = False
) -> tuple[str, int | None]:
    """Texto de un caso y su version, para los guiones de demostracion.

    Con `semilla` lee `corpus/casos/` sin red; esa entrada no tiene version en
    Atlas y se devuelve `None`.

    Raises:
        CasoInexistente: con los casos disponibles en el mensaje.
    """
    if semilla:
        casos = {c.nombre: c.requisitos for c in leer_semilla()}
        if nombre not in casos:
            raise CasoInexistente(
                f"Caso '{nombre}' inexistente. Disponibles: {sorted(casos)}."
            )
        return casos[nombre], None
    try:
        caso = obtener(nombre, version)
    except CasoInexistente as exc:
        disponibles = [c["nombre"] for c in listar()]
        raise CasoInexistente(f"{exc} Disponibles: {disponibles}.") from exc
    return caso["requisitos"], caso["version"]


def versiones(nombre: str) -> list[dict[str, Any]]:
    """Historial de un caso, de la mas reciente a la primera, sin el texto."""
    _documento_caso(nombre)
    proyeccion = {"_id": False, "requisitos": False}
    return list(
        _versiones().find({"caso": nombre}, proyeccion).sort("version", DESCENDING)
    )


# --------------------------------------------------------------------------
# Escritura
# --------------------------------------------------------------------------


def _insertar_version(
    nombre: str, version: int, requisitos: str, nota: str
) -> dict[str, Any]:
    fila = {
        "caso": nombre,
        "version": version,
        "requisitos": requisitos,
        "hash": calcular_hash(requisitos),
        "nota": nota,
        "creado": utc_now_iso(),
    }
    _versiones().insert_one(dict(fila))
    return fila


def crear(
    nombre: str, titulo: str, requisitos: str, descripcion: str = "", nota: str = ""
) -> dict[str, Any]:
    """Da de alta un caso con su version 1.

    Raises:
        ValueError: nombre invalido o requisitos vacios.
        CasoDuplicado: si el nombre ya existe.
    """
    validar_nombre(nombre)
    requisitos = normalizar(requisitos)
    if not requisitos:
        raise ValueError("Los requisitos no pueden estar vacios.")
    if _casos().find_one({"nombre": nombre}) is not None:
        raise CasoDuplicado(f"Ya existe el caso '{nombre}'.")

    # Versiones huerfanas de un borrado interrumpido: sin caso no las ve nadie, y
    # bloquearian la version 1 del caso nuevo.
    _versiones().delete_many({"caso": nombre})
    try:
        _insertar_version(nombre, 1, requisitos, nota or "Version inicial")
    except DuplicateKeyError as exc:
        raise CasoDuplicado(f"Ya existe el caso '{nombre}'.") from exc

    ahora = utc_now_iso()
    try:
        _casos().insert_one(
            {
                "nombre": nombre,
                "titulo": titulo.strip() or nombre,
                "descripcion": descripcion.strip(),
                "version_vigente": 1,
                "creado": ahora,
                "actualizado": ahora,
            }
        )
    except DuplicateKeyError as exc:
        raise CasoDuplicado(f"Ya existe el caso '{nombre}'.") from exc
    logger.info("Caso del corpus creado: %s", nombre)
    return obtener(nombre)


def guardar_version(
    nombre: str,
    requisitos: str,
    version_base: int,
    nota: str = "",
    titulo: str | None = None,
    descripcion: str | None = None,
) -> dict[str, Any]:
    """Guarda un texto nuevo como version N+1; titulo y descripcion se editan en sitio."""
    caso = _documento_caso(nombre)
    requisitos = normalizar(requisitos)
    if not requisitos:
        raise ValueError("Los requisitos no pueden estar vacios.")

    ultima = _ultima_version(nombre)
    vigente = ultima["version"] if ultima else 0
    if version_base != vigente:
        raise ConflictoDeVersion(nombre, version_base, vigente)

    cambios: dict[str, Any] = {}
    if titulo is not None and titulo.strip() and titulo.strip() != caso["titulo"]:
        cambios["titulo"] = titulo.strip()
    if descripcion is not None and descripcion.strip() != caso.get("descripcion", ""):
        cambios["descripcion"] = descripcion.strip()

    if ultima is None or ultima["hash"] != calcular_hash(requisitos):
        try:
            _insertar_version(nombre, vigente + 1, requisitos, nota)
        except DuplicateKeyError as exc:
            raise ConflictoDeVersion(nombre, version_base, vigente + 1) from exc
        cambios["version_vigente"] = vigente + 1
        logger.info("Caso %s: version %d guardada", nombre, vigente + 1)

    if cambios:
        cambios["actualizado"] = utc_now_iso()
        _casos().update_one({"nombre": nombre}, {"$set": cambios})
    return obtener(nombre)


def eliminar(nombre: str) -> None:
    """Borra un caso y todas sus versiones.

    Las ejecuciones pasadas no pierden nada: `runs.nl_requirements` guarda el texto
    exacto con el que corrieron. Se borra primero el caso para que, si el proceso
    se interrumpe, no quede un caso visible sin versiones.

    Raises:
        CasoInexistente: si el caso no existe.
    """
    _documento_caso(nombre)
    _casos().delete_one({"nombre": nombre})
    _versiones().delete_many({"caso": nombre})
    logger.info("Caso del corpus eliminado: %s", nombre)


def sembrar(
    directorio: Path = DIRECTORIO_CASOS, actualizar: bool = False
) -> tuple[list[str], list[str]]:
    """Carga en Atlas los casos de `corpus/casos/` que falten."""
    insertados, actualizados = [], []
    for caso in leer_semilla(directorio):
        if _casos().find_one({"nombre": caso.nombre}) is None:
            crear(
                caso.nombre,
                caso.titulo,
                caso.requisitos,
                caso.descripcion,
                "Semilla del corpus",
            )
            insertados.append(caso.nombre)
            continue
        if not actualizar:
            continue
        vigente = obtener(caso.nombre)
        if normalizar(vigente["requisitos"]) == caso.requisitos:
            continue
        guardar_version(
            caso.nombre,
            caso.requisitos,
            vigente["version"],
            nota="Texto desde corpus/casos",
        )
        actualizados.append(caso.nombre)
    return insertados, actualizados
