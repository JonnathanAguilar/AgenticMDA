"""Pruebas de aceptacion: los criterios del usuario, ejecutados contra el sistema (R2-F3b)."""

from __future__ import annotations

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

from agents.aceptacion_agent import build_user_prompt, iguales
from agents.prompts import paquete_generico
from schemas.layers.aceptacion import PlanAceptacion, contexto_aceptacion, resumir
from schemas.state import LayerName
from services.m2t_service import escribir_en_disco
from services.transformaciones.pim_a_psm import pim_a_psm
from tests.test_cuerpos import _proyecto, pim_inventario

RAIZ = Path(__file__).resolve().parents[1]


def cim_inventario() -> dict[str, Any]:
    """Lo que valida el plan: las historias y sus criterios."""
    return {
        "historias_usuario": [
            {"identificador": "HU-01", "necesidad": "Registrar productos.", "criterios_aceptacion": [
                "Al registrar un producto con nombre, precio y existencia, queda activo.",
                "Si ya existe un producto con ese nombre, el sistema no lo registra.",
            ]},
            {"identificador": "HU-02", "necesidad": "Descontar la existencia al vender.", "criterios_aceptacion": [
                "Al vender 2 unidades de un producto con 3, la existencia queda en 1.",
                "No se puede vender mas de lo que hay en existencia.",
            ]},
            {"identificador": "HU-03", "necesidad": "Saber el valor del inventario.", "criterios_aceptacion": [
                "El valor de un producto es su precio por su existencia.",
                "El sistema muestra un aviso en rojo cuando el valor es alto.",
            ]},
        ]
    }


def _alta(nombre: str = "Agua", stock: int = 3) -> dict[str, Any]:
    return {"operacion": "OP-02", "entradas": {"name": nombre, "price": "0.50", "stock": stock, "minimum_stock": 1},
            "espera": "exito"}


def plan_inventario(valor_esperado: str = "1.50") -> dict[str, Any]:
    return {
        "escenarios": [
            {"historia": "HU-01", "criterio": 1, "dado": "Un inventario vacio.", "cuando": "Registro Agua a 0.50.",
             "entonces": "Queda activo.", "pasos": [
                 _alta(),
                 {"operacion": "OP-03", "entradas": {"product_id": "$p1.id"}, "espera": "exito",
                  "campos_esperados": {"id": "$p1.id", "name": "Agua", "status": "activo"}},
             ]},
            {"historia": "HU-01", "criterio": 2, "dado": "Agua ya registrada.", "cuando": "La registro otra vez.",
             "entonces": "El sistema se niega.", "pasos": [
                 _alta(), {**_alta(), "espera": "rechazo"},
                 # Sin precio: la validacion de la peticion tambien es una negativa del sistema.
                 {"operacion": "OP-02", "entradas": {"name": "Pan", "price": None, "stock": 1, "minimum_stock": 1},
                  "espera": "rechazo"},
             ]},
            {"historia": "HU-02", "criterio": 1, "dado": "Agua con existencia 3.", "cuando": "Vendo 2.",
             "entonces": "Queda 1.", "pasos": [
                 _alta(),
                 {"operacion": "OP-07", "entradas": {"product_id": "$p1.id", "quantity": 2}, "espera": "exito",
                  "campos_esperados": {"stock": 1}},
             ]},
            {"historia": "HU-02", "criterio": 2, "dado": "Agua con existencia 3.", "cuando": "Vendo 9.",
             "entonces": "El sistema se niega.", "pasos": [
                 _alta(),
                 {"operacion": "OP-07", "entradas": {"product_id": "$p1.id", "quantity": 9}, "espera": "rechazo"},
             ]},
            {"historia": "HU-03", "criterio": 1, "dado": "Agua a 0.50 con 3.", "cuando": "Consulto su valor.",
             "entonces": "Vale 1.50.", "pasos": [
                 _alta(),
                 {"operacion": "OP-10", "entradas": {"product_id": "$p1.id"}, "espera": "exito",
                  "campos_esperados": {"value": valor_esperado}},
             ]},
        ],
        "no_verificables": [
            {"historia": "HU-03", "criterio": 2, "motivo": "Un aviso en rojo es visual: no se ve en las respuestas."},
        ],
    }


def _validar(plan: dict[str, Any]) -> PlanAceptacion:
    pim = pim_inventario()
    psm, _ = pim_a_psm(pim)
    return PlanAceptacion.model_validate(plan, context=contexto_aceptacion(cim_inventario(), pim, psm, []))


# --------------------------------------------------------------------------
# Contrato del plan
# --------------------------------------------------------------------------


def test_un_plan_completo_es_valido() -> None:
    assert len(_validar(plan_inventario()).escenarios) == 5


def test_cada_criterio_va_una_vez() -> None:
    plan = plan_inventario()
    plan["no_verificables"] = []
    with pytest.raises(ValidationError, match=r"sin escenario ni motivo: \[\('HU-03', 2\)\]"):
        _validar(plan)


@pytest.mark.parametrize(
    ("cambio", "mensaje"),
    [
        (lambda p: p["escenarios"][0]["pasos"][0]["entradas"].pop("price"), "faltan las entradas obligatorias"),
        (lambda p: p["escenarios"][0]["pasos"][0]["entradas"].update(color="rojo"), "no tiene las entradas"),
        (lambda p: p["escenarios"][0]["pasos"][1]["entradas"].update(product_id="$p5.id"), "no es un paso anterior"),
        (lambda p: p["escenarios"][0]["pasos"][1]["entradas"].update(product_id="$p1.precio"), "no tiene 'precio'"),
        (lambda p: p["escenarios"][0]["pasos"][1]["campos_esperados"].update(color="x"), "no tiene \\['color'\\]"),
        (lambda p: p["escenarios"][0]["pasos"][1].update(operacion="OP-99"), "OP-99 no existe"),
        (lambda p: p["escenarios"][0]["pasos"][1]["entradas"].update(product_id="$existente.category.id"),
         "no es una entidad con filas existentes"),
    ],
)
def test_el_plan_se_valida_contra_el_sistema(cambio: Any, mensaje: str) -> None:
    plan = copy.deepcopy(plan_inventario())
    cambio(plan)
    with pytest.raises(ValidationError, match=mensaje):
        _validar(plan)


def test_la_peticion_numera_los_criterios_y_lista_las_respuestas() -> None:
    pim = pim_inventario()
    psm, _ = pim_a_psm(pim)
    peticion = build_user_prompt(cim_inventario(), pim, psm, ["category"], paquete_generico(LayerName.DOCKER))
    assert '"2": "Si ya existe un producto con ese nombre' in peticion
    assert '"campos_de_la_respuesta"' in peticion and '"category"' in peticion


@pytest.mark.parametrize(
    ("esperado", "obtenido", "igual"),
    [("1.50", "1.5", True), (1.5, "1.50", True), ("true", True, True), ("2026-10-12", "2026-10-12T00:00:00", True),
     ("activo", "Activo", False), (None, None, True), (3, 2, False)],
)
def test_comparacion_tolerante_al_tipo(esperado: Any, obtenido: Any, igual: bool) -> None:
    assert iguales(esperado, obtenido) is igual


def test_resumen() -> None:
    from schemas.layers.aceptacion import EstadoCriterio, ResultadoCriterio

    criterios = [
        ResultadoCriterio(historia="HU-01", criterio=n, texto="x", estado=e)
        for n, e in enumerate([EstadoCriterio.CUMPLE] * 3 + [EstadoCriterio.NO_CUMPLE, EstadoCriterio.NO_VERIFICABLE], 1)
    ]
    resumen = resumir(criterios)
    assert (resumen.cumplidos, resumen.no_cumplidos, resumen.no_verificables) == (3, 1, 1)
    assert resumen.tasa_cumplimiento == 0.75


# --------------------------------------------------------------------------
# Ejecucion contra el sistema generado (SQLite)
# --------------------------------------------------------------------------

_CLIENTE = textwrap.dedent(
    """
    import json, os, sys
    sys.path.append(os.environ["MDA_RAIZ"])
    from fastapi.testclient import TestClient
    from app.core.database import Base, engine
    import {modelos}
    from app.main import app
    from agents.aceptacion_agent import ejecutar_plan
    from schemas.layers.aceptacion import PlanAceptacion

    datos = json.load(open("entrada.json", encoding="utf-8"))

    def reiniciar(escenario=None):
        Base.metadata.drop_all(engine)
        Base.metadata.create_all(engine)
        return {{}}

    resultados = ejecutar_plan(
        PlanAceptacion.model_validate(datos["plan"]), datos["cim"], datos["pim"], datos["psm"],
        "", reiniciar, cliente=TestClient(app),
    )
    print(json.dumps([r.model_dump(mode="json") for r in resultados]))
    """
)


def _ejecutar(estilo: str, tmp_path: Path, plan: dict[str, Any]) -> dict[tuple[str, int], dict[str, Any]]:
    destino = escribir_en_disco(_proyecto(estilo), estilo, tmp_path)
    pim = pim_inventario()
    psm, _ = pim_a_psm(pim, estilo)
    (destino / "entrada.json").write_text(
        json.dumps({"plan": plan, "cim": cim_inventario(), "pim": pim, "psm": psm}), encoding="utf-8"
    )
    modelos = "app.adapters.outbound.persistence.models" if estilo == "hexagonal" else "app.models"
    (destino / "cliente.py").write_text(_CLIENTE.format(modelos=modelos), encoding="utf-8")
    entorno = {**os.environ, "DATABASE_URL": f"sqlite:///{(destino / 'app.db').as_posix()}", "MDA_RAIZ": str(RAIZ)}
    salida = subprocess.run(
        [sys.executable, "cliente.py"], cwd=destino, env=entorno, capture_output=True, text=True, timeout=120
    )
    assert salida.returncode == 0, salida.stderr[-3000:]
    return {(r["historia"], r["criterio"]): r for r in json.loads(salida.stdout.strip().splitlines()[-1])}


@pytest.mark.parametrize("estilo", ["por_capas", "hexagonal"])
def test_los_criterios_se_cumplen_en_el_sistema_generado(estilo: str, tmp_path: Path) -> None:
    resultados = _ejecutar(estilo, tmp_path, plan_inventario())
    estados = {clave: r["estado"] for clave, r in resultados.items()}
    assert estados == {
        ("HU-01", 1): "cumple", ("HU-01", 2): "cumple", ("HU-02", 1): "cumple",
        ("HU-02", 2): "cumple", ("HU-03", 1): "cumple", ("HU-03", 2): "no_verificable",
    }, {c: r["motivo"] for c, r in resultados.items()}
    assert resultados[("HU-01", 1)]["texto"].startswith("Al registrar un producto")


def test_un_criterio_que_el_sistema_no_cumple_se_informa_con_la_diferencia(tmp_path: Path) -> None:
    resultados = _ejecutar("por_capas", tmp_path, plan_inventario(valor_esperado="1.40"))
    valor = resultados[("HU-03", 1)]
    assert valor["estado"] == "no_cumple"
    assert '"esperado": "1.40"' in valor["motivo"] and "1.5" in valor["motivo"]
    assert valor["pasos"][-1]["correcto"] is False


# --------------------------------------------------------------------------
# Intentos del agente de aceptacion (C1, F13)
# --------------------------------------------------------------------------


def test_el_resumen_registra_los_intentos_del_plan() -> None:
    assert resumir([], None, {"total": 10}, 2).intentos == 2
    assert resumir([]).intentos == 0


@pytest.mark.parametrize(("intentos_plan", "esperados"), [(0, 1), (1, 1), (3, 3)])
def test_las_reparaciones_del_plan_cuentan_en_los_intentos_de_docker(
    monkeypatch: pytest.MonkeyPatch, intentos_plan: int, esperados: int
) -> None:
    """Antes valia 1 aunque el agente necesitara varias llamadas para el plan."""
    import agents.qa_agent as qa
    from agents.qa_agent import informe_omitido
    from graph.nodes import make_docker_node
    from graph.pipeline import _docker_spec

    def macro_qa_simulada(state: dict[str, Any], **_: Any) -> dict[str, Any]:
        informe = informe_omitido("prueba")
        informe["aceptacion"] = resumir([], None, {"input": 5, "output": 5, "total": 10}, intentos_plan).model_dump(mode="json")
        return informe

    monkeypatch.setattr(qa, "ejecutar_macro_qa", macro_qa_simulada)
    nodo = make_docker_node(_docker_spec(paquete_generico(LayerName.DOCKER)), None)
    salida = nodo({"run_id": "", "attempts": {"CODE": 2}})

    assert salida["attempts"] == {"CODE": 2, "DOCKER": esperados}


def test_el_plan_recibe_la_fecha_de_hoy_del_negocio() -> None:
    """M5b: sin la fecha de hoy, el plan inventaba fechas (2024) y consultaba «el resumen de
    hoy» de otro dia: el sistema respondia bien (cero ventas ese dia) y el criterio fallaba."""
    from datetime import date

    from agents.aceptacion_agent import hoy_del_negocio
    from agents.prompts import Paquete
    from schemas.state import LayerName
    from tests.fixtures.artefactos import cim_valido, pim_valido, psm_valido
    from agents.prompts import paquete_generico

    piezas = dict(paquete_generico(LayerName.DOCKER).piezas)
    piezas["user"] += "{% if hoy is defined %} HOY={{ hoy }}{% endif %}"
    peticion = build_user_prompt(cim_valido(), pim_valido(), psm_valido(), [], Paquete(LayerName.DOCKER, piezas))
    hoy = hoy_del_negocio()
    assert f"HOY={hoy}" in peticion
    assert abs((date.fromisoformat(hoy) - date.today()).days) <= 1  # la zona horaria mueve a lo sumo un dia


def test_un_escenario_incoherente_se_descarta_y_el_resto_se_mide() -> None:
    """M5b3r (complejo): un escenario con una entrada inexistente dejaba sin ejecutar los 16 criterios."""
    from schemas.layers.aceptacion import rescatar_plan

    pim = pim_inventario()
    psm, _ = pim_a_psm(pim)
    contexto = contexto_aceptacion(cim_inventario(), pim, psm, [])
    plan = copy.deepcopy(plan_inventario())
    plan["escenarios"][4]["pasos"][1]["entradas"]["unit_of_measure_id"] = 1
    rescate = rescatar_plan(plan, contexto)
    assert rescate is not None
    resto, descartados = rescate
    assert [(e.historia, e.criterio) for e in resto.escenarios] == [("HU-01", 1), ("HU-01", 2), ("HU-02", 1), ("HU-02", 2)]
    assert list(descartados) == [("HU-03", 1)] and "unit_of_measure_id" in descartados[("HU-03", 1)]

    # Un problema de cobertura no se rescata: el plan entero esta mal.
    plan["no_verificables"] = []
    assert rescatar_plan(plan, contexto) is None


def test_un_criterio_descartado_cuenta_como_no_ejecutado() -> None:
    from agents.aceptacion_agent import ejecutar_plan
    from schemas.layers.aceptacion import EstadoCriterio

    pim = pim_inventario()
    psm, _ = pim_a_psm(pim)
    plan = PlanAceptacion.model_validate({"escenarios": [], "no_verificables": plan_inventario()["no_verificables"]})
    resultados = ejecutar_plan(
        plan, cim_inventario(), pim, psm, "http://localhost", lambda escenario=None: {},
        descartados={("HU-03", 1): "OP-10 no tiene las entradas ['unit_of_measure_id']"},
    )
    por_criterio = {(r.historia, r.criterio): r for r in resultados}
    assert len(resultados) == sum(len(h["criterios_aceptacion"]) for h in cim_inventario()["historias_usuario"])
    assert por_criterio[("HU-03", 1)].estado is EstadoCriterio.NO_EJECUTADO
    assert "incoherente" in por_criterio[("HU-03", 1)].motivo
    assert por_criterio[("HU-01", 1)].motivo == "el plan no lo cubre"


def test_cada_escenario_siembra_solo_lo_que_usa() -> None:
    """M5b4 (kardex, mascotas): sembrar siempre el movimiento arrastraba un producto que nadie preparo."""
    from agents.qa_agent import catalogos_requeridos, entidades_del_escenario
    from schemas.layers.aceptacion import Escenario

    pim = pim_inventario()
    psm, _ = pim_a_psm(pim)
    # La categoria no tiene alta y el producto la exige: se siembra siempre.
    assert catalogos_requeridos(psm, ["category"]) == set()  # en la fixture la categoria es opcional
    productos = next(t for t in psm["tablas"] if t["origen_pim"] == "product")
    next(c for c in productos["columnas"] if c["nombre"] == "category_id")["nulable"] = False
    requeridos = catalogos_requeridos(psm, ["category"])
    assert requeridos == {"category"}
    sin_referencias = Escenario.model_validate(plan_inventario()["escenarios"][0])
    assert entidades_del_escenario(sin_referencias, ["category", "audit_entry"], requeridos) == ["category"]
    con_referencia = copy.deepcopy(plan_inventario()["escenarios"][0])
    con_referencia["pasos"][1]["entradas"]["product_id"] = "$existente.audit_entry.id"
    assert entidades_del_escenario(
        Escenario.model_validate(con_referencia), ["category", "audit_entry"], requeridos
    ) == ["category", "audit_entry"]
