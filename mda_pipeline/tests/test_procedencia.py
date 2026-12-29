"""Procedencia del codigo generado (reunion 03): lineas por plantilla, OCL y LLM."""

from __future__ import annotations

from scripts.procedencia import procedencia

SERVICIO_LLM = '''from app.core.database import Session


def register_sale(db, lines):
    # el cuerpo del modelo
    total = 0
    for linea in lines:
        total += linea["quantity"]
    return {"total": total}
'''

SERVICIO_OCL = '''def get_invoice(db, invoice_id):
    return db.get(invoice_id)
'''


def _code() -> dict:
    return {
        "archivos": [
            {"ruta": "app/models/sale.py", "contenido": "class Sale:\n    id = 1\n\n    total = 0\n", "origen": "plantilla"},
            {"ruta": "app/services/register_sale.py", "contenido": SERVICIO_LLM, "origen": "mixto"},
            {"ruta": "app/services/get_invoice.py", "contenido": SERVICIO_OCL, "origen": "plantilla"},
            {"ruta": "frontend/index.html", "contenido": "<html>\n</html>\n", "origen": "plantilla"},
        ],
        "cuerpos": [
            {"operacion": "OP-01", "nombre": "register_sale", "origen": "llm", "motivo": "calculo"},
            {"operacion": "OP-02", "nombre": "get_invoice", "origen": "ocl", "motivo": None},
            {"operacion": "OP-03", "nombre": "list_sales", "origen": "plantilla", "motivo": None},
        ],
    }


def test_cuenta_lineas_por_origen_sin_vacias_ni_comentarios() -> None:
    p = procedencia(_code())
    assert p["lineas"]["llm"] == 5  # def, total, for, +=, return
    assert p["lineas"]["ocl"] == 2
    assert p["lineas_backend"] == 3 + 6 + 2  # modelo, servicio con import, servicio OCL
    assert p["lineas"]["estructura"] == p["lineas_backend"] - 7
    assert abs(sum(p["proporcion"].values()) - 1) < 1e-3


def test_el_frontend_generico_va_aparte_y_se_informa_lo_que_no_se_encuentra() -> None:
    p = procedencia(_code())
    assert p["frontend"] == {"archivos": 1, "lineas": 2}
    assert p["cuerpos"] == {"plantilla": 1, "ocl": 1, "llm": 1}
    assert p["cuerpos_sin_codigo"] == ["OP-03"]
    assert p["archivos"]["por_origen"] == {"plantilla": 2, "mixto": 1, "llm": 0}
