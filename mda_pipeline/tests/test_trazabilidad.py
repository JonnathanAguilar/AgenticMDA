"""Pruebas de la traza de los rechazos de regla al PIM (C1, falla F02)."""

from __future__ import annotations

from typing import Any

import pytest

from services.trazabilidad import normalizar, trazar_rechazo


def _pim() -> dict[str, Any]:
    return {
        "entidades": [
            {
                "identificador": "product",
                "identificador_natural": ["code"],
                "invariantes": [
                    {"origen_cim": "RN-03", "texto": "La existencia nunca es negativa.", "ocl": "self.stock >= 0"},
                ],
            },
            {"identificador": "sale", "identificador_natural": [], "invariantes": []},
        ],
        "operaciones": [
            {
                "identificador": "OP-05",
                "precondiciones": [
                    {"texto": "La cantidad vendida no puede superar la existencia disponible.", "ocl": None},
                    "El producto está activo.",  # condicion anterior a OCL: texto suelto
                ],
            },
        ],
    }


def _psm() -> dict[str, Any]:
    return {
        "tablas": [
            {
                "nombre": "products",
                "origen_pim": "product",
                "restricciones": [
                    {"nombre": "uq_products_code", "tipo": "unica", "expresion": "code"},
                    {"nombre": "uq_products_category_id", "tipo": "unica", "expresion": "category_id"},
                ],
            }
        ]
    }


def _rechazo(detalle: str, **extra: Any) -> dict[str, Any]:
    return {"detail": detalle, "tipo": "regla_negocio", **extra}


def test_la_regla_del_check_traza_a_la_invariante() -> None:
    """El manejador de IntegrityError cita la regla del nombre `ck_<tabla>_rn_03`."""
    contenido = _rechazo("Los datos incumplen la restriccion 'ck_products_rn_03'.", regla="RN-03")
    assert trazar_rechazo(contenido, "OP-05", _pim()) == "RN-03, invariante de product"


def test_la_regla_sin_ceros_a_la_izquierda_tambien_se_reconoce() -> None:
    assert trazar_rechazo(_rechazo("x", regla="RN-3"), "OP-05", _pim()) == "RN-03, invariante de product"


def test_una_regla_que_el_pim_no_declara_no_traza() -> None:
    assert trazar_rechazo(_rechazo("x", regla="RN-99"), "OP-05", _pim()) is None


def test_el_texto_de_la_precondicion_traza_a_la_operacion() -> None:
    texto = "La cantidad vendida no puede superar la existencia disponible."
    assert trazar_rechazo(_rechazo(texto), "OP-05", _pim()) == "OP-05, precondicion 1"


@pytest.mark.parametrize(
    "detalle",
    [
        "la cantidad vendida no puede superar la existencia disponible",  # sin mayusculas ni punto
        "La cantidad vendida no puede superar la existencia disponible: quedan 3.",  # con contexto
        "El producto esta activo",  # sin tilde, condicion de texto suelto
    ],
)
def test_la_comparacion_tolera_puntuacion_tildes_y_contexto(detalle: str) -> None:
    assert trazar_rechazo(_rechazo(detalle), "OP-05", _pim()) is not None


def test_una_parafrasis_del_modelo_no_traza() -> None:
    """Conservador a proposito: otro texto es un defecto aunque aplique la regla."""
    assert trazar_rechazo(_rechazo("No hay stock suficiente."), "OP-05", _pim()) is None


def test_la_precondicion_de_otra_operacion_no_traza() -> None:
    texto = "La cantidad vendida no puede superar la existencia disponible."
    assert trazar_rechazo(_rechazo(texto), "OP-01", _pim()) is None


def test_el_texto_de_una_invariante_traza() -> None:
    assert trazar_rechazo(_rechazo("La existencia nunca es negativa"), "OP-01", _pim()) == "RN-03, invariante de product"


def test_la_existencia_de_la_fila_del_cuerpo_derivado_traza() -> None:
    contenido = _rechazo("No existe product con identificador 7.")
    assert trazar_rechazo(contenido, "OP-05", _pim()) == "OP-05, existencia de product"
    assert trazar_rechazo(_rechazo("No existe invoice con identificador 7."), "OP-05", _pim()) is None


def test_un_duplicado_del_identificador_natural_traza() -> None:
    contenido = _rechazo("Los datos incumplen la restriccion 'uq_products_code'.", restriccion="uq_products_code")
    assert trazar_rechazo(contenido, "OP-05", _pim(), _psm()) == "identificador natural de product"


def test_el_unique_de_una_clave_uno_a_uno_no_es_identificador_natural() -> None:
    contenido = _rechazo("x", restriccion="uq_products_category_id")
    assert trazar_rechazo(contenido, "OP-05", _pim(), _psm()) is None


def test_una_clave_foranea_violada_es_un_defecto() -> None:
    contenido = _rechazo("Los datos incumplen la restriccion 'fk_sale_lines_product_id'.", restriccion="fk_sale_lines_product_id")
    assert trazar_rechazo(contenido, "OP-05", _pim(), _psm()) is None


def test_sin_cuerpo_no_hay_traza() -> None:
    assert trazar_rechazo(None, "OP-05", _pim()) is None
    assert trazar_rechazo({"detail": [{"msg": "field required"}]}, "OP-05", _pim()) is None


def test_normalizar() -> None:
    assert normalizar("  ¿La Cédula,  ÚNICA? ") == "la cedula unica"
