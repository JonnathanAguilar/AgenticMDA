"""Piezas comunes del OE4: rutas, Docker Compose y costo."""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

RAIZ_REPO = Path(__file__).resolve().parents[2]
PIPELINE = RAIZ_REPO / "mda_pipeline"
OE4 = Path(__file__).resolve().parent
RESULTADOS = OE4 / "resultados"
CASOS = PIPELINE / "corpus" / "casos"
# El caso de estudio del OE4 no es parte del corpus: vive aqui, con su fuente.
CASOS_OE4 = OE4 / "caso"


def carpeta_caso(caso: str) -> Path:
    """La carpeta del caso: primero la del OE4 y, si no existe, la del corpus."""
    propia = CASOS_OE4 / caso
    return propia if propia.is_dir() else CASOS / caso

for ruta in (PIPELINE, RAIZ_REPO / "evaluacion" / "herramientas"):
    if str(ruta) not in sys.path:
        sys.path.insert(0, str(ruta))

# La configuracion lee `.env` relativo al directorio de trabajo; aqui se carga el del
# pipeline para poder correr los scripts desde cualquier carpeta.
from dotenv import load_dotenv  # noqa: E402

load_dotenv(PIPELINE / ".env", override=False)


def ahora_utc() -> datetime:
    return datetime.now(timezone.utc)


def guardar_json(ruta: Path, datos: Any) -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return ruta


def costo(modelo: str, tokens: dict[str, int], momento: datetime) -> float | None:
    """USD de un registro de tokens con la tarifa del instante (pico o no, en DeepSeek)."""
    from benchmarks.modelos import costo_o_nada

    return costo_o_nada(modelo, tokens, momento=momento)


def sumar_tokens(a: dict[str, int], b: dict[str, int]) -> dict[str, int]:
    return {k: int(a.get(k, 0)) + int(b.get(k, 0)) for k in set(a) | set(b)}


# --------------------------------------------------------------------------
# Docker Compose
# --------------------------------------------------------------------------


def puerto_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _compose(carpeta: Path, proyecto: str, *args: str, puerto: int | None = None,
             timeout: int = 900) -> subprocess.CompletedProcess:
    import os

    entorno = {**os.environ}
    if puerto is not None:
        entorno["PUERTO_API"] = str(puerto)
    return subprocess.run(
        ["docker", "compose", "-p", proyecto, *args], cwd=carpeta, env=entorno,
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
    )


def levantar(carpeta: Path, proyecto: str, servicios: list[str] | None = None,
             espera_s: int = 180) -> dict[str, Any]:
    """Construye y levanta el proyecto; espera a que publique /openapi.json."""
    puerto = puerto_libre()
    construir = _compose(carpeta, proyecto, "build", *(servicios or []), puerto=puerto)
    if construir.returncode != 0:
        return {"arranca": False, "url": None, "etapa": "construccion",
                "log": (construir.stdout + construir.stderr)[-6000:]}
    subir = _compose(carpeta, proyecto, "up", "-d", *(servicios or []), puerto=puerto, timeout=300)
    if subir.returncode != 0:
        return {"arranca": False, "url": None, "etapa": "arranque",
                "log": (subir.stdout + subir.stderr)[-6000:]}
    url = f"http://127.0.0.1:{puerto}"
    limite = time.monotonic() + espera_s
    while time.monotonic() < limite:
        try:
            r = httpx.get(f"{url}/openapi.json", timeout=3)
            if r.status_code == 200:
                return {"arranca": True, "url": url, "etapa": None, "log": None}
        except httpx.HTTPError:
            pass
        time.sleep(2)
    logs = _compose(carpeta, proyecto, "logs", "--no-color", "--tail", "120", puerto=puerto, timeout=60)
    return {"arranca": False, "url": None, "etapa": "espera",
            "log": (logs.stdout + logs.stderr)[-6000:]}


def bajar(carpeta: Path, proyecto: str) -> None:
    _compose(carpeta, proyecto, "down", "-v", "--remove-orphans", timeout=300)


def escribir_proyecto(archivos: list[dict[str, str]], carpeta: Path) -> Path:
    """Escribe los archivos dentro de la carpeta; rechaza rutas que salgan de ella."""
    carpeta.mkdir(parents=True, exist_ok=True)
    base = carpeta.resolve()
    for archivo in archivos:
        destino = (carpeta / archivo["ruta"]).resolve()
        if base not in destino.parents and destino != base:
            raise ValueError(f"Ruta fuera del proyecto: {archivo['ruta']}")
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(archivo["contenido"], encoding="utf-8", newline="\n")
    return carpeta
