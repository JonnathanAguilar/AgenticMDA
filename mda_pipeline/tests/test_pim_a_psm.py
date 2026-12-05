"""Pruebas de la derivacion determinista del PSM (ADR-029, R2-F2)."""

from __future__ import annotations

import copy
from typing import Any

import pytest
from pydantic import ValidationError

from schemas.layers.pim import PIMArtifact, contexto_pim
from schemas.layers.psm import PSMArtifact, contexto_psm
from services.transformaciones.pim_a_psm import (
    extraer_marcas,
    kebab,
    naturaleza_de,
    pim_a_psm,
    pluralizar,
)
from tests.fixtures.artefactos import pim_valido
from tests.test_cim_schema import cim_valido


def _tabla(psm: dict[str, Any], nombre: str) -> dict[str, Any]:
    return next(t for t in psm["tablas"] if t["nombre"] == nombre)


def _columna(psm: dict[str, Any], tabla: str, nombre: str) -> dict[str, Any]:
    return next(c for c in _tabla(psm, tabla)["columnas"] if c["nombre"] == nombre)


# --------------------------------------------------------------------------
# Tablas
# --------------------------------------------------------------------------


def test_el_psm_derivado_cumple_su_contrato_y_es_determinista() -> None:
    psm, _ = pim_a_psm(pim_valido())
    PSMArtifact.model_validate(psm, context=contexto_psm(pim_valido()))
    assert pim_a_psm(pim_valido())[0] == psm


def test_todas_las_claves_son_serial_y_las_foraneas_enteras() -> None:
    """Regresion del error `cannot cast type smallint to uuid` (3-oct)."""
    psm, _ = pim_a_psm(pim_valido())
    for tabla in psm["tablas"]:
        primarias = [c for c in tabla["columnas"] if c["clave_primaria"]]
        foraneas = {f["columna"] for f in tabla["claves_foraneas"]}
        for columna in tabla["columnas"]:
            if columna["nombre"] in foraneas:
                assert columna["tipo_sql"] == "INTEGER"
        if not foraneas & {c["nombre"] for c in primarias}:
            assert [c["tipo_sql"] for c in primarias] == ["SERIAL"]
    assert not any(c["tipo_sql"] == "UUID" for t in psm["tablas"] for c in t["columnas"])


def test_tipos_por_defecto_y_valores_iniciales() -> None:
    psm, _ = pim_a_psm(pim_valido())
    assert _columna(psm, "invoices", "invoice_number")["tipo_sql"] == "VARCHAR"
    assert _columna(psm, "invoices", "invoice_number")["longitud"] == 255
    assert _columna(psm, "invoices", "total_amount")["precision"] == "12,2"
    assert _columna(psm, "invoices", "issue_date")["valor_por_defecto"] == {
        "clase": "funcion", "valor": "CURRENT_TIMESTAMP"
    }
    assert _columna(psm, "invoices", "status")["valor_por_defecto"] == {
        "clase": "literal", "valor": "emitida"
    }


def test_enumeracion_identificador_natural_y_uno_a_uno() -> None:
    psm, _ = pim_a_psm(pim_valido())
    restricciones = {r["nombre"]: r for r in _tabla(psm, "invoices")["restricciones"]}
    assert restricciones["ck_invoices_status_valores"]["expresion"] == "status IN ('emitida', 'anulada')"
    assert restricciones["uq_invoices_invoice_number"]["expresion"] == "invoice_number"
    # REL-01 invoice -> customer es uno_a_uno opcional: FK nulable, unica, SET NULL.
    assert restricciones["uq_invoices_customer_id"]["tipo"] == "unica"
    assert _columna(psm, "invoices", "customer_id")["nulable"] is True
    clave = _tabla(psm, "invoices")["claves_foraneas"][0]
    assert (clave["tabla_referenciada"], clave["al_borrar"]) == ("customers", "SET NULL")


def test_muchos_a_muchos_crea_una_tabla_de_union_al_final() -> None:
    psm, informe = pim_a_psm(pim_valido())
    union = psm["tablas"][-1]
    assert union["nombre"] == "invoice_products"
    assert [c["nombre"] for c in union["columnas"] if c["clave_primaria"]] == ["invoice_id", "product_id"]
    assert {f["al_borrar"] for f in union["claves_foraneas"]} == {"CASCADE"}
    assert informe.claves_de_relacion["invoice.product_id"] == "REL-02"


def test_uno_a_muchos_pone_la_clave_en_el_detalle_y_cascada_si_es_composicion() -> None:
    pim = pim_valido()
    pim["relaciones"][1]["cardinalidad"] = "uno_a_muchos"  # invoice -> product
    psm, _ = pim_a_psm(pim)
    columna = _columna(psm, "products", "invoice_id")
    clave = next(f for f in _tabla(psm, "products")["claves_foraneas"] if f["columna"] == "invoice_id")
    # OP-01 de invoice recibe una lista de product: es su detalle.
    assert columna["nulable"] is False and clave["al_borrar"] == "CASCADE"


def test_los_invariantes_simples_llegan_como_check() -> None:
    pim = pim_valido()
    pim["entidades"][1]["invariantes"] = [
        {"origen_cim": "RN-02", "texto": "La existencia no es negativa.", "ocl": "self.stock_quantity >= 0"}
    ]
    psm, _ = pim_a_psm(pim)
    assert any(r["expresion"] == "stock_quantity >= 0" for r in _tabla(psm, "products")["restricciones"])


def test_los_plurales() -> None:
    assert [pluralizar(n) for n in ("invoice", "category", "address", "day", "branch")] == [
        "invoices", "categories", "addresses", "days", "branches"
    ]
    assert kebab("void_invoice") == "void-invoice"


# --------------------------------------------------------------------------
# Rutas
# --------------------------------------------------------------------------


def test_las_rutas_salen_de_la_naturaleza_y_el_resultado() -> None:
    psm, informe = pim_a_psm(pim_valido())
    rutas = {r["origen_pim"]: r for r in psm["rutas"]}
    assert (rutas["OP-01"]["metodo"], rutas["OP-01"]["ruta"], rutas["OP-01"]["codigo_exito"]) == ("POST", "/invoices", 201)
    assert (rutas["OP-02"]["metodo"], rutas["OP-02"]["ruta"]) == ("DELETE", "/invoices/{invoice_number}")
    assert (rutas["OP-03"]["metodo"], rutas["OP-03"]["ruta"]) == ("GET", "/invoices/summarize-daily-sales")
    assert rutas["OP-03"]["esquema_salida"] == ["total_amount", "invoice_count"]
    # Un alta con resultado devuelve la fila creada completa, empezando por su identificador
    # (regresión C2b y OE4: la venta callaba su descuento).
    assert rutas["OP-01"]["esquema_salida"] == ["id", "invoice_number", "issue_date", "total_amount", "status", "customer_id"]
    assert [d["nombre"] for d in rutas["OP-03"]["campos_derivados"]] == ["invoice_count"]
    assert informe.naturalezas_inferidas == []


@pytest.mark.parametrize(
    ("nombre", "coleccion", "esperada"),
    [
        ("register_sale", False, "creacion"),
        ("list_products", True, "listado"),
        ("get_invoice", False, "consulta"),
        ("find_invoices", True, "listado"),
        ("update_price", False, "actualizacion"),
        ("delete_product", False, "eliminacion"),
        ("authorize_discount", False, "accion"),
    ],
)
def test_un_pim_anterior_infiere_la_naturaleza_del_nombre(nombre: str, coleccion: bool, esperada: str) -> None:
    naturaleza, inferida = naturaleza_de({"nombre": nombre, "salida_es_coleccion": coleccion})
    assert (naturaleza.value, inferida) == (esperada, True)


def test_sin_resultado_la_operacion_devuelve_la_entidad() -> None:
    pim = pim_valido()
    for operacion in pim["operaciones"]:
        operacion.pop("resultado")
        operacion.pop("naturaleza")
    psm, informe = pim_a_psm(pim)
    columnas = [c["nombre"] for c in _tabla(psm, "invoices")["columnas"]]
    assert all(r["esquema_salida"] == columnas for r in psm["rutas"])
    assert informe.naturalezas_inferidas == ["OP-01", "OP-02", "OP-03"]


def test_dos_operaciones_con_la_misma_ruta_se_distinguen() -> None:
    pim = pim_valido()
    extra = copy.deepcopy(pim["operaciones"][0])
    extra.update(identificador="OP-04", nombre="register_quick_sale", origen_cim="HU-01")
    pim["operaciones"].append(extra)
    psm, _ = pim_a_psm(pim)
    assert {r["ruta"] for r in psm["rutas"] if r["metodo"] == "POST"} == {
        "/invoices", "/invoices/register-quick-sale"
    }


def test_la_hexagonal_cambia_solo_la_disposicion() -> None:
    capas, _ = pim_a_psm(pim_valido())
    hexagonal, _ = pim_a_psm(pim_valido(), estilo="hexagonal")
    assert hexagonal["estilo_arquitectonico"] == "hexagonal"
    assert hexagonal["tablas"] == capas["tablas"] and hexagonal["rutas"] == capas["rutas"]


# --------------------------------------------------------------------------
# Marcas
# --------------------------------------------------------------------------


def test_las_marcas_se_aplican_y_sobreviven_a_la_derivacion() -> None:
    marcas = {
        "columnas": {
            "invoice.invoice_number": {"tipo_sql": "VARCHAR", "longitud": 20},
            "invoice.total_amount": {"precision": "14,4"},
            "customer.full_name": {"tipo_sql": "TEXT"},
        },
        "claves": {"invoice.customer_id": {"al_borrar": "RESTRICT"}},
    }
    psm, informe = pim_a_psm(pim_valido(), marcas=marcas)
    assert _columna(psm, "invoices", "invoice_number")["longitud"] == 20
    assert _columna(psm, "invoices", "total_amount")["precision"] == "14,4"
    assert _columna(psm, "customers", "full_name")["tipo_sql"] == "TEXT"
    assert _columna(psm, "customers", "full_name")["longitud"] is None
    assert _tabla(psm, "invoices")["claves_foraneas"][0]["al_borrar"] == "RESTRICT"
    assert len(informe.marcas_aplicadas) == 4
    assert psm["marcas"]["columnas"]["invoice.invoice_number"]["longitud"] == 20


def test_una_marca_que_ya_no_corresponde_queda_huerfana() -> None:
    marcas = {"columnas": {"invoice.borrado": {"longitud": 9}, "invoice.total_amount": {"tipo_sql": "TEXT"}}}
    _, informe = pim_a_psm(pim_valido(), marcas=marcas)
    assert sorted(informe.marcas_huerfanas) == ["invoice.borrado", "invoice.total_amount"]


def test_editar_un_detalle_fisico_produce_una_marca() -> None:
    generado, _ = pim_a_psm(pim_valido())
    editado = copy.deepcopy(generado)
    _columna(editado, "invoices", "invoice_number")["longitud"] = 30
    _tabla(editado, "invoices")["claves_foraneas"][0]["al_borrar"] = "RESTRICT"

    marcas, error = extraer_marcas(generado, editado)
    assert error is None
    assert marcas.columnas["invoice.invoice_number"].longitud == 30
    assert marcas.claves["invoice.customer_id"].al_borrar.value == "RESTRICT"


@pytest.mark.parametrize(
    "cambio",
    [
        lambda psm: _columna(psm, "invoices", "invoice_number").update(nombre="numero"),
        lambda psm: _columna(psm, "invoices", "status").update(nulable=True),
        lambda psm: psm["rutas"][0].update(ruta="/ventas"),
        lambda psm: psm["tablas"].pop(),
    ],
)
def test_editar_la_estructura_en_el_psm_se_rechaza(cambio) -> None:
    """Los nombres y la estructura se editan en el PIM (reunion 02)."""
    generado, _ = pim_a_psm(pim_valido())
    editado = copy.deepcopy(generado)
    cambio(editado)
    marcas, error = extraer_marcas(generado, editado)
    assert marcas is None and "PIM" in error


# --------------------------------------------------------------------------
# PIM v3
# --------------------------------------------------------------------------


def test_el_pim_v3_valida() -> None:
    PIMArtifact.model_validate(pim_valido(), context=contexto_pim(cim_valido()))


@pytest.mark.parametrize(
    ("campo", "valor", "mensaje"),
    [
        ("valor_inicial", "pagada", "valores admitidos"),
        ("nombre", "order", "reservadas"),
    ],
)
def test_el_pim_rechaza_lo_que_no_se_puede_derivar(campo: str, valor: str, mensaje: str) -> None:
    pim = pim_valido()
    atributo = next(a for a in pim["entidades"][0]["atributos"] if a["nombre"] == "status")
    atributo[campo] = valor
    with pytest.raises(ValidationError, match=mensaje):
        PIMArtifact.model_validate(pim, context=contexto_pim(cim_valido()))
