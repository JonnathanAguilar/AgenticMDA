"""Punto de entrada de la API de la ferretería."""
from __future__ import annotations

import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from .config import settings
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
    usuarios,
    ventas,
)

DESCRIPCION = """
Backend de una ferretería de barrio: productos, inventario, ventas al menor
(facturas con IVA y notas de venta sin IVA), facturación electrónica,
proformas, compras, préstamos entre ferreterías, gastos del local e informes.

### Cómo empezar
1. `POST /auth/registro` crea la primera cuenta (solo funciona con la base vacía).
2. `POST /auth/login` devuelve un token.
3. Envíe el token en `Authorization: Bearer <token>` en todas las demás peticiones.

El descuento permitido es únicamente 0 %, 2 % o 3 % y se calcula antes del IVA.
"""


def _esperar_base_de_datos(intentos: int = 60, espera_segundos: float = 1.0) -> None:
    ultimo_error: Exception | None = None
    for intento in range(intentos):
        try:
            with engine.connect() as conexion:
                conexion.execute(text("SELECT 1"))
            return
        except OperationalError as error:  # La base todavía no está lista.
            ultimo_error = error
            if intento == intentos - 1:
                raise
            time.sleep(espera_segundos)
    if ultimo_error is not None:  # pragma: no cover
        raise ultimo_error


@asynccontextmanager
async def lifespan(_: FastAPI):
    _esperar_base_de_datos()
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(
    title="API Ferretería",
    version="1.0.0",
    description=DESCRIPCION,
    lifespan=lifespan,
    openapi_url="/openapi.json",
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(IntegrityError)
async def error_integridad(_request, _exc: IntegrityError) -> JSONResponse:
    return JSONResponse(
        status_code=409,
        content={
            "detail": "La operación entra en conflicto con datos existentes. Revise duplicados o referencias."
        },
    )


app.include_router(auth.router)
app.include_router(usuarios.router)
app.include_router(proveedores.router)
app.include_router(productos.router)
app.include_router(ventas.router)
app.include_router(proformas.router)
app.include_router(compras.router)
app.include_router(prestamos.router)
app.include_router(gastos.router)
app.include_router(reportes.router)


@app.get("/", tags=["Sistema"], summary="Información de la API")
def raiz() -> dict[str, str]:
    return {
        "nombre": "API Ferretería",
        "estado": "ok",
        "documentacion": "/docs",
        "openapi": "/openapi.json",
    }


@app.get("/salud", tags=["Sistema"], summary="Verificar estado del servicio")
def salud(db: Session = Depends(get_db)) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"estado": "ok"}


@app.get("/health", tags=["Sistema"], summary="Verificar estado del servicio (alias)")
def health(db: Session = Depends(get_db)) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"estado": "ok"}
