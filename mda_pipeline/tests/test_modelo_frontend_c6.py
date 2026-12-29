"""El modelo del frontend de C6: menú por naturaleza, validaciones y líneas con su contrato."""

from __future__ import annotations

from services.modelo_frontend import _conjunciones, construir_modelo, validaciones_de
from services.transformaciones.pim_a_psm import pim_a_psm
from tests.test_cabecera_detalle import pim_comercio


def _modelo() -> dict:
    pim = pim_comercio()
    psm, _ = pim_a_psm(pim)
    cim = {"glosario": [{"identificador": "sale", "termino": "Venta"}], "actores": [], "historias_usuario": []}
    return construir_modelo(psm, pim, cim)


def _operacion(modelo: dict, nombre: str) -> dict:
    return next(o for e in modelo["entidades"] for o in e["operaciones"] if o["nombre"] == nombre)


def test_las_conjunciones_de_un_check_y_sus_limites() -> None:
    assert _conjunciones("((name <> '' AND price > 0) AND stock >= 0)") == ["name <> ''", "price > 0", "stock >= 0"]
    assert _conjunciones("(NOT status = 'x' OR n <> '')") == []
    psm = {"tablas": [{"nombre": "products", "restricciones": [
        {"tipo": "verificacion", "expresion": "(name <> '' AND price > 0) AND stock >= 0"},
        {"tipo": "verificacion", "expresion": "discount <= 10"},
        {"tipo": "unica", "expresion": "name"},
    ]}]}
    assert validaciones_de(psm)["products"] == {
        "name": {"no_vacio": True},
        "price": {"min": 0.0, "min_exclusivo": True},
        "stock": {"min": 0.0, "min_exclusivo": False},
        "discount": {"max": 10.0, "max_exclusivo": False},
    }


def test_cada_operacion_lleva_su_naturaleza_y_una_etiqueta() -> None:
    modelo = _modelo()
    venta = _operacion(modelo, "register_sale")
    assert venta["naturaleza"] == "creacion" and venta["etiqueta"] and not venta["informe"]
    assert next(e for e in modelo["entidades"] if e["id"] == "sale")["nombre"] == "Venta"
    # Sin término en el glosario, el identificador legible.
    assert next(e for e in modelo["entidades"] if e["id"] == "product")["nombre"] == "Product"


def test_las_lineas_usan_el_contrato_de_c2() -> None:
    lineas = next(c for c in _operacion(_modelo(), "register_sale")["entrada"] if c["nombre"] == "lines")
    campos = {c["nombre"]: c for c in lineas["elementos"]}
    assert set(campos) == {"product_id", "quantity", "unit_price"}
    assert campos["product_id"]["referencia"]["entidad"] == "product"
    assert campos["unit_price"]["copia_de"] == {"foranea": "product_id", "atributo": "price"}
    assert campos["quantity"]["validacion"] == {"min": 0.0, "min_exclusivo": True}
    assert [{k: v for k, v in c.items() if k != "etiqueta"} for c in lineas["calculados"]] == [
        {"campo": "line_amount", "operador": "*", "operandos": ["quantity", "unit_price"]}
    ]


def test_un_campo_de_la_cabecera_lleva_su_limite() -> None:
    descuento = next(c for c in _operacion(_modelo(), "register_sale")["entrada"] if c["nombre"] == "discount_percentage")
    assert descuento["validacion"] == {"max": 10.0, "max_exclusivo": False}
