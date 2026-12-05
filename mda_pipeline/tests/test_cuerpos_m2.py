"""Cuerpos que M2 deriva sin el LLM (D11), y que la API generada los cumple."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest

from schemas.layers.code import CodeArtifact, contexto_code
from schemas.layers.pim import PIMArtifact
from services.m2t_service import ensamblar, escribir_en_disco, puntos_de_extension, render_esqueleto
from services.transformaciones.cuerpos import _sin_condicion, derivar_cuerpos
from services.transformaciones.ocl_a_python import Acceso, Enlaces, Modelo, NoTraducible, Traductor, Val
from services.transformaciones.pim_a_psm import pim_a_psm
from tests.test_cuerpos import _cond, _entrada, _op


def pim_movimientos() -> dict[str, Any]:
    atributo = lambda nombre, tipo, **extra: {  # noqa: E731
        "nombre": nombre, "tipo_logico": tipo, "obligatorio": True,
        "descripcion": f"Atributo {nombre} de prueba.", **extra,
    }
    return {
        "resumen": "Inventario de una tienda: productos y los movimientos que cambian su existencia.",
        "entidades": [
            {
                "identificador": "product",
                "descripcion": "Articulo que la tienda vende y almacena.",
                "atributos": [atributo("name", "texto"), atributo("stock", "entero")],
                "identificador_natural": ["name"],
            },
            {
                "identificador": "movement",
                "descripcion": "Entrada o salida de unidades de un producto.",
                "atributos": [
                    atributo("movement_type", "enumeracion", valores_admitidos=["entrada", "salida"]),
                    atributo("quantity", "entero"),
                    atributo("movement_datetime", "fecha_hora", valor_inicial="ahora"),
                ],
            },
        ],
        "relaciones": [
            {
                "identificador": "REL-01", "origen": "movement", "destino": "product",
                "cardinalidad": "muchos_a_uno", "obligatoria": True,
                "descripcion": "Cada movimiento es de un producto.",
            }
        ],
        "operaciones": [
            _op(1, "register_product", "product", "creacion",
                [_entrada("name", "texto"), _entrada("stock", "entero")],
                [_cond("El nombre es obligatorio.", "name <> ''")],
                [_cond("El producto queda registrado.", "product.allInstances()->exists(p | p.name = name)")]),
            _op(2, "register_movement", "movement", "creacion",
                [_entrada("product_id", "referencia"), _entrada("movement_type", "enumeracion"), _entrada("quantity", "entero")],
                [_cond("La cantidad es positiva.", "quantity > 0"),
                 _cond("El producto existe.", "product.allInstances()->exists(p | p = product_id)"),
                 _cond("Una salida no supera la existencia.",
                       "movement_type = 'salida' implies product.allInstances()->any(p | p = product_id).stock >= quantity")],
                [_cond("El movimiento queda registrado.",
                       "self.product = product_id and self.movement_type = movement_type and self.quantity = quantity"),
                 _cond("Una entrada suma a la existencia.",
                       "movement_type = 'entrada' implies product.allInstances()->any(p | p = product_id).stock = "
                       "product.allInstances()->any(p | p = product_id).stock@pre + quantity"),
                 _cond("Una salida resta de la existencia.",
                       "movement_type = 'salida' implies product.allInstances()->any(p | p = product_id).stock = "
                       "product.allInstances()->any(p | p = product_id).stock@pre - quantity")]),
            _op(3, "summarize_day", "movement", "consulta", [_entrada("day", "fecha")],
                [_cond("No hay condiciones previas para consultar el resumen del dia.", None)],
                [_cond("Se cuentan los movimientos del dia.",
                       "result.movement_count = movement.allInstances()->select(m | m.movement_datetime = day)->size()"),
                 _cond("Se suman sus unidades.",
                       "result.units = movement.allInstances()->select(m | m.movement_datetime = day)"
                       "->collect(m | m.quantity)->sum()")],
                resultado=[
                    {"nombre": "movement_count", "tipo_logico": "entero", "descripcion": "Movimientos del dia."},
                    {"nombre": "units", "tipo_logico": "entero", "descripcion": "Unidades movidas en el dia."},
                ]),
            _op(4, "summarize_month", "movement", "consulta", [_entrada("report_month", "mes")],
                [_cond("Siempre se puede consultar.", "true")],
                [_cond("Se cuentan los movimientos del mes.",
                       "result.monthly_count = movement.allInstances()->select(m | m.movement_datetime = report_month)->size()")],
                resultado=[
                    {"nombre": "monthly_count", "tipo_logico": "entero", "descripcion": "Movimientos del mes."},
                ]),
        ],
    }


def _derivar(estilo: str = "por_capas"):
    pim = pim_movimientos()
    psm, _ = pim_a_psm(pim, estilo)
    return pim, psm, derivar_cuerpos(psm)


def _cuerpo(derivacion, nombre: str) -> str:
    identificador = {d.nombre: d.operacion for d in derivacion.decisiones}[nombre]
    return next(c["codigo"] for c in derivacion.cuerpos if c["origen_pim"] == identificador)


def test_el_pim_de_prueba_es_valido() -> None:
    PIMArtifact.model_validate(pim_movimientos())


def test_las_tres_formas_se_derivan_sin_el_modelo() -> None:
    _, _, derivacion = _derivar()

    assert {d.nombre: d.origen for d in derivacion.decisiones} == {
        "register_product": "plantilla",
        "register_movement": "ocl",
        "summarize_day": "ocl",
        "summarize_month": "ocl",
    }


def test_el_valor_previo_de_la_instancia_relacionada_se_lee_antes_de_cambiarla() -> None:
    codigo = _cuerpo(_derivar()[2], "register_movement")

    assert "product = session.get(Product, product_id)" in codigo
    assert codigo.index("product_stock_previo = product.stock") < codigo.index("product.stock =")
    assert "if movement_type == 'entrada':\n        product.stock = product_stock_previo + quantity" in codigo
    assert "if movement_type == 'salida':\n        product.stock = product_stock_previo - quantity" in codigo


def test_el_resumen_del_dia_compara_el_dia_calendario() -> None:
    codigo = _cuerpo(_derivar()[2], "summarize_day")

    assert "m.movement_datetime.date() == day" in codigo


def test_dos_valores_sin_condicion_siguen_siendo_una_contradiccion() -> None:
    pim = pim_movimientos()
    post = pim["operaciones"][1]["postcondiciones"]
    for condicion in post[1:]:
        condicion["ocl"] = condicion["ocl"].split(" implies ", 1)[1]
    psm, _ = pim_a_psm(pim)
    motivo = next(d.motivo for d in derivar_cuerpos(psm).decisiones if d.nombre == "register_movement")

    assert "dos valores" in motivo


# --------------------------------------------------------------------------
# Piezas sueltas
# --------------------------------------------------------------------------


def _traductor(**entradas: str) -> Traductor:
    pim = pim_movimientos()
    psm, _ = pim_a_psm(pim)
    modelo = Modelo.de(pim, psm)
    variables = {nombre: (nombre, Val(tipo)) for nombre, tipo in entradas.items()}
    return Traductor(modelo, Acceso(False, modelo), Enlaces(set(entradas)), variables)


def test_fecha_y_hora_contra_fecha_compara_el_dia() -> None:
    assert _traductor(dia="fecha", momento="fecha_hora").condicion("dia <= momento") == "dia <= momento.date()"


def test_fecha_y_hora_contra_mes_compara_el_mes() -> None:
    """En el codigo un mes es la fecha de su primer dia (`Mes`): se comparan como AAAA-MM."""
    assert (
        _traductor(mes="mes", momento="fecha_hora").condicion("momento = mes")
        == "momento.strftime('%Y-%m') == mes.strftime('%Y-%m')"
    )


def test_fecha_contra_texto_sigue_sin_traducirse() -> None:
    with pytest.raises(NoTraducible, match="tipos distintos"):
        _traductor(dia="fecha", nombre="texto").condicion("dia = nombre")


@pytest.mark.parametrize(
    ("ocl", "es_estado"),
    [
        ("self.stock_quantity < self.minimum_quantity", True),
        ("self.end_date >= self.start_date", True),
        ("self.total = self.subtotal + self.vat_amount", False),
        ("self.stock >= 0", False),
        ("self.stock_at_alert < self.material.minimum_quantity", False),
    ],
)
def test_una_derivacion_que_compara_dos_atributos_propios_es_un_estado(ocl: str, es_estado: bool) -> None:
    """Como invariante, «en alerta cuando stock < minimo» prohibiria reponer (regresion de M2)."""
    from schemas.layers.pim import _compara_dos_atributos_propios

    assert _compara_dos_atributos_propios(ocl) is es_estado


@pytest.mark.parametrize(
    ("condicion", "vacia"),
    [
        ({"texto": "No hay condiciones previas para consultar el listado.", "ocl": None}, True),
        ({"texto": "Ninguna precondicion.", "ocl": ""}, True),
        ({"texto": "Sin restricciones para consultar.", "ocl": None}, True),
        ({"texto": "Siempre se puede consultar.", "ocl": "true"}, True),
        ({"texto": "El producto existe.", "ocl": None}, False),
        ({"texto": "No hay condiciones previas.", "ocl": "quantity > 0"}, False),
    ],
)
def test_una_precondicion_que_dice_que_no_hay_condiciones(condicion: dict, vacia: bool) -> None:
    assert _sin_condicion(condicion) is vacia


# --------------------------------------------------------------------------
# La API generada cumple los contratos (SQLite)
# --------------------------------------------------------------------------


_CLIENTE = textwrap.dedent(
    """
    import datetime, json
    from fastapi.testclient import TestClient
    from app.core.database import Base, engine
    import app.models  # registra las tablas
    from app.main import app

    Base.metadata.create_all(engine)
    c = TestClient(app)
    r = {{}}
    pid = c.post("/products", json={{"name": "Arroz", "stock": 10}}).json()["id"]
    r["entrada"] = c.post("{movimientos}", json={{"product_id": pid, "movement_type": "entrada", "quantity": 5}})
    r["salida"] = c.post("{movimientos}", json={{"product_id": pid, "movement_type": "salida", "quantity": 3}})
    r["sin_stock"] = c.post("{movimientos}", json={{"product_id": pid, "movement_type": "salida", "quantity": 99}})
    r["sin_producto"] = c.post("{movimientos}", json={{"product_id": 999, "movement_type": "entrada", "quantity": 1}})
    # El dia que el servicio registro (en UTC), no el local: de noche en Ecuador ya es manana.
    hoy = r["entrada"].json()["movement_datetime"][:10]
    r["resumen"] = c.{metodo_resumen}("{resumen}", params={{"day": hoy}})
    r["mes"] = c.{metodo_mes}("{mes}", params={{"report_month": hoy[:7]}})
    r["mes_invalido"] = c.{metodo_mes}("{mes}", params={{"report_month": "sonda-1"}})
    print(json.dumps({{k: [v.status_code, v.json()] for k, v in r.items()}}))
    """
)


def test_la_api_generada_mueve_el_stock_y_resume_el_dia(tmp_path: Path) -> None:
    pim, psm, derivacion = _derivar()
    archivos = ensamblar(render_esqueleto(psm, derivadas=derivacion.derivadas), derivacion.cuerpos, puntos_de_extension(psm))
    CodeArtifact.model_validate(
        {"pila": psm["pila"], "estilo_arquitectonico": "por_capas", "archivos": archivos,
         "cuerpos": [d.como_dict() for d in derivacion.decisiones]},
        context=contexto_code(psm),
    )
    rutas = {r["origen_pim"]: r for r in psm["rutas"]}
    destino = escribir_en_disco(archivos, "m2", tmp_path)
    (destino / "cliente.py").write_text(
        _CLIENTE.format(
            movimientos=rutas["OP-02"]["ruta"],
            resumen=rutas["OP-03"]["ruta"],
            metodo_resumen=rutas["OP-03"]["metodo"].lower(),
            mes=rutas["OP-04"]["ruta"],
            metodo_mes=rutas["OP-04"]["metodo"].lower(),
        ),
        encoding="utf-8",
    )
    entorno = {**os.environ, "DATABASE_URL": f"sqlite:///{(destino / 'app.db').as_posix()}"}
    salida = subprocess.run(
        [sys.executable, "cliente.py"], cwd=destino, env=entorno, capture_output=True, text=True, timeout=120
    )
    assert salida.returncode == 0, salida.stderr[-3000:]
    r = json.loads(salida.stdout.strip().splitlines()[-1])
    estados = {k: v[0] for k, v in r.items()}

    assert estados["entrada"] == 201 and estados["salida"] == 201
    assert estados["sin_stock"] == 422 and "existencia" in r["sin_stock"][1]["detail"]
    assert estados["sin_producto"] == 422
    assert estados["resumen"] == 200
    assert r["resumen"][1] == {"movement_count": 2, "units": 8}
    # Mes: AAAA-MM valido cuenta los del mes; un texto cualquiera se rechaza con 422.
    assert estados["mes"] == 200 and r["mes"][1] == {"monthly_count": 2}
    assert estados["mes_invalido"] == 422
