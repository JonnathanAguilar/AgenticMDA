"""Aplicación FastAPI de la tienda Reina del Cisne."""

import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import DataError, IntegrityError, OperationalError

from .database import Base, SessionLocal, engine
from .models import Counter  # noqa: F401  (registra todas las tablas)
from .routers import auth, inventory, products, purchases, reports, sales, suppliers

DESCRIPTION = """
Backend de la tienda rural **Reina del Cisne**.

Permite administrar productos, proveedores, compras, ventas de contado,
devoluciones e inventario, y consultar la ganancia mensual y los productos
que se están agotando.

Todos los endpoints (excepto `/`, `/health`, `/auth/register` y `/auth/login`)
requieren `Authorization: Bearer <token>`.
"""


def _create_tables() -> None:
    last_error: Exception | None = None
    for _ in range(30):
        try:
            Base.metadata.create_all(bind=engine)
            return
        except OperationalError as exc:  # la base todavía no está lista
            last_error = exc
            time.sleep(2)
    raise RuntimeError("No se pudo conectar a la base de datos.") from last_error


@asynccontextmanager
async def lifespan(app: FastAPI):
    _create_tables()

    # El consecutivo de ventas empieza en 1 y no depende de datos de ejemplo.
    with SessionLocal() as db:
        if db.get(Counter, "sale") is None:
            db.add(Counter(name="sale", value=1))
            db.commit()

    yield


app = FastAPI(
    title="Reina del Cisne - API",
    description=DESCRIPTION,
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(auth.router)
app.include_router(suppliers.router)
app.include_router(products.router)
app.include_router(purchases.router)
app.include_router(sales.router)
app.include_router(inventory.router)
app.include_router(reports.router)


@app.exception_handler(IntegrityError)
async def integrity_error_handler(request, exc: IntegrityError) -> JSONResponse:
    return JSONResponse(
        status_code=409,
        content={
            "detail": "La operación entra en conflicto con datos existentes. Revise los valores enviados."
        },
    )


@app.exception_handler(DataError)
async def data_error_handler(request, exc: DataError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "detail": "Alguno de los valores enviados excede el tamaño permitido. Revise precios y cantidades."
        },
    )


@app.get("/", tags=["Sistema"], summary="Información de la API")
def root() -> dict:
    return {
        "app": "Reina del Cisne",
        "version": "1.0.0",
        "docs": "/docs",
        "openapi": "/openapi.json",
    }


@app.get("/health", tags=["Sistema"], summary="Estado del servicio")
def health() -> dict:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception as exc:  # pragma: no cover - solo si la base no responde
        raise HTTPException(status_code=503, detail="La base de datos no está disponible.") from exc
    return {"status": "ok"}
