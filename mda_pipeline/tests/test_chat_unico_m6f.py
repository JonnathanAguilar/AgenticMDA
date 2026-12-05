"""Chat unico (M6f, ADR-050): todas las capas, acciones confirmables y narracion sin LLM."""

from __future__ import annotations

import copy
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from agents.editor_agent import CAPAS_CON_CHAT, PIEZAS_EDITOR_M6F, PIEZAS_EDITOR_V5, conversar, proyectar
from agents.prompts import paquete_generico, validar_piezas
from schemas.state import LayerName, RunStatus
from services.narracion import frase, narrar_decision, narrar_edicion, ruta_legible
from services.transformaciones.cim_a_pim import ensamblar_pim
from services.transformaciones.pim_a_psm import pim_a_psm
from tests.dobles import LLMPorCapa
from tests.fixtures.artefactos import arq_valido, pim_valido
from tests.test_api import RepositorioEnMemoria, repo  # noqa: F401
from tests.test_api_revision import _cliente, _esperar, _hasta_el_cim, _lanzar
from tests.test_cim_schema import cim_valido
from tests.test_reglas_m6a import pim_gimnasio

EDITOR = paquete_generico(LayerName.EDITOR)


def _aprobados() -> dict[str, Any]:
    cim = cim_valido()
    return {"CIM": cim, "PIM": ensamblar_pim(pim_valido(), cim)}


def _turno(capa: LayerName, artefacto: dict[str, Any], *respuestas: dict[str, Any], aprobados: dict[str, Any] | None = None):
    motor = LLMPorCapa({"PropuestaEditor": list(respuestas)})
    resultado = conversar(capa, artefacto, [], "cambia esto", aprobados if aprobados is not None else _aprobados(), EDITOR, llm=motor)
    return resultado, motor


def _atributo_de_texto(pim: dict[str, Any]) -> tuple[str, str]:
    for entidad in pim["entidades"]:
        for atributo in entidad["atributos"]:
            if atributo["tipo_logico"] == "texto":
                return entidad["identificador"], atributo["nombre"]
    raise AssertionError("el PIM de prueba no tiene atributos de texto")


# --------------------------------------------------------------------------
# Que puede hacer el chat en cada capa
# --------------------------------------------------------------------------


def test_hay_chat_en_todas_las_capas_que_se_revisan() -> None:
    assert set(CAPAS_CON_CHAT) == {
        LayerName.REQUISITOS, LayerName.CIM, LayerName.PIM, LayerName.ARQ,
        LayerName.PATRONES, LayerName.PSM, LayerName.CODE,
    }


def test_en_el_pim_un_renombre_lo_aplica_el_motor_y_se_narra() -> None:
    pim = _aprobados()["PIM"]
    entidad, viejo = _atributo_de_texto(pim)
    resultado, motor = _turno(LayerName.PIM, pim, {
        "respuesta": "Cambio el nombre.", "artefacto": None,
        "refactorizaciones": [{"entidad": entidad, "de": viejo, "a": f"{viejo}_nuevo"}],
    })
    assert resultado.valida, resultado.errores
    nombres = [a["nombre"] for e in resultado.propuesta["entidades"] if e["identificador"] == entidad for a in e["atributos"]]
    assert f"{viejo}_nuevo" in nombres and viejo not in nombres
    assert resultado.cambios[0] == f"Atributo '{entidad}.{viejo}' -> '{entidad}.{viejo}_nuevo'."
    assert motor.intentos_de("PropuestaEditor") == 1


def test_un_renombre_imposible_se_explica() -> None:
    pim = _aprobados()["PIM"]
    respuesta = {"respuesta": "Cambio el nombre.", "refactorizaciones": [{"entidad": "nadie", "de": "x", "a": "y"}]}
    resultado, _ = _turno(LayerName.PIM, pim, respuesta, respuesta)
    assert not resultado.valida and "No existe la entidad" in resultado.errores


def test_un_pim_que_ya_no_pasa_las_reglas_se_avisa_sin_reescribirlo() -> None:
    """Una corrida anterior a las reglas vigentes: el renombre no es la causa del rechazo."""
    pim = pim_gimnasio()
    pim["operaciones"][1]["precondiciones"][0]["ocl"] = "status = 'activo' or status = 'inactivo'"  # rechaza la entrada vacia
    aprobados = {"PIM": pim}
    respuesta = {"respuesta": "Cambio el nombre.", "refactorizaciones": [{"entidad": "client", "de": "phone", "a": "telefono"}]}
    resultado, motor = _turno(LayerName.PIM, pim, respuesta, respuesta, aprobados=aprobados)
    assert not resultado.valida and "ya no pasa las reglas" in resultado.respuesta
    assert motor.intentos_de("PropuestaEditor") == 1  # no se le pide al modelo que lo repare


def test_en_el_psm_solo_se_proponen_marcas_y_el_psm_se_deriva_de_nuevo() -> None:
    aprobados = _aprobados()
    psm = pim_a_psm(aprobados["PIM"])[0]
    tabla = psm["tablas"][0]
    columna = next(c for c in tabla["columnas"] if c["tipo_sql"] == "VARCHAR")
    clave = f"{tabla['origen_pim']}.{columna['nombre']}"
    resultado, _ = _turno(LayerName.PSM, psm, {
        "respuesta": "Amplio la columna.",
        "marcas": {"columnas": {clave: {"tipo_sql": "VARCHAR", "longitud": 300}}},
    }, aprobados=aprobados)
    assert resultado.valida, resultado.errores
    nueva = next(c for t in resultado.propuesta["tablas"] if t["nombre"] == tabla["nombre"] for c in t["columnas"] if c["nombre"] == columna["nombre"])
    assert nueva["longitud"] == 300
    assert resultado.cambios == [f"Fijaste el tipo de {clave} en VARCHAR(300)."]


def test_una_marca_sobre_una_columna_que_no_existe_se_rechaza() -> None:
    aprobados = _aprobados()
    psm = pim_a_psm(aprobados["PIM"])[0]
    respuesta = {"respuesta": "Listo.", "marcas": {"columnas": {"nadie.nada": {"tipo_sql": "TEXT"}}}}
    resultado, _ = _turno(LayerName.PSM, psm, respuesta, respuesta, aprobados=aprobados)
    assert not resultado.valida and "no corresponden" in resultado.errores


def test_en_el_psm_un_artefacto_completo_no_se_acepta() -> None:
    aprobados = _aprobados()
    psm = pim_a_psm(aprobados["PIM"])[0]
    otro = copy.deepcopy(psm)
    otro["tablas"] = otro["tablas"][:1]
    resultado, _ = _turno(LayerName.PSM, psm, {"respuesta": "Quite tablas.", "artefacto": otro}, aprobados=aprobados)
    assert resultado.propuesta is None


def test_en_el_codigo_regenerar_es_una_accion_que_se_confirma() -> None:
    resultado, _ = _turno(LayerName.CODE, {"archivos": [{"ruta": "app/main.py"}], "cuerpos": []}, {
        "respuesta": "Puedo pedir que se reescriba.", "accion": "regenerar",
    })
    assert resultado.propuesta is None
    # Sin comentario explicito, la instruccion es el mensaje del usuario.
    assert resultado.accion == {"tipo": "regenerar", "comentario": "cambia esto"}
    assert resultado.como_mensaje()["accion"]["tipo"] == "regenerar"


def test_aprobar_es_una_accion_y_no_cambia_nada() -> None:
    resultado, _ = _turno(LayerName.ARQ, arq_valido(), {
        "respuesta": "Perfecto, la apruebo cuando confirmes.", "accion": "aprobar", "artefacto": {"cualquier": "cosa"},
    })
    assert resultado.propuesta is None and resultado.accion == {"tipo": "aprobar", "comentario": None}


def test_una_accion_desconocida_se_ignora() -> None:
    resultado, _ = _turno(LayerName.ARQ, arq_valido(), {"respuesta": "Hecho.", "accion": "borrar_todo"})
    assert resultado.accion is None


def test_el_psm_y_el_codigo_llegan_proyectados_al_chat() -> None:
    psm = pim_a_psm(_aprobados()["PIM"])[0]
    proyectado = proyectar(LayerName.PSM, psm)
    assert set(proyectado) == {"marcas", "tablas", "rutas", "tacticas", "rnf_sin_tactica"}
    assert "modelo_logico" not in proyectado
    codigo = proyectar(LayerName.CODE, {"archivos": [{"ruta": "a.py", "contenido": "x" * 10_000}], "cuerpos": []})
    assert codigo == {"archivos": ["a.py"], "cuerpos": []}


def test_el_prompt_del_chat_unico_es_valido_y_usa_la_guia() -> None:
    validar_piezas(LayerName.EDITOR, PIEZAS_EDITOR_M6F)
    assert "{{ guia }}" in PIEZAS_EDITOR_M6F["user"]
    # Conserva la inspeccion de requisitos de la version 3 (17-oct).
    assert "INSPECCIÓN DE REQUISITOS" in PIEZAS_EDITOR_M6F["system"] and "{{ alcance }}" in PIEZAS_EDITOR_M6F["user"]


def test_la_version_5_admite_varias_respuestas_y_no_dice_lo_que_no_propone() -> None:
    validar_piezas(LayerName.EDITOR, PIEZAS_EDITOR_V5)
    sistema = PIEZAS_EDITOR_V5["system"]
    assert "una o varias de las 'preguntas'" in sistema and "anota igual las demás" in sistema
    assert "solo si va en tu propuesta" in sistema
    # Solo cambian esas dos reglas: lo demás es la versión 4.
    assert PIEZAS_EDITOR_V5["user"] == PIEZAS_EDITOR_M6F["user"]
    assert "INSPECCIÓN DE REQUISITOS" in sistema


# --------------------------------------------------------------------------
# Narracion sin LLM
# --------------------------------------------------------------------------


def test_la_ruta_se_lee_por_identificadores() -> None:
    assert ruta_legible("operaciones[identificador=OP-03].precondiciones[0].ocl") == "operaciones > OP-03 > precondiciones > 1 > ocl"


def test_un_renombre_manual_se_narra_como_refactorizacion() -> None:
    pim = pim_gimnasio()
    editado = copy.deepcopy(pim)
    editado["entidades"][0]["atributos"][3]["nombre"] = "estado"
    lineas = narrar_edicion(LayerName.PIM, pim, editado)
    assert lineas[0] == "Atributo 'client.status' -> 'client.estado'."
    assert any("Entrada 'status'" in l for l in lineas)
    # Lo que propagó el sistema no se vuelve a contar como cambio del usuario.
    assert not any(l.startswith(("Se agregó", "Se quitó", "Cambió")) for l in lineas)


def test_un_campo_vacio_completado_por_el_esquema_no_es_un_cambio() -> None:
    """Un PIM anterior a `coincidencia` o a `duenos`: validarlo los completa vacíos."""
    pim = pim_gimnasio()
    editado = copy.deepcopy(pim)
    for operacion in editado["operaciones"]:
        for entrada in operacion["entradas"]:
            entrada["coincidencia"] = None
    editado["acceso"] = {"duenos": {}}
    assert narrar_edicion(LayerName.PIM, pim, editado) == []


def test_un_renombre_con_otro_cambio_cuenta_los_dos() -> None:
    pim = pim_gimnasio()
    editado = copy.deepcopy(pim)
    editado["entidades"][0]["atributos"][3]["nombre"] = "estado"
    editado["entidades"][0]["descripcion"] = "Persona inscrita en el gimnasio, con su estado."
    lineas = narrar_edicion(LayerName.PIM, pim, editado)
    assert lineas[0] == "Atributo 'client.status' -> 'client.estado'."
    assert lineas[-1] == "Cambió la descripción de client."


def test_un_cambio_comun_se_narra_por_su_ruta() -> None:
    cim = cim_valido()
    editado = copy.deepcopy(cim)
    editado["resumen"] = "Otro resumen del negocio para la prueba."
    assert narrar_edicion(LayerName.CIM, cim, editado) == ["Cambió el resumen."]


@pytest.mark.parametrize(
    ("ruta", "tipo", "esperado"),
    [
        ("preguntas[identificador=PA-03].respuesta", "modificado", "Cambió la respuesta de PA-03."),
        ("requisitos_funcionales[identificador=RF-04].criterios_aceptacion[4]", "agregado",
         "Se agregó un criterio de aceptación a RF-04."),
        ("requisitos_funcionales[identificador=RF-04].criterios_aceptacion[1]", "modificado",
         "Cambió el criterio de aceptación n.º 2 de RF-04."),
        ("requisitos_funcionales[identificador=RF-07]", "agregado", "Se agregó RF-07 (requisitos funcionales)."),
        ("operaciones[identificador=OP-03].precondiciones[0].ocl", "modificado",
         "Cambió el OCL de la precondición n.º 1 de OP-03."),
        ("alcance_del_negocio.motivo", "modificado", "Cambió el motivo (alcance del negocio)."),
    ],
)
def test_cada_cambio_se_cuenta_respecto_del_elemento_que_el_usuario_reconoce(ruta: str, tipo: str, esperado: str) -> None:
    assert frase({"ruta": ruta, "tipo": tipo}) == esperado


def test_las_decisiones_se_narran() -> None:
    assert narrar_decision(LayerName.CIM, "aprobar") == "Aprobaste CIM."
    assert narrar_decision("PIM", "regenerar", "agrega el descuento") == "Pediste regenerar PIM: agrega el descuento"


# --------------------------------------------------------------------------
# Hilo unico por HTTP
# --------------------------------------------------------------------------


def test_cada_decision_queda_en_el_hilo_unico(repo: RepositorioEnMemoria) -> None:  # noqa: F811
    with _cliente(InMemorySaver()) as cliente:
        run_id = _lanzar(cliente)
        _hasta_el_cim(cliente, run_id)
        cim = cim_valido()
        cim["resumen"] = "Resumen corregido por el revisor humano del negocio."
        respuesta = cliente.post(f"/runs/{run_id}/revision", json={"decision": "editar", "artefacto": cim})
        assert respuesta.status_code == 202, respuesta.text
        _esperar(cliente, run_id, RunStatus.WAITING_REVIEW.value)
        hilo = cliente.get(f"/runs/{run_id}/chat").json()
        cliente.post(f"/runs/{run_id}/cancel")

    sistema = [m for m in hilo["mensajes"] if m["rol"] == "sistema"]
    assert [(m["capa"], m["decision"]) for m in sistema] == [("REQUISITOS", "aprobar"), ("CIM", "editar")]
    assert sistema[1]["texto"] == "Editaste CIM y la aprobaste."
    assert "Cambió el resumen." in sistema[1]["cambios"]
    assert hilo["capa_en_revision"] == "PIM"
