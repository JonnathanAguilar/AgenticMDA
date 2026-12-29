"""Pruebas del ajuste de los datos de las sondas a las invariantes simples (R2-F1)."""

from __future__ import annotations

from services.ocl.satisfacer import satisfacer


def test_una_comparacion_entre_atributos_se_cumple() -> None:
    """El caso real RN-14: `stock < minimo` con 1 y 1 lo incumplia."""
    resultado = satisfacer(
        {"stock_quantity": 1, "low_stock_level": 1},
        ["self.stock_quantity < self.low_stock_level"],
        {"stock_quantity": "int", "low_stock_level": "int"},
    )
    assert resultado.cumplidas
    assert resultado.valores["stock_quantity"] < resultado.valores["low_stock_level"]
    assert resultado.ajustados == ["stock_quantity"]


def test_las_conjunciones_ajustan_cada_lado_hasta_un_punto_fijo() -> None:
    resultado = satisfacer(
        {"stock_quantity": 1, "low_stock_level": 1, "price": "10.00"},
        [
            "self.price > 0 and self.stock_quantity >= 0",
            "self.stock_quantity < self.low_stock_level",
        ],
        {"stock_quantity": "int", "low_stock_level": "int", "price": "Decimal"},
    )
    assert resultado.cumplidas
    assert resultado.valores["stock_quantity"] == 0
    assert resultado.valores["price"] == "10.00"  # el decimal conserva su forma JSON


def test_un_rango_con_literales() -> None:
    resultado = satisfacer(
        {"discount_rate": "50.00"},
        ["self.discount_rate >= 0 and self.discount_rate <= 10"],
        {"discount_rate": "Decimal"},
    )
    assert resultado.cumplidas
    assert resultado.valores["discount_rate"] == "10.00"


def test_las_fechas_se_ordenan() -> None:
    resultado = satisfacer(
        {"start_date": "2026-10-09", "end_date": "2026-10-09"},
        ["self.end_date > self.start_date"],
        {"start_date": "date", "end_date": "date"},
    )
    assert resultado.cumplidas
    assert resultado.valores["end_date"] == "2026-10-10"


def test_implies_cumple_el_consecuente() -> None:
    resultado = satisfacer(
        {"printed": True, "status": "anulada"},
        ["self.printed = true implies self.status = 'emitida'"],
        {"printed": "bool", "status": "str"},
    )
    assert resultado.cumplidas
    assert resultado.valores["status"] == "emitida"


def test_lo_que_no_se_puede_evaluar_no_se_toca() -> None:
    """Aritmetica, colecciones y campos ausentes quedan fuera del alcance."""
    valores = {"total": "10.00"}
    resultado = satisfacer(
        valores,
        [
            "self.total = self.subtotal * 1.15",
            "self.sale_line->notEmpty()",
            "invoice.allInstances()->isUnique(i | i.invoice_number)",
        ],
        {"total": "Decimal"},
    )
    assert resultado.cumplidas
    assert resultado.valores == valores
    assert resultado.ajustados == []


def test_una_contradiccion_se_informa() -> None:
    resultado = satisfacer(
        {"x": 1}, ["self.x > 5", "self.x < 2"], {"x": "int"}
    )
    assert not resultado.cumplidas
