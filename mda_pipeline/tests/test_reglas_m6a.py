"""Reglas de M6a, sacadas de la corrida del gimnasio del 18-oct (run 99009c)."""

from __future__ import annotations

import copy
from typing import Any

import pytest
from pydantic import ValidationError

from schemas.layers.pim import PIMArtifact
from services.transformaciones.cuerpos import derivar_cuerpos
from services.transformaciones.pim_a_psm import pim_a_psm
from tests.test_cuerpos import _cond, _entrada, _op


def _atributo(nombre: str, tipo: str, obligatorio: bool = True, **extra: Any) -> dict[str, Any]:
    return {"nombre": nombre, "tipo_logico": tipo, "obligatorio": obligatorio, "descripcion": f"Atributo {nombre}.", **extra}


def pim_gimnasio() -> dict[str, Any]:
    """El PIM de la corrida del gimnasio, reducido y ya corregido."""
    return {
        "resumen": "Clientes de un gimnasio y el registro de sus entradas, con dos reportes.",
        "entidades": [
            {
                "identificador": "client",
                "descripcion": "Persona registrada en el gimnasio.",
                "atributos": [
                    _atributo("full_name", "texto"),
                    _atributo("identification_number", "texto"),
                    _atributo("phone", "texto", obligatorio=False),
                    _atributo("status", "enumeracion", valores_admitidos=["activo", "inactivo"], valor_inicial="activo"),
                ],
                "identificador_natural": ["identification_number"],
            },
            {
                "identificador": "check_in",
                "descripcion": "Entrada de un cliente al gimnasio.",
                "atributos": [_atributo("check_in_datetime", "fecha_hora", valor_inicial="ahora")],
            },
        ],
        "relaciones": [{
            "identificador": "REL-01", "origen": "check_in", "destino": "client",
            "cardinalidad": "muchos_a_uno", "obligatoria": True,
            "descripcion": "Cada entrada corresponde a un cliente.",
        }],
        "operaciones": [
            _op(1, "register_client", "client", "creacion",
                [_entrada("full_name", "texto"), _entrada("identification_number", "texto"),
                 _entrada("phone", "texto", obligatorio=False)],
                [_cond("El nombre es obligatorio.", "full_name <> ''")],
                [_cond("Queda con sus datos.", "self.full_name = full_name and self.phone = phone")]),
            _op(2, "list_clients", "client", "listado", [_entrada("status", "enumeracion", obligatorio=False)],
                [_cond("El filtro, si se indica, es valido.",
                       "status = null or status = 'activo' or status = 'inactivo'")],
                [_cond("Los clientes con ese estado, o todos.", "result->forAll(c | status = null or c.status = status)")],
                salida_es_coleccion=True),
            _op(3, "get_attendance_report", "check_in", "consulta",
                [_entrada("start_date", "fecha"), _entrada("end_date", "fecha")],
                [_cond("El rango es valido.", "start_date <= end_date")],
                [_cond("Clientes distintos del rango.",
                       "result.distinct_clients = client.allInstances()->select(cl | check_in.allInstances()"
                       "->exists(c | c.client = cl and c.check_in_datetime >= start_date "
                       "and c.check_in_datetime <= end_date))->size()")],
                resultado=[{"nombre": "distinct_clients", "tipo_logico": "entero",
                            "descripcion": "Clientes diferentes que entraron en el rango."}]),
        ],
    }


def _con_condicion(pim: dict[str, Any], operacion: int, seccion: str, ocl: str) -> dict[str, Any]:
    pim = copy.deepcopy(pim)
    pim["operaciones"][operacion - 1][seccion] = [_cond("Condicion de prueba.", ocl)]
    return pim


def test_el_pim_del_gimnasio_corregido_es_valido() -> None:
    PIMArtifact.model_validate(pim_gimnasio())


# --------------------------------------------------------------------------
# Entradas opcionales
# --------------------------------------------------------------------------


@pytest.mark.parametrize("seccion, ocl", [
    # Los dos defectos de la corrida: sin filtro, el listado se rechazaba siempre.
    ("precondiciones", "status = 'activo' or status = 'inactivo'"),
    ("postcondiciones", "result->forAll(c | c.status = status)"),
    ("precondiciones", "status <> null"),
])
def test_una_condicion_que_exige_la_entrada_opcional_se_rechaza(seccion: str, ocl: str) -> None:
    with pytest.raises(ValidationError, match=r"es falsa cuando 'status' llega vacia, y 'status' es opcional"):
        PIMArtifact.model_validate(_con_condicion(pim_gimnasio(), 2, seccion, ocl))


def test_una_comparacion_de_orden_con_la_entrada_opcional_se_rechaza() -> None:
    # `discount_percentage <= 10` con el descuento opcional: en Python, None <= 10 lanza TypeError.
    pim = _con_condicion(pim_gimnasio(), 1, "precondiciones", "phone <> '' and full_name <> ''")
    PIMArtifact.model_validate(pim)  # `null <> ''` es verdadero en OCL
    pim["operaciones"][0]["entradas"].append(_entrada("discount", "decimal", obligatorio=False))
    pim["operaciones"][0]["precondiciones"].append(_cond("Descuento maximo.", "discount <= 10"))
    with pytest.raises(ValidationError, match=r"«discount <= 10» es falsa cuando 'discount' llega vacia"):
        PIMArtifact.model_validate(pim)


@pytest.mark.parametrize("ocl", [
    "status = null or status = 'activo' or status = 'inactivo'",
    "status <> null implies (status = 'activo' or status = 'inactivo')",
    "true",
])
def test_una_condicion_que_admite_la_entrada_vacia_se_acepta(ocl: str) -> None:
    PIMArtifact.model_validate(_con_condicion(pim_gimnasio(), 2, "precondiciones", ocl))


def test_asignar_la_entrada_opcional_no_se_rechaza() -> None:
    # `self.phone = phone`: el motor asigna solo si la entrada llega (actualizacion parcial).
    pim = pim_gimnasio()
    pim["operaciones"][0]["postcondiciones"] = [_cond("Queda con su telefono.", "self.phone = phone")]
    PIMArtifact.model_validate(pim)


def test_una_entrada_obligatoria_no_se_juzga() -> None:
    pim = _con_condicion(pim_gimnasio(), 2, "precondiciones", "status = 'activo' or status = 'inactivo'")
    pim["operaciones"][1]["entradas"][0]["obligatorio"] = True
    pim["operaciones"][1]["postcondiciones"] = [_cond("Los del estado.", "result->forAll(c | c.status = status)")]
    PIMArtifact.model_validate(pim)


def _cuerpo(pim: dict[str, Any], operacion: str) -> str:
    psm, _ = pim_a_psm(pim)
    derivacion = derivar_cuerpos(psm, pim)
    return next(c["codigo"] for c in derivacion.cuerpos if c["origen_pim"] == operacion)


def test_el_listado_con_filtro_opcional_se_deriva_sin_llm_y_lista_todos() -> None:
    codigo = _cuerpo(pim_gimnasio(), "OP-02")
    # Sin filtro ni se rechaza la peticion ni se vacia la lista.
    assert "if not (status is None or status == 'activo' or status == 'inactivo'):" in codigo
    assert "if status is None or elemento.status == status]" in codigo


def test_los_clientes_distintos_se_derivan_sin_llm() -> None:
    codigo = _cuerpo(pim_gimnasio(), "OP-03")
    assert '"distinct_clients": len([cl for cl in' in codigo
    assert "any(c.client_id == cl.id" in codigo


# --------------------------------------------------------------------------
# Conteos de distintos
# --------------------------------------------------------------------------


def test_contar_con_collect_se_rechaza() -> None:
    ocl = (
        "result.distinct_clients = check_in.allInstances()->select(c | c.check_in_datetime >= start_date)"
        "->collect(c | c.client)->size()"
    )
    with pytest.raises(ValidationError, match=r"->collect\(\.\.\.\)->size\(\), que no quita los repetidos"):
        PIMArtifact.model_validate(_con_condicion(pim_gimnasio(), 3, "postcondiciones", ocl))


def test_sumar_con_collect_se_acepta() -> None:
    # `collect(...)->sum()` es el total de una columna: no tiene que ver con repetidos.
    pim = pim_gimnasio()
    pim["operaciones"][2]["resultado"].append(
        {"nombre": "total_visits", "tipo_logico": "entero", "descripcion": "Entradas en el rango."}
    )
    pim["operaciones"][2]["postcondiciones"].append(_cond(
        "Entradas del rango.",
        "result.total_visits = check_in.allInstances()->select(c | c.check_in_datetime >= start_date "
        "and c.check_in_datetime <= end_date)->size()",
    ))
    PIMArtifact.model_validate(pim)


# --------------------------------------------------------------------------
# Rutas de los cambios de estado
# --------------------------------------------------------------------------


def _con_actualizaciones(pim: dict[str, Any]) -> dict[str, Any]:
    pim = copy.deepcopy(pim)
    pim["operaciones"] += [
        _op(4, "update_client_contact_data", "client", "actualizacion",
            [_entrada("id", "referencia"), _entrada("full_name", "texto"), _entrada("phone", "texto", obligatorio=False)],
            [_cond("El nombre no queda vacio.", "full_name <> ''")],
            [_cond("Queda con los datos nuevos.", "self.full_name = full_name and self.phone = phone")]),
        _op(5, "deactivate_client", "client", "actualizacion", [_entrada("id", "referencia")],
            [_cond("Esta activo.", "self.status = 'activo'")],
            [_cond("Queda inactivo.", "self.status = 'inactivo'")]),
        _op(6, "activate_client", "client", "actualizacion", [_entrada("id", "referencia")],
            [_cond("Esta inactivo.", "self.status = 'inactivo'")],
            [_cond("Queda activo.", "self.status = 'activo'")]),
    ]
    return pim


def test_un_cambio_de_estado_lleva_su_verbo_en_la_ruta() -> None:
    psm, _ = pim_a_psm(_con_actualizaciones(pim_gimnasio()))
    rutas = {r["origen_pim"]: (r["metodo"], r["ruta"]) for r in psm["rutas"]}
    # La actualizacion de datos sigue en el recurso; los cambios de estado, no.
    assert rutas["OP-04"] == ("PATCH", "/clients/{id}")
    assert rutas["OP-05"] == ("PUT", "/clients/{id}/deactivate")
    assert rutas["OP-06"] == ("PUT", "/clients/{id}/activate")


def test_el_verbo_quita_el_nombre_de_la_entidad_aunque_tenga_varias_palabras() -> None:
    from services.transformaciones.pim_a_psm import verbo_de

    assert verbo_de({"nombre": "cancel_sale_line"}, {"identificador": "sale_line"}) == "cancel"
    assert verbo_de({"nombre": "close_cash_register_day"}, {"identificador": "cash_register"}) == "close-day"
    assert verbo_de({"nombre": "client"}, {"identificador": "client"}) == "client"


# --------------------------------------------------------------------------
# Busqueda por parte del texto
# --------------------------------------------------------------------------


def _con_busqueda(pim: dict[str, Any], coincidencia: str | None, post: str = "true",
                  descripcion: str = "Nombre, o parte del nombre, del cliente.") -> dict[str, Any]:
    pim = copy.deepcopy(pim)
    entrada = {**_entrada("full_name", "texto"), "descripcion": descripcion}
    if coincidencia:
        entrada["coincidencia"] = coincidencia
    pim["operaciones"].append(_op(
        4, "search_clients_by_name", "client", "listado", [entrada],
        [_cond("Se indica un nombre.", "full_name <> ''")],
        [_cond("Los clientes cuyo nombre contiene el buscado.", post)],
        salida_es_coleccion=True,
    ))
    return pim


def test_una_busqueda_por_parte_del_nombre_se_deriva_sin_distinguir_mayusculas() -> None:
    pim = _con_busqueda(pim_gimnasio(), "contiene")
    PIMArtifact.model_validate(pim)
    codigo = _cuerpo(pim, "OP-04")
    assert "full_name.casefold() in (elemento.full_name or '').casefold()" in codigo
    assert "filter_by(full_name=" not in codigo


def test_la_busqueda_contiene_funciona_sobre_los_datos() -> None:
    # La condicion de la plantilla, evaluada como la evalua el cuerpo generado.
    full_name = "ana"
    nombres = ["Mariana Lopez", "ANA Perez", "Luis Vera", None]
    hallados = [n for n in nombres if full_name is None or full_name.casefold() in (n or "").casefold()]
    assert hallados == ["Mariana Lopez", "ANA Perez"]


def test_la_descripcion_de_parte_del_nombre_sin_contiene_se_rechaza() -> None:
    pim = _con_busqueda(pim_gimnasio(), None, post="result->forAll(c | c.full_name = full_name)")
    with pytest.raises(ValidationError, match=r"busca por una parte del texto .*declara coincidencia 'contiene'"):
        PIMArtifact.model_validate(pim)


def test_contiene_con_la_igualdad_en_el_ocl_se_rechaza() -> None:
    pim = _con_busqueda(pim_gimnasio(), "contiene", post="result->forAll(c | c.full_name = full_name)")
    with pytest.raises(ValidationError, match=r"exige que 'full_name' sea igual"):
        PIMArtifact.model_validate(pim)


def test_contiene_fuera_de_un_listado_se_rechaza() -> None:
    pim = _con_busqueda(pim_gimnasio(), "contiene")
    pim["operaciones"][-1].update(naturaleza="consulta", salida_es_coleccion=False)
    with pytest.raises(ValidationError, match=r"solo vale en un listado"):
        PIMArtifact.model_validate(pim)


def test_contiene_en_una_entrada_que_no_es_texto_se_rechaza() -> None:
    with pytest.raises(ValidationError, match=r"sin ser de tipo 'texto'"):
        PIMArtifact.model_validate(_con_busqueda(
            {**pim_gimnasio()}, None,
        ) | {"operaciones": pim_gimnasio()["operaciones"] + [_op(
            4, "list_clients_by_status", "client", "listado",
            [{**_entrada("status", "enumeracion"), "coincidencia": "contiene"}],
            [_cond("Siempre.", "true")], [_cond("Todos.", "true")], salida_es_coleccion=True,
        )]})


def test_una_busqueda_exacta_sigue_igual() -> None:
    pim = _con_busqueda(pim_gimnasio(), None, post="result->forAll(c | c.full_name = full_name)",
                        descripcion="Nombre completo del cliente.")
    PIMArtifact.model_validate(pim)
    assert "full_name=full_name" in _cuerpo(pim, "OP-04").replace(" ", "")


# --------------------------------------------------------------------------
# Frontera: el negocio entero fuera del alcance
# --------------------------------------------------------------------------

from graph.pipeline import build_layer_registry  # noqa: E402
from graph.revision import AVISO_FUERA_DE_ALCANCE  # noqa: E402
from schemas.layers.requisitos import RequisitosArtifact, contexto_requisitos  # noqa: E402
from schemas.state import RunStatus  # noqa: E402
from tests.dobles import LLMPorCapa  # noqa: E402
from tests.fixtures.artefactos import cim_valido, requisitos_validos  # noqa: E402
from tests.test_api import repo as repo_api  # noqa: E402, F401
from tests.test_revision import RUN, Sesion, repo  # noqa: E402, F401

_FUERA = {
    "en_alcance": False,
    "actividad": "gimnasio",
    "motivo": "Un gimnasio administra socios y entradas; el sistema genera gestion comercial (ventas e inventario).",
}


def _lista_fuera() -> dict[str, Any]:
    return {**requisitos_validos(), "alcance_del_negocio": _FUERA}


def test_el_agente_siempre_dice_si_el_negocio_esta_en_el_alcance() -> None:
    sin_alcance = {k: v for k, v in requisitos_validos().items() if k != "alcance_del_negocio"}
    with pytest.raises(ValidationError, match=r"Falta 'alcance_del_negocio'"):
        RequisitosArtifact.model_validate(sin_alcance, context=contexto_requisitos("texto del negocio"))
    # Las listas anteriores a M6a y las ediciones del usuario validan sin el.
    RequisitosArtifact.model_validate(sin_alcance)
    RequisitosArtifact.model_validate(
        sin_alcance, context={**contexto_requisitos("texto del negocio"), "edicion_humana": True}
    )


def test_fuera_del_alcance_exige_el_motivo() -> None:
    lista = {**requisitos_validos(), "alcance_del_negocio": {"en_alcance": False, "actividad": "gimnasio"}}
    with pytest.raises(ValidationError, match=r"explica en 'motivo' por que"):
        RequisitosArtifact.model_validate(lista)
    assert RequisitosArtifact.model_validate(_lista_fuera()).fuera_del_alcance


def test_seguir_con_un_negocio_fuera_del_alcance_lo_decide_el_usuario(repo) -> None:  # noqa: F811
    motor = LLMPorCapa({"CIMArtifact": [cim_valido()], "RequisitosArtifact": [_lista_fuera()]})
    sesion = Sesion(motor, build_layer_registry(macro_qa=False))

    final = sesion.arrancar()
    assert repo.runs[RUN]["revision_pendiente"]["capa"] == "REQUISITOS"

    # Aprobar sin confirmar no avanza: la revision sigue abierta con el aviso.
    final = sesion.decidir(decision="aprobar")
    assert final["status"] is RunStatus.WAITING_REVIEW
    assert repo.runs[RUN]["revision_pendiente"]["capa"] == "REQUISITOS"
    assert repo.runs[RUN]["revision_pendiente"]["errores"] == AVISO_FUERA_DE_ALCANCE

    # Con la confirmacion avanza, y la decision queda escrita.
    final = sesion.decidir(decision="aprobar", acepta_fuera_de_alcance=True)
    assert repo.runs[RUN]["revision_pendiente"]["capa"] == "CIM"
    assert final["revisiones"][0]["acepta_fuera_de_alcance"] is True


def test_un_negocio_en_el_alcance_se_aprueba_como_siempre(repo) -> None:  # noqa: F811
    motor = LLMPorCapa({"CIMArtifact": [cim_valido()]})
    sesion = Sesion(motor, build_layer_registry(macro_qa=False))
    sesion.arrancar()
    final = sesion.decidir(decision="aprobar")
    assert repo.runs[RUN]["revision_pendiente"]["capa"] == "CIM"
    assert "acepta_fuera_de_alcance" not in final["revisiones"][0]


def test_la_api_pide_confirmar_un_negocio_fuera_del_alcance(repo_api) -> None:
    import functools

    from fastapi.testclient import TestClient
    from langgraph.checkpoint.memory import InMemorySaver

    from api.ejecuciones import GestorEjecuciones
    from api.main import create_app
    from graph.pipeline import reanudar_pipeline, run_pipeline
    from tests.test_api import _respuestas

    motor = LLMPorCapa({**_respuestas(), "RequisitosArtifact": [_lista_fuera()]})
    registro = build_layer_registry(macro_qa=False)
    app = create_app(lambda: GestorEjecuciones(
        1,
        ejecutor=functools.partial(run_pipeline, llm=motor, registro=registro),
        reanudador=functools.partial(reanudar_pipeline, llm=motor, registro=registro),
        checkpointer=InMemorySaver(),
    ))
    with TestClient(app) as cliente:
        _confirmar_por_http(cliente)


def _confirmar_por_http(cliente: Any) -> None:
    from tests.test_api_revision import _esperar, _lanzar

    run_id = _lanzar(cliente)
    _esperar(cliente, run_id, RunStatus.WAITING_REVIEW.value)

    respuesta = cliente.post(f"/runs/{run_id}/revision", json={"decision": "aprobar"})
    assert respuesta.status_code == 409
    assert "fuera del alcance" in respuesta.json()["detail"]

    respuesta = cliente.post(
        f"/runs/{run_id}/revision", json={"decision": "aprobar", "acepta_fuera_de_alcance": True}
    )
    assert respuesta.status_code == 202, respuesta.text
    resumen = _esperar(cliente, run_id, RunStatus.WAITING_REVIEW.value)
    assert resumen["revision_pendiente"]["capa"] == "CIM"


# --------------------------------------------------------------------------
# Instrumento: un reporte que cuenta lo creado hoy no consulta otra fecha
# --------------------------------------------------------------------------


def _problemas_del_reporte(desde: str, hasta: str, esperado: int, hoy: str | None = "2026-10-19") -> list[str]:
    from schemas.layers.aceptacion import Escenario, problemas_del_escenario

    pim = pim_gimnasio()
    psm, _ = pim_a_psm(pim)
    escenario = Escenario.model_validate({
        "historia": "HU-05", "criterio": 1,
        "dado": "Ana entro al gimnasio.", "cuando": "Pido el reporte.", "entonces": "Cuenta a Ana.",
        "pasos": [
            {"operacion": "OP-01", "entradas": {"full_name": "Ana", "identification_number": "0102"}, "espera": "exito"},
            {"operacion": "OP-03", "entradas": {"start_date": desde, "end_date": hasta}, "espera": "exito",
             "campos_esperados": {"distinct_clients": esperado}},
        ],
    })
    return problemas_del_escenario(escenario, {"pim": pim, "psm": psm, "hoy": hoy})


def test_un_reporte_de_otra_fecha_que_espera_lo_creado_hoy_se_rechaza() -> None:
    # La corrida del gimnasio: entrada registrada hoy, reporte pedido para el 2024-05-10.
    problemas = _problemas_del_reporte("2024-05-10", "2024-05-10", 1)
    assert len(problemas) == 1
    assert "la fecha de hoy (2026-10-19)" in problemas[0]


@pytest.mark.parametrize("desde, hasta, esperado, hoy", [
    ("2026-10-19", "2026-10-19", 1, "2026-10-19"),  # el dia de hoy
    ("2026-10-01", "2026-10-31", 1, "2026-10-19"),  # un rango que incluye hoy
    ("2024-05-10", "2024-05-10", 0, "2026-10-19"),  # un periodo sin datos: espera cero
    ("2024-05-10", "2024-05-10", 1, None),          # sin la fecha de hoy no se juzga
])
def test_un_reporte_coherente_con_hoy_se_acepta(desde: str, hasta: str, esperado: int, hoy: str | None) -> None:
    assert _problemas_del_reporte(desde, hasta, esperado, hoy) == []


def test_buscar_una_referencia_opcional_entre_las_instancias_la_exige() -> None:
    # kardex (M5): «si se indica un cliente, debe existir» sin admitir que no se indique.
    pim = pim_gimnasio()
    pim["operaciones"][1]["entradas"].append(_entrada("client_id", "referencia", obligatorio=False))
    pim["operaciones"][1]["precondiciones"] = [_cond("El cliente existe.", "client.allInstances()->exists(c | c = client_id)")]
    with pytest.raises(ValidationError, match=r"es falsa cuando 'client_id' llega vacia"):
        PIMArtifact.model_validate(pim)
    pim["operaciones"][1]["precondiciones"][0]["ocl"] = "client_id = null or client.allInstances()->exists(c | c = client_id)"
    PIMArtifact.model_validate(pim)
