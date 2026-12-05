"""Aplicación FastAPI de la ferretería."""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import DataError, IntegrityError, OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session

from . import models  # noqa: F401  (registra las tablas en Base.metadata)
from .config import ajustes
from .database import Base, engine, get_db
from .routers import (
    auth,
    compras,
    gastos,
    prestamos,
    productos,
    proformas,
    proveedores,
    reportes,
    ventas,
)

logger = logging.getLogger("ferreteria")
logging.basicConfig(level=logging.INFO)


def crear_tablas(intentos: int = 20, espera_segundos: float = 1.5) -> None:
    """Crea las tablas al arrancar, esperando a que PostgreSQL esté listo."""
    ultimo_error: Exception | None = None
    for numero in range(1, intentos + 1):
        try:
            Base.metadata.create_all(bind=engine)
            logger.info("Tablas verificadas/creadas correctamente.")
            return
        except OperationalError as exc:
            ultimo_error = exc
            logger.warning(
                "Base de datos no disponible (intento %s/%s). Reintentando...",
                numero,
                intentos,
            )
            time.sleep(espera_segundos)
    if ultimo_error is not None:
        raise ultimo_error
    raise RuntimeError("No se pudieron crear las tablas.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    crear_tablas()
    if ajustes.secreto_es_generico:
        logger.warning(
            "SECRET_KEY tiene el valor de desarrollo. Cámbialo antes de usar el "
            "sistema en producción."
        )
    yield


app = FastAPI(
    title="Ferretería - API de gestión",
    version="1.0.0",
    description=(
        "Backend para la ferretería: productos con IVA del 0 %, 5 % y 15 %, "
        "control de inventario y stock mínimo, compras, ventas al menor con "
        "factura o nota de venta, descuentos del 2 % o 3 %, proformas, "
        "préstamos de mercadería, gastos e informes diarios y mensuales.\n\n"
        "**Cómo empezar:** si la base está vacía, crea la primera cuenta con "
        "`POST /auth/registro-inicial`. Luego inicia sesión con "
        "`POST /auth/login` y envía el token en el encabezado "
        "`Authorization: Bearer <token>`."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(IntegrityError)
async def manejar_integridad(request, exc: IntegrityError):
    logger.warning("Conflicto de integridad: %s", exc)
    return JSONResponse(
        status_code=409,
        content={
            "detail": (
                "La operación entra en conflicto con datos ya registrados. "
                "Revisa los datos e inténtalo nuevamente."
            )
        },
    )


@app.exception_handler(DataError)
async def manejar_datos_invalidos(request, exc: DataError):
    logger.warning("Dato fuera de rango: %s", exc)
    return JSONResponse(
        status_code=422,
        content={
            "detail": (
                "Alguno de los valores enviados excede el rango permitido o "
                "tiene un formato inválido."
            )
        },
    )


app.include_router(auth.router)
app.include_router(productos.router)
app.include_router(proveedores.router)
app.include_router(compras.router)
app.include_router(ventas.router)
app.include_router(proformas.router)
app.include_router(prestamos.router)
app.include_router(gastos.router)
app.include_router(reportes.router)


@app.get("/", tags=["Sistema"], summary="Información básica de la API")
def raiz() -> dict:
    return {
        "aplicacion": "Ferretería - API de gestión",
        "version": "1.0.0",
        "documentacion": "/docs",
        "openapi": "/openapi.json",
        "salud": "/health",
        "primer_paso": (
            "Si no existe ninguna cuenta, usa POST /auth/registro-inicial. "
            "Después inicia sesión con POST /auth/login."
        ),
    }


@app.get("/health", tags=["Sistema"], summary="Estado de la API y la base de datos")
def salud(db: Session = Depends(get_db)) -> dict:
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        raise HTTPException(
            status_code=503, detail="La base de datos no está disponible."
        )
    return {"estado": "ok"}
