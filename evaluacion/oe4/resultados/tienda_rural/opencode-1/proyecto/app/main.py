"""Punto de entrada de la API de Reina del Cisne."""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import DataError, IntegrityError, OperationalError
from sqlalchemy.orm import Session

from .config import (
    APP_DESCRIPTION,
    APP_NAME,
    APP_VERSION,
    TIMEZONE_NAME,
    utcnow,
)
from .database import SessionLocal, engine, get_db
from .deps import BusinessError, get_current_user
from .models import Base, Counter
from .routers import auth, inventory, products, purchases, reports, sales, suppliers, users

logger = logging.getLogger("reina-del-cisne")


def init_db(max_attempts: int = 30, delay_seconds: float = 2.0) -> None:
    """Crea las tablas y el contador de ventas, esperando a PostgreSQL."""
    last_error: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            Base.metadata.create_all(bind=engine)
            with SessionLocal() as db:
                if db.get(Counter, "sale_number") is None:
                    db.add(Counter(name="sale_number", value=0))
                    db.commit()
            logger.info("Base de datos lista (intento %s).", attempt)
            return
        except OperationalError as exc:
            last_error = exc
            logger.warning(
                "Base de datos no disponible (intento %s/%s): %s",
                attempt,
                max_attempts,
                exc,
            )
            time.sleep(delay_seconds)
    raise RuntimeError(
        "No se pudo conectar a PostgreSQL después de varios intentos."
    ) from last_error


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    title=APP_NAME,
    version=APP_VERSION,
    description=APP_DESCRIPTION,
    openapi_url="/openapi.json",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
    openapi_tags=[
        {"name": "Sistema", "description": "Estado del servicio y documentación."},
        {"name": "Autenticación", "description": "Primera cuenta, sesión y contraseña."},
        {"name": "Usuarios", "description": "Las cinco personas de la tienda, con los mismos permisos."},
        {"name": "Proveedores", "description": "RUC de 13 dígitos o cédula de 10 dígitos y celular."},
        {"name": "Productos", "description": "Catálogo, precios, existencia, unidad, talla, color y vencimiento."},
        {"name": "Compras", "description": "Compras al por mayor que aumentan la existencia."},
        {"name": "Inventario", "description": "Inventario inicial, daños, vencimientos y movimientos."},
        {"name": "Ventas", "description": "Ventas en efectivo, sin fiado y sin descuentos."},
        {"name": "Devoluciones", "description": "Devoluciones totales o parciales de una venta."},
        {"name": "Reportes", "description": "Ganancia mensual, productos vendidos y productos por agotarse."},
    ],
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(BusinessError)
async def business_error_handler(_, exc: BusinessError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(IntegrityError)
async def integrity_error_handler(_, exc: IntegrityError) -> JSONResponse:
    logger.warning("Conflicto de integridad: %s", exc)
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT,
        content={
            "detail": (
                "No se pudo completar la operación porque entra en conflicto con "
                "datos existentes."
            )
        },
    )


@app.exception_handler(DataError)
async def data_error_handler(_, exc: DataError) -> JSONResponse:
    logger.warning("Valor fuera de rango: %s", exc)
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "detail": (
                "Los valores numéricos están fuera del rango permitido. "
                "Revise precios y cantidades."
            )
        },
    )


@app.get("/", tags=["Sistema"], summary="Información de la API")
def root() -> dict[str, str]:
    return {
        "name": APP_NAME,
        "version": APP_VERSION,
        "status": "ok",
        "docs": "/docs",
        "openapi": "/openapi.json",
        "timezone": TIMEZONE_NAME,
    }


@app.get("/health", tags=["Sistema"], summary="Estado del servicio")
def health(db: Session = Depends(get_db)) -> dict[str, str]:
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:  # pragma: no cover - depende de la infraestructura
        logger.error("Fallo de base de datos en /health: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="La base de datos no está disponible.",
        ) from exc
    return {"status": "ok", "database": "ok", "time": utcnow().isoformat()}


app.include_router(auth.router)
app.include_router(users.router)

protected_routers = (
    suppliers.router,
    products.router,
    purchases.router,
    inventory.router,
    sales.router,
    sales.returns_router,
    reports.router,
)
for router in protected_routers:
    app.include_router(router, dependencies=[Depends(get_current_user)])
