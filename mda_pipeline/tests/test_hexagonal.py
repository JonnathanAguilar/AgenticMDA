"""Pruebas de la arquitectura hexagonal generada (ADR-020, fase R1-F4)."""

from __future__ import annotations

import ast
import copy
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from agents.code_agent import _clases
from schemas.layers.code import CodeArtifact, contexto_code
from services.disposicion import HEXAGONAL, disposicion_de
from services.m2t_filtros import firma_operacion
from services.m2t_service import escribir_en_disco, puntos_de_extension, render_esqueleto
from tests.fixtures.artefactos import (
    code_hexagonal,
    code_valido,
    pim_valido,
    psm_hexagonal,
    psm_valido,
)


def _validar(codigo: dict[str, Any], psm: dict[str, Any] | None = None) -> CodeArtifact:
    return CodeArtifact.model_validate(
        codigo, context=contexto_code(psm or psm_hexagonal(), pim_valido())
    )


def _archivo(codigo: dict[str, Any], ruta: str) -> dict[str, Any]:
    return next(a for a in codigo["archivos"] if a["ruta"] == ruta)


# --------------------------------------------------------------------------
# Arbol generado
# --------------------------------------------------------------------------


def test_el_arbol_separa_dominio_aplicacion_y_adaptadores() -> None:
    rutas = set(render_esqueleto(psm_hexagonal(), pim_valido()))
    esperadas = {
        "app/domain/entities/invoice.py",
        "app/domain/ports/repositorio.py",
        "app/domain/ports/unidad_de_trabajo.py",
        "app/application/use_cases/register_sale.py",
        "app/adapters/inbound/api/invoice.py",
        "app/adapters/inbound/api/schemas/invoice.py",
        "app/adapters/outbound/persistence/models/invoice.py",
        "app/adapters/outbound/persistence/repositorio_sqlalchemy.py",
        "app/adapters/outbound/persistence/unidad_de_trabajo.py",
        "app/core/database.py",
        "app/main.py",
        "sql/schema.sql",
    }
    assert esperadas <= rutas
    # Nada de la disposicion por capas.
    assert not any(r.startswith(("app/services/", "app/routers/", "app/models/")) for r in rutas)


def test_por_capas_no_cambia() -> None:
    rutas = set(render_esqueleto(psm_valido(), pim_valido()))
    assert "app/services/register_sale.py" in rutas
    assert not any(r.startswith(("app/domain/", "app/adapters/")) for r in rutas)


def test_las_plantillas_respetan_la_regla_de_dependencia() -> None:
    """Ningun archivo del dominio o la aplicacion generado importa infraestructura."""
    for ruta, contenido in render_esqueleto(psm_hexagonal(), pim_valido()).items():
        if not ruta.startswith(HEXAGONAL.paquetes_puros) or not ruta.endswith(".py"):
            continue
        arbol = ast.parse(contenido)
        for nodo in ast.walk(arbol):
            if isinstance(nodo, ast.ImportFrom) and nodo.module:
                assert not nodo.module.startswith(HEXAGONAL.importes_prohibidos), (ruta, nodo.module)


def test_la_entidad_de_dominio_es_una_dataclass_sin_orm() -> None:
    entidad = render_esqueleto(psm_hexagonal(), pim_valido())["app/domain/entities/invoice.py"]
    assert "@dataclass(kw_only=True)" in entidad and "class Invoice:" in entidad
    assert "sqlalchemy" not in entidad
    assert "total_amount: Decimal | None = None" in entidad


def test_la_unidad_de_trabajo_tiene_un_repositorio_por_tabla() -> None:
    puerto = render_esqueleto(psm_hexagonal(), pim_valido())["app/domain/ports/unidad_de_trabajo.py"]
    for tabla in psm_valido()["tablas"]:
        assert f"    {tabla['nombre']}: Repositorio[" in puerto


def test_la_firma_recibe_la_unidad_de_trabajo() -> None:
    operacion = pim_valido()["operaciones"][1]
    assert firma_operacion(operacion, "hexagonal").startswith("def void_invoice(uow: UnidadDeTrabajo")
    assert firma_operacion(operacion).startswith("def void_invoice(session: Session")


def test_los_puntos_de_extension_apuntan_a_los_casos_de_uso() -> None:
    puntos = puntos_de_extension(psm_hexagonal(), pim_valido())
    assert all(p.archivo.startswith("app/application/use_cases/") for p in puntos)
    assert all("uow: UnidadDeTrabajo" in p.firma for p in puntos)


# --------------------------------------------------------------------------
# Micro-QA
# --------------------------------------------------------------------------


def test_un_proyecto_hexagonal_valido_supera_el_micro_qa() -> None:
    artefacto = _validar(code_hexagonal())
    assert artefacto.estilo_arquitectonico.value == "hexagonal"


def test_un_caso_de_uso_que_importa_sqlalchemy_se_rechaza() -> None:
    codigo = code_hexagonal()
    caso = _archivo(codigo, "app/application/use_cases/void_invoice.py")
    caso["contenido"] = "from sqlalchemy.orm import Session\n" + caso["contenido"]
    with pytest.raises(ValidationError, match="regla|no pueden depender de la infraestructura"):
        _validar(codigo)


def test_un_caso_de_uso_que_importa_un_adaptador_se_rechaza() -> None:
    codigo = code_hexagonal()
    caso = _archivo(codigo, "app/application/use_cases/void_invoice.py")
    caso["contenido"] = (
        "from app.adapters.outbound.persistence.models.invoice import InvoiceOrm\n" + caso["contenido"]
    )
    with pytest.raises(ValidationError, match="app.adapters"):
        _validar(codigo)


def test_una_violacion_en_un_archivo_de_plantilla_es_defecto_de_configuracion() -> None:
    codigo = code_hexagonal()
    puerto = _archivo(codigo, "app/domain/ports/repositorio.py")
    puerto["contenido"] = "import fastapi\n" + puerto["contenido"]
    with pytest.raises(ValidationError, match=r"\[DEFECTO_DE_PLANTILLA\]"):
        _validar(codigo)


def test_la_firma_con_session_se_rechaza_en_la_hexagonal() -> None:
    codigo = code_hexagonal()
    caso = _archivo(codigo, "app/application/use_cases/void_invoice.py")
    caso["contenido"] = caso["contenido"].replace(
        "def void_invoice(uow: UnidadDeTrabajo,", "def void_invoice(session,"
    )
    with pytest.raises(ValidationError, match=r"\['uow', 'invoice_number'\]"):
        _validar(codigo)


def test_falta_la_entidad_de_dominio() -> None:
    codigo = code_hexagonal()
    codigo["archivos"] = [a for a in codigo["archivos"] if a["ruta"] != "app/domain/entities/customer.py"]
    with pytest.raises(ValidationError):
        _validar(codigo)


def test_el_estilo_del_codigo_debe_ser_el_del_psm() -> None:
    with pytest.raises(ValidationError, match="PSM declara 'hexagonal'"):
        _validar(code_valido())
    with pytest.raises(ValidationError, match="PSM declara 'por_capas'"):
        _validar(code_hexagonal(), psm=psm_valido())


def test_por_capas_sigue_validando() -> None:
    assert _validar(code_valido(), psm=psm_valido())


# --------------------------------------------------------------------------
# Lo que ve el agente de codigo
# --------------------------------------------------------------------------


def test_el_agente_ve_entidades_y_repositorios_no_el_orm() -> None:
    factura = next(c for c in _clases(psm_hexagonal()) if c["tabla"] == "invoices")
    assert factura["clase"] == "Invoice" and factura["repositorio"] == "uow.invoices"
    assert factura["importable"] == "app.domain.entities.invoice"
    assert "Orm" not in str(_clases(psm_hexagonal()))


def test_la_disposicion_por_defecto_es_por_capas() -> None:
    assert disposicion_de(None).paquete_operaciones == "app.services"


# --------------------------------------------------------------------------
# El proyecto generado funciona
# --------------------------------------------------------------------------

_CLIENTE = textwrap.dedent(
    """
    import json, sys
    from datetime import date
    from fastapi.testclient import TestClient
    from app.core.database import Base, engine
    import app.adapters.outbound.persistence.models  # registra las tablas
    from app.main import app

    Base.metadata.create_all(engine)
    cliente = TestClient(app)
    # Cada linea con los campos de su contrato (C2): en esta fixture, los de 'product'.
    lineas = [{"name": "a", "unit_price": "10.50", "stock_quantity": 1}, {"name": "b", "unit_price": "4.50", "stock_quantity": 1}]
    r1 = cliente.post("/sales", json={"product_lines": lineas, "customer_id": 1})
    numero = r1.json().get("invoice_number")
    r2 = cliente.request("DELETE", f"/invoices/{numero}", json={"invoice_number": numero})
    r3 = cliente.get("/reports/daily", params={"report_date": str(date.today())})
    r4 = cliente.request("DELETE", "/invoices/NO-EXISTE", json={"invoice_number": "NO-EXISTE"})
    print(json.dumps([[r.status_code, r.json()] for r in (r1, r2, r3, r4)]))
    """
)


def test_el_proyecto_hexagonal_generado_funciona(tmp_path: Path) -> None:
    """Se levanta la API generada y se recorren sus tres casos de uso contra SQLite."""
    destino = escribir_en_disco(code_hexagonal()["archivos"], "hexagonal", tmp_path)
    (destino / "cliente.py").write_text(_CLIENTE, encoding="utf-8")
    entorno = {**os.environ, "DATABASE_URL": f"sqlite:///{(destino / 'app.db').as_posix()}"}

    salida = subprocess.run(
        [sys.executable, "cliente.py"],
        cwd=destino,
        env=entorno,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert salida.returncode == 0, salida.stderr[-3000:]
    (alta, anulacion, resumen, inexistente) = json.loads(salida.stdout.strip().splitlines()[-1])

    assert alta[0] == 201 and alta[1]["invoice_number"] == "F-000001"
    assert alta[1]["total_amount"] in ("15.00", 15.0, "15.0")
    assert anulacion == [200, {"invoice_number": "F-000001", "status": "anulada"}]
    assert resumen[0] == 200 and resumen[1]["invoice_count"] == 1
    # La precondicion incumplida del caso de uso llega como 422, no como 500.
    assert inexistente[0] == 422 and "no existe" in inexistente[1]["detail"]


def test_copiar_el_fixture_no_lo_altera() -> None:
    original = code_hexagonal()
    copia = copy.deepcopy(original)
    _archivo(copia, "app/main.py")["contenido"] = "x"
    assert _archivo(original, "app/main.py")["contenido"] != "x"
