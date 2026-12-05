"""Pruebas de la reparacion con memoria de la capa CODE (C3, falla F03)."""

from __future__ import annotations

from typing import Any

import pytest

from agents.code_agent import cuerpos_previos, generate_code, repartir_reparacion
from services.m2t_filtros import firma_operacion
from services.m2t_service import PuntoDeExtension, ensamblar, puntos_de_extension, render_esqueleto
from services.transformaciones.cuerpos import derivar_cuerpos
from services.transformaciones.pim_a_psm import pim_a_psm
from tests.dobles import LLMSimulado
from tests.test_cuerpos import _cond, _entrada, _op, pim_inventario


def _pim() -> dict[str, Any]:
    """El inventario de prueba con dos operaciones que el PIM no especifica (sin OCL)."""
    pim = pim_inventario()
    pim["operaciones"].append(
        _op(12, "audit_stock", "product", "accion", [_entrada("product_id", "referencia")],
            [_cond("Solo el encargado puede auditar.", None)], [_cond("Se registra la auditoria.", None)])
    )
    return pim


def _cuerpo(pim: dict[str, Any], nombre: str, cuerpo: str) -> dict[str, Any]:
    op = next(o for o in pim["operaciones"] if o["nombre"] == nombre)
    return {"origen_pim": op["identificador"], "codigo": f"{firma_operacion(op)}\n{cuerpo}"}


def _salida(psm: dict[str, Any], operacion: str) -> list[str]:
    return next(r["esquema_salida"] for r in psm["rutas"] if r["origen_pim"] == operacion)


# --------------------------------------------------------------------------
# Piezas puras
# --------------------------------------------------------------------------


def _puntos(*ids: str) -> list[PuntoDeExtension]:
    return [
        PuntoDeExtension(i, f"op_{i[-2:]}", f"app/services/op_{i[-2:]}.py", "", [], "x", "xs", "")
        for i in ids
    ]


def test_un_rechazo_que_nombra_operaciones_solo_pide_esas() -> None:
    puntos = _puntos("OP-01", "OP-02", "OP-03")
    previos = {i: {"origen_pim": i, "codigo": f"# {i}\n"} for i in ("OP-01", "OP-02", "OP-03")}
    pedir, conservados = repartir_reparacion("OP-02 ('op_02', linea 9) devuelve un diccionario sin ['id']", puntos, previos)
    assert pedir == {"OP-02"}
    assert [c["origen_pim"] for c in conservados] == ["OP-01", "OP-03"]


def test_tambien_se_reconoce_la_operacion_por_su_archivo() -> None:
    puntos = _puntos("OP-01", "OP-02")
    previos = {i: {"origen_pim": i, "codigo": "x\n"} for i in ("OP-01", "OP-02")}
    pedir, _ = repartir_reparacion("Estos archivos no compilan: ['app/services/op_01.py:3: invalid syntax']", puntos, previos)
    assert pedir == {"OP-01"}


def test_sin_poder_atribuir_el_rechazo_se_piden_todas() -> None:
    puntos = _puntos("OP-01", "OP-02")
    previos = {i: {"origen_pim": i, "codigo": "x\n"} for i in ("OP-01", "OP-02")}
    assert repartir_reparacion("La respuesta no es JSON valido.", puntos, previos) == ({"OP-01", "OP-02"}, [])
    assert repartir_reparacion(None, puntos, previos) == ({"OP-01", "OP-02"}, [])


def test_una_operacion_sin_cuerpo_anterior_tambien_se_pide() -> None:
    puntos = _puntos("OP-01", "OP-02", "OP-03")
    previos = {"OP-01": {"origen_pim": "OP-01", "codigo": "x\n"}, "OP-03": {"origen_pim": "OP-03", "codigo": "y\n"}}
    pedir, conservados = repartir_reparacion("OP-01: falla", puntos, previos)
    assert pedir == {"OP-01", "OP-02"} and [c["origen_pim"] for c in conservados] == ["OP-03"]


def test_los_cuerpos_se_recuperan_del_candidato_rechazado() -> None:
    pim = _pim()
    psm, _ = pim_a_psm(pim)
    derivacion = derivar_cuerpos(psm, pim)
    esqueleto = render_esqueleto(psm, pim, None, None, derivacion.derivadas)
    puntos = puntos_de_extension(psm, pim)
    del_modelo = [
        {**_cuerpo(pim, "suggest_reorder", "    total = math.floor(1.5)\n    raise ValueError(str(total))\n"),
         "imports": ["import math"]},
        _cuerpo(pim, "audit_stock", "    raise ValueError('sin auditor')\n"),
    ]
    rechazado = {
        "archivos": ensamblar(esqueleto, derivacion.cuerpos + del_modelo, puntos),
        "cuerpos": [d.como_dict() for d in derivacion.decisiones],
    }
    previos = cuerpos_previos(rechazado, esqueleto, [p for p in puntos if p.identificador in ("OP-11", "OP-12")])

    assert set(previos) == {"OP-11", "OP-12"}
    assert previos["OP-11"]["codigo"].startswith("def suggest_reorder(")
    assert "math.floor(1.5)" in previos["OP-11"]["codigo"]
    assert previos["OP-11"]["imports"] == ["import math"]
    assert previos["OP-12"]["imports"] == []


# --------------------------------------------------------------------------
# El bucle: el cuerpo valido no cambia entre intentos
# --------------------------------------------------------------------------


def test_la_reparacion_conserva_el_cuerpo_valido_y_solo_pide_el_que_fallo() -> None:
    pim = _pim()
    psm, _ = pim_a_psm(pim)
    bueno = _cuerpo(pim, "suggest_reorder", "    raise ValueError('ORIGINAL: sin datos de demanda')\n")
    # Falla la regla 3b: el diccionario devuelto no trae los campos de la salida.
    malo = _cuerpo(pim, "audit_stock", "    return {'id': product_id}\n")
    campos = ", ".join(f"'{c}': producto.{c}" for c in _salida(psm, "OP-12"))
    corregido = _cuerpo(
        pim, "audit_stock",
        f"    producto = session.get(Product, product_id)\n    return {{{campos}}}\n",
    )
    reescrito = _cuerpo(pim, "suggest_reorder", "    raise ValueError('REESCRITO')\n")
    llm = LLMSimulado([{"cuerpos": [bueno, malo]}, {"cuerpos": [corregido, reescrito]}])

    resultado = generate_code(psm, pim, llm=llm)

    assert resultado.artifact is not None, resultado.errors
    assert resultado.attempts == 2
    reparacion = str(llm.invocaciones[1][-1].content)
    # Solo se vuelve a pedir la operacion senalada, con su version anterior a la vista.
    assert "'nombre': 'audit_stock'" in reparacion and "suggest_reorder" not in reparacion
    assert "return {'id': product_id}" in reparacion
    archivos = {a["ruta"]: a["contenido"] for a in resultado.artifact["archivos"]}
    # El cuerpo que ya pasaba no cambia, aunque el modelo lo haya reescrito.
    assert "ORIGINAL: sin datos de demanda" in archivos["app/services/suggest_reorder.py"]
    assert "REESCRITO" not in archivos["app/services/suggest_reorder.py"]
    assert "session.get(Product, product_id)" in archivos["app/services/audit_stock.py"]


# --------------------------------------------------------------------------
# El nodo del grafo entrega el candidato rechazado
# --------------------------------------------------------------------------



@pytest.mark.parametrize(
    ("feedback", "esperado"),
    [
        (None, None),
        ("OP-12: devuelve un diccionario sin ['name']", {"archivos": [], "cuerpos": []}),
        ("[REVISION_HUMANA] rehazlo", None),
    ],
)
def test_el_nodo_pasa_el_candidato_rechazado_solo_al_reparar(
    monkeypatch: pytest.MonkeyPatch, feedback: str | None, esperado: dict[str, Any] | None
) -> None:
    import agents.code_agent as code_agent
    from agents.base import AttemptResult
    from agents.prompts import paquete_generico
    from graph.nodes import make_code_node
    from graph.pipeline import _code_spec
    from schemas.state import LayerName

    recibido: dict[str, Any] = {}

    def generar(**kwargs: Any) -> tuple[AttemptResult, None]:
        recibido.update(kwargs)
        return AttemptResult(candidate=None), None

    monkeypatch.setattr(code_agent, "generar_candidato", generar)
    nodo = make_code_node(_code_spec(paquete_generico(LayerName.CODE)), None)
    nodo({"run_id": "", "feedback": feedback, "pending_output": {"archivos": [], "cuerpos": []}, "attempts": {}})
    assert recibido["rechazado"] == esperado
