"""API REST de la tienda Reina del Cisne."""

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError

from .database import engine
from .models import Base
from .routers import (
    auth,
    compras,
    inventario,
    mermas,
    productos,
    proveedores,
    reportes,
    usuarios,
    ventas,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("reina-del-cisne")


def _crear_tablas(max_intentos: int = 30, espera: float = 2.0) -> None:
    """Crea las tablas al arrancar, esperando a que PostgreSQL esté disponible."""
    for intento in range(1, max_intentos + 1):
        try:
            Base.metadata.create_all(bind=engine)
            logger.info("Tablas verificadas/creadas correctamente.")
            return
        except OperationalError as exc:
            logger.warning(
                "Base de datos no disponible (intento %s/%s): %s",
                intento,
                max_intentos,
                exc,
            )
            if intento == max_intentos:
                raise
            time.sleep(espera)


@asynccontextmanager
async def lifespan(app: FastAPI):
    _crear_tablas()
    yield
    engine.dispose()


app = FastAPI(
    title="Reina del Cisne - API",
    version="1.0.0",
    description=(
        "Backend de la tienda rural Reina del Cisne: abarrotes, papelería y ropa.\n\n"
        "**Uso:** cree la primera cuenta con `POST /auth/registro` (es público mientras no "
        "exista ninguna cuenta) e inicie sesión con `POST /auth/login`. Envíe el token en el "
        "encabezado `Authorization: Bearer <token>` para todas las demás operaciones.\n\n"
        "**Reglas del negocio:** no se venden productos sin existencia, no hay descuentos ni "
        "crédito, solo efectivo. Las cantidades aceptan decimales (hasta 3). La ganancia se "
        "calcula con el precio de compra que tenía el producto al venderlo. El IVA, cuando "
        "aplica, ya está incluido en el precio de venta y no se muestra aparte."
    ),
    lifespan=lifespan,
    openapi_tags=[
        {"name": "Autenticación", "description": "Primera cuenta, inicio de sesión y token."},
        {"name": "Usuarios", "description": "Cuentas del negocio; todas tienen los mismos permisos."},
        {"name": "Proveedores", "description": "Proveedores con RUC o cédula y celular."},
        {"name": "Productos", "description": "Catálogo y existencias."},
        {"name": "Compras", "description": "Compras al por mayor."},
        {"name": "Ventas", "description": "Ventas de contado y devoluciones."},
        {"name": "Mermas", "description": "Productos dañados o vencidos."},
        {"name": "Inventario", "description": "Inventario inicial y bitácora de movimientos."},
        {"name": "Reportes", "description": "Ganancia mensual, productos vendidos y por agotarse."},
    ],
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(usuarios.router)
app.include_router(proveedores.router)
app.include_router(productos.router)
app.include_router(compras.router)
app.include_router(ventas.router)
app.include_router(mermas.router)
app.include_router(inventario.router)
app.include_router(reportes.router)


@app.exception_handler(IntegrityError)
async def manejar_conflicto(request: Request, exc: IntegrityError) -> JSONResponse:
    logger.warning("Conflicto de integridad: %s", exc)
    return JSONResponse(
        status_code=409,
        content={
            "detail": (
                "La operación entra en conflicto con datos existentes. "
                "Revise si el registro está duplicado."
            )
        },
    )


@app.get("/", tags=["Sistema"], summary="Información de la API")
def raiz() -> dict[str, str]:
    return {
        "nombre": "Reina del Cisne",
        "descripcion": "API de la tienda de abarrotes, papelería y ropa.",
        "documentacion": "/docs",
        "openapi": "/openapi.json",
        "salud": "/salud",
    }


@app.get("/salud", tags=["Sistema"], summary="Estado de la API y la base de datos")
def salud() -> JSONResponse:
    try:
        with engine.connect() as conexion:
            conexion.execute(text("SELECT 1"))
    except Exception as exc:  # pragma: no cover - depende del entorno
        logger.error("Fallo de salud: %s", exc)
        return JSONResponse(
            status_code=503,
            content={"estado": "error", "detalle": "La base de datos no responde."},
        )
    return JSONResponse(
        status_code=200,
        content={"estado": "ok", "base_de_datos": "conectada"},
    )
