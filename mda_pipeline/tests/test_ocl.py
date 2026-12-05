"""Pruebas del subconjunto OCL del PIM (ADR-022, fase R1-F7), sin red."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from schemas.layers.pim import PIMArtifact, contexto_pim, texto_condicion
from schemas.layers.psm import PSMArtifact, contexto_psm
from services.m2t_service import puntos_de_extension, render_esqueleto
from services.ocl import ErrorOCL, analizar, contexto_de_invariante, contexto_de_operacion, errores_de
from services.ocl.sql import a_check
from services.transformaciones.pim_a_psm import checks_de_invariantes
from tests.fixtures.artefactos import cim_valido, pim_valido, psm_valido


def pim_con_ocl() -> dict[str, Any]:
    """El PIM de referencia con OCL en sus condiciones e invariantes en sus entidades."""
    pim = pim_valido()
    entidades = {e["identificador"]: e for e in pim["entidades"]}
    entidades["product"]["invariantes"] = [
        {
            "origen_cim": "RN-02",
            "texto": "La existencia nunca es negativa",
            "ocl": "self.stock_quantity >= 0 and self.unit_price > 0",
        }
    ]
    entidades["invoice"]["invariantes"] = [
        {
            "origen_cim": "RN-01",
            "texto": "El numero de factura es unico",
            "ocl": "invoice.allInstances()->isUnique(i | i.invoice_number)",
        }
    ]
    ops = {o["identificador"]: o for o in pim["operaciones"]}
    ops["OP-01"]["precondiciones"] = [
        {
            "texto": "Cada producto tiene existencia suficiente",
            "ocl": "product_lines->forAll(l | l.stock_quantity > 0)",
        }
    ]
    ops["OP-02"]["precondiciones"] = [
        {"texto": "La factura no esta anulada", "ocl": "self.status = 'emitida'"},
        {"texto": "Solo el dueno puede anular", "ocl": None},
    ]
    ops["OP-02"]["postcondiciones"] = [
        {
            "texto": "La factura queda anulada",
            "ocl": "self.status = 'anulada' and self.status@pre = 'emitida'",
        }
    ]
    return pim


def validar_pim(pim: dict[str, Any]) -> PIMArtifact:
    return PIMArtifact.model_validate(pim, context=contexto_pim(cim_valido()))


# --------------------------------------------------------------------------
# Sintaxis
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "expresion",
    [
        "self.total_amount >= 0",
        "self.status = 'emitida' implies not (self.total_amount < 0)",
        "lines->forAll(l | l.quantity * l.unit_price > 0)",
        "invoice.allInstances()->exists(i | i.number = n)",
        "self.total@pre + 1 <> result.total",
        "items->collect(i | i.price)->sum() = 10.5",
    ],
)
def test_el_subconjunto_parsea(expresion: str) -> None:
    analizar(expresion)


@pytest.mark.parametrize("expresion", ["", "self.total >=", "self..total", "a = = b", "x ->"])
def test_lo_que_no_es_ocl_no_parsea(expresion: str) -> None:
    with pytest.raises(ErrorOCL):
        analizar(expresion)


# --------------------------------------------------------------------------
# Comprobacion contra el PIM
# --------------------------------------------------------------------------


def test_un_atributo_inexistente_se_reporta_con_los_disponibles() -> None:
    error = errores_de("self.stock >= 0", contexto_de_invariante(pim_valido(), "product"))
    assert "'stock'" in error and "stock_quantity" in error


def test_un_valor_de_enumeracion_no_admitido_se_rechaza() -> None:
    error = errores_de("self.status = 'cancelada'", contexto_de_invariante(pim_valido(), "invoice"))
    assert "cancelada" in error and "emitida" in error


def test_los_roles_salen_de_las_relaciones() -> None:
    contexto = contexto_de_invariante(pim_valido(), "invoice")
    assert errores_de("self.customer.tax_id <> null", contexto) is None
    # invoice y product son muchos a muchos: el rol es una coleccion.
    assert errores_de("self.product->forAll(p | p.stock_quantity >= 0)", contexto) is None
    assert "colecciones" in errores_de("self.customer->size() > 0", contexto)


def test_result_y_pre_solo_en_postcondiciones() -> None:
    operacion = pim_valido()["operaciones"][1]
    pre = contexto_de_operacion(pim_valido(), operacion)
    post = contexto_de_operacion(pim_valido(), operacion, postcondicion=True)
    assert "result" in errores_de("result.total >= 0", pre)
    assert "@pre" in errores_de("self.status@pre = 'emitida'", pre)
    assert errores_de("self.status@pre = 'emitida' and result.total >= 0", post) is None


def test_las_entradas_son_variables_y_los_iteradores_toman_el_tipo_del_elemento() -> None:
    operacion = pim_valido()["operaciones"][0]  # product_lines: lista de product
    contexto = contexto_de_operacion(pim_valido(), operacion)
    assert errores_de("product_lines->forAll(l | l.unit_price > 0)", contexto) is None
    assert "'precio'" in errores_de("product_lines->forAll(l | l.precio > 0)", contexto)
    assert "escalar" in errores_de("customer_id.name = 1", contexto)


# --------------------------------------------------------------------------
# En el Micro-QA del PIM
# --------------------------------------------------------------------------


def test_un_pim_con_ocl_valido_pasa_y_los_textos_sueltos_siguen_admitidos() -> None:
    validar_pim(pim_con_ocl())
    plano = validar_pim(pim_valido())
    assert plano.operaciones[0].precondiciones[0].ocl is None


def test_el_micro_qa_reporta_todas_las_expresiones_invalidas() -> None:
    pim = pim_con_ocl()
    pim["entidades"][1]["invariantes"][0]["ocl"] = "self.stock >= 0"
    pim["operaciones"][1]["precondiciones"][0]["ocl"] = "self.status = 'cancelada'"
    with pytest.raises(ValidationError) as error:
        validar_pim(pim)
    mensaje = str(error.value)
    assert "invariante 1 de 'product'" in mensaje and "precondicion 1 de OP-02" in mensaje


def test_una_invariante_con_pre_no_se_manda_a_ocl_null() -> None:
    """Regresión C3, complejo c2: el mensaje pedía 'ocl' null, que una invariante no admite."""
    pim = pim_con_ocl()
    pim["entidades"][1]["invariantes"][0]["ocl"] = "self.name = self.name@pre"
    with pytest.raises(ValidationError) as error:
        validar_pim(pim)
    mensaje = str(error.value)
    assert "Una invariante, en cambio, siempre lleva OCL" in mensaje
    assert "precondicion de la operacion" in mensaje


def test_una_invariante_debe_trazar_a_una_regla_existente() -> None:
    pim = pim_con_ocl()
    pim["entidades"][1]["invariantes"][0]["origen_cim"] = "RN-09"
    with pytest.raises(ValidationError, match="RN-09"):
        validar_pim(pim)


# --------------------------------------------------------------------------
# Aguas abajo: CHECK en el PSM y contratos del codigo
# --------------------------------------------------------------------------


def test_traduccion_a_check() -> None:
    columnas = {"stock_quantity", "status", "total"}
    assert a_check("self.stock_quantity >= 0", columnas) == "stock_quantity >= 0"
    assert (
        a_check("self.status = 'emitida' or self.status = 'anulada'", columnas)
        == "(status = 'emitida' OR status = 'anulada')"
    )
    assert a_check("self.total <> null", columnas) == "total IS NOT NULL"
    assert a_check("self.status = 'x' implies self.total > 0", columnas) == "(NOT status = 'x' OR total > 0)"
    # No traducibles: navegan, recorren colecciones o nombran columnas ausentes.
    assert a_check("self.customer.tax_id <> null", columnas) is None
    assert a_check("invoice.allInstances()->isUnique(i | i.number)", columnas) is None
    assert a_check("self.precio > 0", columnas) is None
    # Ni aritmetica: sobre NUMERIC redondeado rechazaria filas correctas por un centavo.
    assert a_check("self.total = self.stock_quantity * 2", columnas) is None


def test_dos_invariantes_de_la_misma_regla_dan_dos_check_sin_duplicar_los_escritos() -> None:
    pim = validar_pim(pim_con_ocl()).model_dump(mode="json")
    pim["entidades"][1]["invariantes"] = [
        {"origen_cim": "RN-02", "texto": "Existencia no negativa", "ocl": "self.stock_quantity >= 0"},
        {"origen_cim": "RN-02", "texto": "Existencia acotada", "ocl": "self.stock_quantity <= 100000"},
        {"origen_cim": "RN-02", "texto": "Igual, con parentesis", "ocl": "(self.stock_quantity >= 0)"},
    ]
    # Los CHECK los agrega la transformacion (M1, D8); el validador comprueba que esten.
    datos = psm_valido()
    checks_de_invariantes(datos["tablas"], pim)
    psm = PSMArtifact.model_validate(datos, context=contexto_psm(pim))
    productos = next(t for t in psm.tablas if t.nombre == "products")
    checks = {r.nombre: r.expresion for r in productos.restricciones}
    # La primera y la tercera ya estaban escritas por el agente (ck_stock_no_negativo).
    assert checks == {"ck_stock_no_negativo": "stock_quantity >= 0", "ck_products_rn_02": "stock_quantity <= 100000"}


def _psm_sin_check() -> dict[str, Any]:
    psm = psm_valido()
    for tabla in psm["tablas"]:
        tabla["restricciones"] = [r for r in tabla["restricciones"] if r["tipo"] != "verificacion"]
    return psm


def test_el_psm_recibe_el_check_de_una_invariante_simple() -> None:
    pim = validar_pim(pim_con_ocl()).model_dump(mode="json")
    datos = _psm_sin_check()
    checks_de_invariantes(datos["tablas"], pim)
    psm = PSMArtifact.model_validate(datos, context=contexto_psm(pim))
    productos = next(t for t in psm.tablas if t.nombre == "products")
    # unit_price no es columna de la tabla de referencia: la invariante no es traducible
    # entera y no se inventa un CHECK parcial.
    assert not [r for r in productos.restricciones if r.origen_cim == "RN-02"]

    pim["entidades"][1]["invariantes"][0]["ocl"] = "self.stock_quantity >= 0"
    # Sin el CHECK, el PSM no pasa su contrato: lo agrega la transformacion (M1, D8).
    with pytest.raises(ValidationError, match="no tienen su CHECK"):
        PSMArtifact.model_validate(_psm_sin_check(), context=contexto_psm(pim))
    datos = _psm_sin_check()
    checks_de_invariantes(datos["tablas"], pim)
    psm = PSMArtifact.model_validate(datos, context=contexto_psm(pim))
    productos = next(t for t in psm.tablas if t.nombre == "products")
    check = next(r for r in productos.restricciones if r.origen_cim == "RN-02")
    assert check.nombre == "ck_products_rn_02" and check.expresion == "stock_quantity >= 0"


def test_un_check_que_el_agente_ya_escribio_se_respeta() -> None:
    pim = validar_pim(pim_con_ocl()).model_dump(mode="json")
    pim["entidades"][1]["invariantes"][0]["ocl"] = "self.stock_quantity >= 0"
    psm = PSMArtifact.model_validate(psm_valido(), context=contexto_psm(pim))
    productos = next(t for t in psm.tablas if t.nombre == "products")
    assert [r.nombre for r in productos.restricciones if r.origen_cim == "RN-02"] == ["ck_stock_no_negativo"]


def test_el_ocl_llega_al_agente_de_codigo_y_a_los_docstrings() -> None:
    pim = validar_pim(pim_con_ocl()).model_dump(mode="json")
    psm = psm_valido()
    punto = next(p for p in puntos_de_extension(psm, pim) if p.identificador == "OP-02")
    assert punto.precondiciones[0] == "La factura no esta anulada [OCL: self.status = 'emitida']"
    assert punto.precondiciones[1] == "Solo el dueno puede anular"

    archivos = render_esqueleto(psm, pim)
    servicio = next(c for r, c in archivos.items() if r.endswith("void_invoice.py"))
    assert "[OCL: self.status = 'emitida']" in servicio


def test_texto_condicion_admite_ambas_formas() -> None:
    assert texto_condicion("texto suelto") == "texto suelto"
    assert texto_condicion({"texto": "a", "ocl": None}) == "a"
    assert texto_condicion({"texto": "a", "ocl": "self.x > 0"}) == "a [OCL: self.x > 0]"
