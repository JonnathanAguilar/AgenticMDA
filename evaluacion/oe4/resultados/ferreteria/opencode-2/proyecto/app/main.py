"""Aplicación FastAPI de la ferretería."""

import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.exc import OperationalError

from . import models  # noqa: F401  (registra las tablas en Base)
from .database import Base, engine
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


def _crear_tablas_con_reintentos(intentos: int = 30, espera: float = 1.0) -> None:
    ultimo_error: Exception | None = None
    for _ in range(intentos):
        try:
            Base.metadata.create_all(bind=engine)
            return
        except OperationalError as error:  # la base todavía no acepta conexiones
            ultimo_error = error
            time.sleep(espera)
    raise RuntimeError("No se pudo conectar a la base de datos.") from ultimo_error


@asynccontextmanager
async def lifespan(app: FastAPI):
    _crear_tablas_con_reintentos()
    yield


app = FastAPI(
    title="Ferretería - API de gestión",
    version="1.0.0",
    description=(
        "Backend para registrar productos, compras, ventas con factura o nota de "
        "venta, proformas, préstamos de mercadería, gastos y reportes del local. "
        "Todas las operaciones, excepto el registro inicial y el inicio de sesión, "
        "requieren el encabezado `Authorization: Bearer <token>`."
    ),
    lifespan=lifespan,
    openapi_tags=[
        {"name": "Sistema", "description": "Estado del servicio."},
        {"name": "Autenticación", "description": "Creación de la primera cuenta e inicio de sesión."},
        {"name": "Usuarios", "description": "Cuentas del dueño y sus hijos."},
        {"name": "Proveedores", "description": "Proveedores identificados solo por nombre."},
        {"name": "Productos", "description": "Catálogo, precios, stock y mínimos."},
        {"name": "Compras", "description": "Ingreso de mercadería y actualización de precios."},
        {"name": "Ventas", "description": "Facturas con IVA y notas de venta sin IVA."},
        {"name": "Proformas", "description": "Cotizaciones guardadas sin apartar inventario."},
        {"name": "Préstamos", "description": "Mercadería prestada por un amigo ferretero."},
        {"name": "Gastos", "description": "Otros gastos del local."},
        {"name": "Reportes", "description": "Cierres diarios y mensuales, stock bajo y última compra."},
    ],
)


@app.get("/", tags=["Sistema"], summary="Estado del servicio")
def estado():
    return {"servicio": "Ferretería API", "estado": "ok", "version": app.version}


app.include_router(auth.router)
app.include_router(usuarios.router)
app.include_router(proveedores.router)
app.include_router(productos.router)
app.include_router(compras.router)
app.include_router(ventas.router)
app.include_router(proformas.router)
app.include_router(prestamos.router)
app.include_router(gastos.router)
app.include_router(reportes.router)
