"""Pruebas del frontend generado (ADR-021, R1-F6): modelo, archivos y demostracion."""

from __future__ import annotations

import json
from typing import Any

from schemas.layers.code import CodeArtifact, contexto_code
from services.despliegue import _orden_topologico, sql_de_ejemplo
from services.m2t_service import render_esqueleto
from services.modelo_frontend import construir_modelo
from tests.fixtures.artefactos import code_valido, pim_valido, psm_valido
from tests.test_cim_schema import cim_valido


def _operacion(modelo: dict[str, Any], nombre: str) -> dict[str, Any]:
    return next(o for e in modelo["entidades"] for o in e["operaciones"] if o["nombre"] == nombre)


# --------------------------------------------------------------------------
# modelo.json
# --------------------------------------------------------------------------


def test_el_titulo_es_el_dominio_del_cim() -> None:
    assert construir_modelo(psm_valido(), pim_valido(), cim_valido())["titulo"] == "Facturacion para tienda minorista"
    # Sin CIM, la primera frase del resumen del PIM.
    assert construir_modelo(psm_valido(), pim_valido())["titulo"]


def test_una_operacion_por_ruta_del_psm_agrupada_por_entidad() -> None:
    modelo = construir_modelo(psm_valido(), pim_valido())
    rutas = {(o["metodo"], o["ruta"]) for e in modelo["entidades"] for o in e["operaciones"]}
    assert rutas == {(r["metodo"], r["ruta"]) for r in psm_valido()["rutas"]}


def test_las_consultas_envian_por_query_y_las_altas_en_el_cuerpo() -> None:
    modelo = construir_modelo(psm_valido(), pim_valido())
    assert _operacion(modelo, "summarize_daily_sales")["envio"] == "query"
    assert _operacion(modelo, "register_sale")["envio"] == "cuerpo"


def test_los_parametros_de_ruta_se_declaran() -> None:
    anulacion = _operacion(construir_modelo(psm_valido(), pim_valido()), "void_invoice")
    assert anulacion["parametros_ruta"] == ["invoice_number"]


def test_los_campos_llevan_tipo_y_obligatoriedad_del_pim() -> None:
    alta = _operacion(construir_modelo(psm_valido(), pim_valido()), "register_sale")
    campos = {c["nombre"]: c for c in alta["entrada"]}
    assert campos["product_lines"]["tipo"] == "lista"
    assert campos["customer_id"]["obligatorio"] is False
    assert campos["customer_id"]["tipo"] == "entero"
    # La salida se muestra, no se pide.
    assert all(not c["obligatorio"] for c in alta["salida"])


def test_una_lista_de_una_entidad_trae_los_campos_del_elemento() -> None:
    alta = _operacion(construir_modelo(psm_valido(), pim_valido()), "register_sale")
    lineas = next(c for c in alta["entrada"] if c["nombre"] == "product_lines")
    assert lineas["elementos"], "las filas de la lista deben tener campos"


# --------------------------------------------------------------------------
# Archivos del proyecto
# --------------------------------------------------------------------------


def test_el_proyecto_incluye_la_app_y_su_modelo() -> None:
    archivos = render_esqueleto(psm_valido(), pim_valido(), cim=cim_valido())
    assert {"frontend/index.html", "frontend/assets/app.js", "frontend/modelo.json"} <= set(archivos)
    assert 'id="raiz"' in archivos["frontend/index.html"]
    assert json.loads(archivos["frontend/modelo.json"])["api_base"] == "/api"


def test_el_micro_qa_acepta_los_archivos_del_frontend() -> None:
    codigo = code_valido()
    assert any(a["ruta"].startswith("frontend/") for a in codigo["archivos"])
    assert CodeArtifact.model_validate(codigo, context=contexto_code(psm_valido(), pim_valido()))


def test_el_esquema_de_entrada_respeta_los_opcionales_del_pim() -> None:
    esquema = render_esqueleto(psm_valido(), pim_valido())["app/schemas/invoice.py"]
    assert "customer_id: int | None = None" in esquema


def test_las_consultas_del_router_leen_la_query() -> None:
    router = render_esqueleto(psm_valido(), pim_valido())["app/routers/invoice.py"]
    assert "Annotated[SummarizeDailySalesEntrada, Query()]" in router


# --------------------------------------------------------------------------
# Datos de ejemplo de la demostracion
# --------------------------------------------------------------------------


def test_las_tablas_referenciadas_se_llenan_primero() -> None:
    psm = psm_valido()
    orden = [t["nombre"] for t in _orden_topologico(psm["tablas"])]
    for tabla in psm["tablas"]:
        for fk in tabla.get("claves_foraneas", []):
            if fk["tabla_referenciada"] != tabla["nombre"]:
                assert orden.index(fk["tabla_referenciada"]) < orden.index(tabla["nombre"])


def test_los_datos_de_ejemplo_respetan_claves_y_restricciones() -> None:
    psm = psm_valido()
    sql = sql_de_ejemplo(psm, filas=2)
    assert sql.startswith("-- Datos de ejemplo")
    # Las claves generadas por la base no se insertan.
    assert "INSERT INTO invoices (id," not in sql
    # Una clave foranea se toma de la tabla referenciada.
    if any(t.get("claves_foraneas") for t in psm["tablas"]):
        assert "(SELECT" in sql


def test_un_check_in_se_respeta() -> None:
    psm = psm_valido()
    tabla = psm["tablas"][0]
    tabla["restricciones"].append(
        {"nombre": "ck_estado", "tipo": "verificacion", "expresion": "status IN ('emitida', 'anulada')", "origen_cim": None}
    )
    sql = sql_de_ejemplo(psm, filas=2)
    assert "'emitida'" in sql and "'anulada'" in sql
