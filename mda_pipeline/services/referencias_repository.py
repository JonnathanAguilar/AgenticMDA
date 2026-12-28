"""Referencias congeladas de la evaluacion empirica (Fase 8b).

Una referencia es la cadena requisitos -> CIM -> PIM -> PSM -> CODE de un caso, revisada por una
persona y congelada con su hash. Es el patron de oro del OE3.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from agents.base import validate_candidate
from schemas.layers.cim import CIMArtifact
from schemas.layers.code import CodeArtifact, contexto_code
from schemas.layers.pim import PIMArtifact, contexto_pim
from schemas.layers.psm import (
    EstiloArquitectonico,
    PilaTecnologica,
    PSMArtifact,
    contexto_psm,
)
from schemas.state import utc_now_iso

RAIZ = Path(__file__).resolve().parent.parent / "benchmarks" / "referencias"
SINONIMOS = Path(__file__).resolve().parent.parent / "benchmarks" / "sinonimos.json"

CAPAS = ("CIM", "PIM", "PSM", "CODE")
ANTERIOR = {"PIM": ("CIM",), "PSM": ("PIM",), "CODE": ("PSM", "PIM")}
MANIFIESTO = "MANIFIESTO.json"
REQUISITOS = "requisitos.txt"

ESQUEMAS = {"CIM": CIMArtifact, "PIM": PIMArtifact, "PSM": PSMArtifact, "CODE": CodeArtifact}


class ReferenciaInexistente(LookupError):
    """No hay referencia para ese caso y version."""


class CapaInvalida(ValueError):
    """El artefacto no pasa el Micro-QA de su capa; el mensaje es su retroalimentacion."""


class FaltaLaCapaAnterior(ValueError):
    """No se puede validar una capa sin la referencia de la que depende."""


# --------------------------------------------------------------------------
# Rutas y lectura
# --------------------------------------------------------------------------


def directorio(caso: str, version: str, raiz: Path | None = None) -> Path:
    return (raiz or RAIZ) / caso / version


def huella(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def _leer_json(ruta: Path) -> dict[str, Any] | None:
    if not ruta.is_file():
        return None
    return json.loads(ruta.read_text(encoding="utf-8"))


def leer_capa(caso: str, version: str, capa: str, raiz: Path | None = None) -> dict[str, Any] | None:
    return _leer_json(directorio(caso, version, raiz) / f"{capa.lower()}.json")


def leer_requisitos(caso: str, version: str, raiz: Path | None = None) -> str | None:
    ruta = directorio(caso, version, raiz) / REQUISITOS
    return ruta.read_text(encoding="utf-8") if ruta.is_file() else None


def leer(caso: str, version: str, raiz: Path | None = None) -> dict[str, Any]:
    """Referencia completa: requisitos, capas, validacion de cada una y manifiesto."""
    if not directorio(caso, version, raiz).is_dir():
        raise ReferenciaInexistente(f"No hay referencias de '{caso}' en la version {version}.")

    capas = {capa: leer_capa(caso, version, capa, raiz) for capa in CAPAS}
    return {
        "caso": caso,
        "version": version,
        "requisitos": leer_requisitos(caso, version, raiz),
        "capas": capas,
        "validacion": {capa: _diagnostico(capas, capa) for capa in CAPAS},
        "manifiesto": _leer_json(directorio(caso, version, raiz) / MANIFIESTO),
        "estado": estado(caso, version, raiz),
        "sinonimos": leer_sinonimos(caso),
        "canonicos": sorted(_identificadores(caso, raiz)),
    }


def _contexto(capas: dict[str, dict[str, Any] | None], capa: str) -> dict[str, Any] | None:
    """El mismo contexto que el grafo entrega al Micro-QA, tomado de las referencias."""
    faltan = [c for c in ANTERIOR.get(capa, ()) if not capas.get(c)]
    if faltan:
        raise FaltaLaCapaAnterior(
            f"Para validar {capa} hace falta la referencia de {', '.join(faltan)}."
        )
    if capa == "PIM":
        return contexto_pim(capas["CIM"])
    if capa == "PSM":
        return contexto_psm(
            capas["PIM"], PilaTecnologica.FASTAPI_POSTGRESQL, EstiloArquitectonico.POR_CAPAS
        )
    if capa == "CODE":
        return contexto_code(capas["PSM"], capas["PIM"])
    return None


def _diagnostico(capas: dict[str, dict[str, Any] | None], capa: str) -> dict[str, Any]:
    """Estado de una capa: ausente, valida o rechazada, con el motivo del rechazo."""
    artefacto = capas.get(capa)
    if artefacto is None:
        return {"presente": False, "valida": False, "error": None}
    try:
        contexto = _contexto(capas, capa)
    except FaltaLaCapaAnterior as exc:
        return {"presente": True, "valida": False, "error": str(exc)}
    _, error = validate_candidate(ESQUEMAS[capa], artefacto, contexto)
    return {"presente": True, "valida": error is None, "error": error}


def estado(caso: str, version: str, raiz: Path | None = None) -> str:
    """`congelada`, `borrador` (todo valida, sin congelar) o `incompleta`.

    Editar una capa congelada la vuelve `borrador`.
    """
    capas = {capa: leer_capa(caso, version, capa, raiz) for capa in CAPAS}
    if any(not _diagnostico(capas, capa)["valida"] for capa in CAPAS):
        return "incompleta"
    manifiesto = _leer_json(directorio(caso, version, raiz) / MANIFIESTO)
    if manifiesto and manifiesto.get("archivos") == _hashes(caso, version, raiz):
        return "congelada"
    return "borrador"


def listar(raiz: Path | None = None) -> list[dict[str, Any]]:
    """Un resumen por caso y version, ordenado, para la pantalla de revision."""
    base = raiz or RAIZ
    if not base.is_dir():
        return []
    resumenes = []
    for directorio_caso in sorted(p for p in base.iterdir() if p.is_dir()):
        for directorio_version in sorted(p for p in directorio_caso.iterdir() if p.is_dir()):
            caso, version = directorio_caso.name, directorio_version.name
            capas = {capa: leer_capa(caso, version, capa, raiz) for capa in CAPAS}
            resumenes.append(
                {
                    "caso": caso,
                    "version": version,
                    "estado": estado(caso, version, raiz),
                    "capas_validas": [c for c in CAPAS if _diagnostico(capas, c)["valida"]],
                }
            )
    return resumenes


# --------------------------------------------------------------------------
# Escritura
# --------------------------------------------------------------------------


def guardar_capa(
    caso: str,
    version: str,
    capa: str,
    artefacto: dict[str, Any],
    raiz: Path | None = None,
) -> dict[str, Any]:
    """Valida y guarda una capa de la referencia, conservando el JSON recibido (incluidas las anotaciones que el esquema no declara)."""
    if capa not in CAPAS:
        raise ValueError(f"Capa desconocida: {capa}. Validas: {CAPAS}.")

    capas = {c: leer_capa(caso, version, c, raiz) for c in CAPAS}
    capas[capa] = artefacto
    contexto = _contexto(capas, capa)
    _, error = validate_candidate(ESQUEMAS[capa], artefacto, contexto)
    if error:
        raise CapaInvalida(error)

    destino = directorio(caso, version, raiz)
    destino.mkdir(parents=True, exist_ok=True)
    (destino / f"{capa.lower()}.json").write_text(
        json.dumps(artefacto, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return _diagnostico(capas, capa)


def guardar_requisitos(
    caso: str, version: str, requisitos: str, raiz: Path | None = None
) -> str:
    """Escribe el texto del corpus con el que se redacto la referencia."""
    destino = directorio(caso, version, raiz)
    destino.mkdir(parents=True, exist_ok=True)
    (destino / REQUISITOS).write_text(requisitos, encoding="utf-8")
    return huella(requisitos)


def _hashes(caso: str, version: str, raiz: Path | None = None) -> dict[str, str]:
    base = directorio(caso, version, raiz)
    archivos = [REQUISITOS, *(f"{c.lower()}.json" for c in CAPAS)]
    return {
        nombre: huella((base / nombre).read_text(encoding="utf-8"))
        for nombre in archivos
        if (base / nombre).is_file()
    }


def congelar(
    caso: str,
    version: str,
    redactor: str | None = None,
    corpus: dict[str, Any] | None = None,
    raiz: Path | None = None,
) -> dict[str, Any]:
    """Escribe el manifiesto con el hash de cada archivo. Falla si alguna capa falta o no valida."""
    capas = {capa: leer_capa(caso, version, capa, raiz) for capa in CAPAS}
    problemas = {
        capa: _diagnostico(capas, capa)["error"] or "ausente"
        for capa in CAPAS
        if not _diagnostico(capas, capa)["valida"]
    }
    if problemas:
        raise CapaInvalida(
            "No se puede congelar: " + "; ".join(f"{c}: {m}" for c, m in problemas.items())
        )

    manifiesto = {
        "caso": caso,
        "version": version,
        "congelada_en": utc_now_iso(),
        "redactor": redactor,
        "corpus": corpus,
        "sinonimos_version": _leer_json(SINONIMOS).get("version") if SINONIMOS.is_file() else None,
        "archivos": _hashes(caso, version, raiz),
    }
    (directorio(caso, version, raiz) / MANIFIESTO).write_text(
        json.dumps(manifiesto, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return manifiesto


# --------------------------------------------------------------------------
# Sinonimos
# --------------------------------------------------------------------------


def leer_sinonimos(caso: str, ruta: Path | None = None) -> dict[str, str]:
    datos = _leer_json(ruta or SINONIMOS) or {}
    return (datos.get("casos") or {}).get(caso, {})


def guardar_sinonimos(
    caso: str, alias: dict[str, str], ruta: Path | None = None, raiz: Path | None = None
) -> dict[str, str]:
    """Guarda los alias de un caso y sube la version de la tabla.

    Cada canonico debe existir en la referencia.
    """
    conocidos = _identificadores(caso, raiz)
    if conocidos:
        ajenos = sorted({v for v in alias.values() if v not in conocidos})
        if ajenos:
            raise ValueError(
                f"Estos canonicos no existen en las referencias de '{caso}': {ajenos}."
            )

    archivo = ruta or SINONIMOS
    datos = _leer_json(archivo) or {"version": 0, "global": {}, "casos": {}}
    datos.setdefault("casos", {})[caso] = dict(alias)
    datos["version"] = int(datos.get("version", 0)) + 1
    archivo.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return alias


def _identificadores(caso: str, raiz: Path | None = None) -> set[str]:
    """Nombres canonicos que las referencias del caso declaran, en cualquier version."""
    base = (raiz or RAIZ) / caso
    if not base.is_dir():
        return set()
    nombres: set[str] = set()
    for version in (p.name for p in base.iterdir() if p.is_dir()):
        cim = leer_capa(caso, version, "CIM", raiz) or {}
        pim = leer_capa(caso, version, "PIM", raiz) or {}
        nombres |= {t["identificador"] for t in cim.get("glosario", [])}
        nombres |= {a["identificador"] for a in cim.get("actores", [])}
        for entidad in pim.get("entidades", []):
            nombres.add(entidad["identificador"])
            nombres |= {a["nombre"] for a in entidad.get("atributos", [])}
    return nombres
