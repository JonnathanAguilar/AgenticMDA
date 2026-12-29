"""Pruebas del CIM en dos pasos (ADR-027) y de los RF/RNF del CIM (ADR-025), sin red."""

from __future__ import annotations

import copy
from typing import Any

import pytest
from pydantic import ValidationError

from agents.arq_agent import proyectar_cim
from agents.cim_agent import build_user_prompt as cim_build_user_prompt
from agents.prompts import juego_generico, paquete_generico, validar_piezas, PromptInvalido
from agents.requisitos_agent import requisitos_aclarados
from graph.pipeline import build_graph, build_layer_registry, validar_artefacto
from schemas.layers.aclaraciones import bloque_aclaraciones
from schemas.layers.arquitectura import DecisionArquitectonica, contexto_arquitectura
from schemas.layers.cim import (
    CIMArtifact,
    ModeloNegocio,
    cambios_en_requisitos,
    contexto_cim,
    desensamblar_cim,
    ensamblar_cim,
    requisitos_de_cim,
)
from schemas.layers.requisitos import RequisitosArtifact
from schemas.state import LayerName, RunStatus
from tests.dobles import LLMPorCapa
from tests.fixtures.artefactos import (
    arq_valido,
    cim_valido,
    negocio_valido,
    pim_valido,
    requisitos_validos,
)
from tests.test_revision import RUN, Sesion, repo  # noqa: F401  (fixture)


def con_preguntas() -> dict[str, Any]:
    datos = requisitos_validos()
    datos["preguntas"] = [
        {
            "identificador": "PA-01",
            "tema": "calidad",
            "pregunta": "Cuantas cajas cobran a la vez en las horas de mayor venta?",
            "motivo": "Define el rendimiento que el sistema debe sostener.",
            "opciones_sugeridas": ["Una", "Dos o tres", "Mas de tres"],
            "afecta": ["RF-01"],
            "respuesta": None,
        },
        {
            "identificador": "PA-02",
            "tema": "actores",
            "pregunta": "El cajero puede anular una factura o solo el dueno?",
            "motivo": "El texto no dice quien autoriza las anulaciones.",
            "opciones_sugeridas": [],
            "afecta": ["RF-02"],
            "respuesta": None,
        },
    ]
    return datos


def respondidas() -> dict[str, Any]:
    datos = con_preguntas()
    datos["preguntas"][0]["respuesta"] = "Dos cajas"
    datos["preguntas"][1]["respuesta"] = "   "  # omitida
    return datos


# --------------------------------------------------------------------------
# Primer paso: la lista de requisitos
# --------------------------------------------------------------------------


def test_la_lista_de_referencia_es_valida() -> None:
    lista = RequisitosArtifact.model_validate(con_preguntas())
    assert [rf.identificador for rf in lista.requisitos_funcionales] == ["RF-01", "RF-02"]
    assert lista.requisitos_no_funcionales[0].categoria.value == "seguridad"


def test_las_preguntas_son_opcionales() -> None:
    datos = requisitos_validos()
    del datos["preguntas"]
    assert RequisitosArtifact.model_validate(datos).preguntas == []


@pytest.mark.parametrize("seccion", ["requisitos_funcionales", "requisitos_no_funcionales"])
def test_la_lista_exige_requisitos(seccion: str) -> None:
    datos = requisitos_validos()
    datos[seccion] = []
    with pytest.raises(ValidationError):
        RequisitosArtifact.model_validate(datos)


def test_todo_requisito_funcional_tiene_criterios_de_aceptacion() -> None:
    datos = requisitos_validos()
    datos["requisitos_funcionales"][0]["criterios_aceptacion"] = []
    with pytest.raises(ValidationError, match="criterios_aceptacion"):
        RequisitosArtifact.model_validate(datos)


def test_un_criterio_en_blanco_no_sirve() -> None:
    datos = requisitos_validos()
    datos["requisitos_funcionales"][1]["criterios_aceptacion"].append("   ")
    with pytest.raises(ValidationError, match="RF-02"):
        RequisitosArtifact.model_validate(datos)


@pytest.mark.parametrize(
    ("seccion", "identificador"),
    [("requisitos_funcionales", "RF-01"), ("requisitos_no_funcionales", "RNF-01"), ("preguntas", "PA-01")],
)
def test_los_identificadores_no_se_repiten(seccion: str, identificador: str) -> None:
    datos = con_preguntas()
    datos[seccion].append(copy.deepcopy(datos[seccion][0]))
    with pytest.raises(ValidationError, match=identificador):
        RequisitosArtifact.model_validate(datos)


def test_la_categoria_debe_ser_de_iso_25010() -> None:
    datos = requisitos_validos()
    datos["requisitos_no_funcionales"][0]["categoria"] = "escalabilidad_infinita"
    with pytest.raises(ValidationError):
        RequisitosArtifact.model_validate(datos)


def test_editar_la_lista_pasa_el_micro_qa() -> None:
    """Agregar, editar y borrar requisitos es una edicion como cualquier otra."""
    datos = respondidas()
    datos["requisitos_funcionales"][1]["enunciado"] = "El sistema debe permitir anular facturas."
    datos["requisitos_funcionales"].append(
        {
            "identificador": "RF-03",
            "enunciado": "El sistema debe registrar clientes frecuentes.",
            "criterios_aceptacion": ["Un cliente registrado aparece al buscarlo por su cedula"],
        }
    )
    del datos["requisitos_funcionales"][0]
    valido, error = validar_artefacto(LayerName.REQUISITOS, datos, {})
    assert error is None
    assert [rf["identificador"] for rf in valido["requisitos_funcionales"]] == ["RF-02", "RF-03"]


# --------------------------------------------------------------------------
# Las dudas y sus respuestas
# --------------------------------------------------------------------------


def test_solo_las_respuestas_no_vacias_llegan_al_cim() -> None:
    bloque = bloque_aclaraciones(respondidas())
    assert "Dos cajas" in bloque
    assert "anular" not in bloque
    assert bloque_aclaraciones(con_preguntas()) == ""


def test_sin_respuestas_el_cim_lee_el_texto_original() -> None:
    estado: dict[str, Any] = {"nl_requirements": "  Vendo abarrotes.  "}
    assert requisitos_aclarados(estado) == "Vendo abarrotes."
    estado["requisitos"] = respondidas()
    assert requisitos_aclarados(estado).startswith("Vendo abarrotes.\n\nAclaraciones del usuario")


# --------------------------------------------------------------------------
# Segundo paso: el modelo del negocio sobre la lista aprobada
# --------------------------------------------------------------------------


def test_el_modelo_del_negocio_valida_contra_la_lista() -> None:
    ModeloNegocio.model_validate(negocio_valido(), context=contexto_cim(requisitos_validos()))


def test_una_historia_no_puede_citar_un_requisito_no_aprobado() -> None:
    datos = negocio_valido()
    datos["historias_usuario"][0]["requisitos"] = ["RF-01", "RF-09"]
    with pytest.raises(ValidationError, match="RF-09"):
        ModeloNegocio.model_validate(datos, context=contexto_cim(requisitos_validos()))


def test_toda_historia_cita_al_menos_un_requisito() -> None:
    datos = negocio_valido()
    datos["historias_usuario"][0]["requisitos"] = []
    with pytest.raises(ValidationError, match="requisitos"):
        ModeloNegocio.model_validate(datos, context=contexto_cim(requisitos_validos()))


def test_todo_requisito_aprobado_tiene_una_historia() -> None:
    datos = negocio_valido()
    for historia in datos["historias_usuario"]:
        historia["requisitos"] = ["RF-01"]
    with pytest.raises(ValidationError, match="RF-02"):
        ModeloNegocio.model_validate(datos, context=contexto_cim(requisitos_validos()))


def test_ensamblar_da_el_cim_completo() -> None:
    cim = ensamblar_cim(negocio_valido(), requisitos_validos())
    assert cim == cim_valido()
    assert all("requisitos" not in h for h in cim["historias_usuario"])
    assert "preguntas" not in cim


def test_requisitos_de_cim_y_desensamblar_son_la_inversa_de_ensamblar() -> None:
    cim = ensamblar_cim(negocio_valido(), requisitos_validos())
    # El juicio del alcance del negocio (M6a) se decide en la revision de REQUISITOS y no pasa al CIM.
    lista = {k: v for k, v in requisitos_validos().items() if k != "alcance_del_negocio"}
    assert requisitos_de_cim(cim) == lista
    assert desensamblar_cim(cim) == negocio_valido()


def test_el_agente_cim_recibe_la_lista_sin_las_preguntas() -> None:
    peticion = cim_build_user_prompt("Vendo abarrotes.", respondidas(), paquete_generico(LayerName.CIM))
    assert "RF-01" in peticion and "criterios_aceptacion" in peticion
    assert "PA-01" not in peticion


def test_el_prompt_del_cim_exige_la_lista_aprobada() -> None:
    piezas = dict(paquete_generico(LayerName.CIM).piezas)
    piezas["user"] = "Modela {{ requisitos }}"
    with pytest.raises(PromptInvalido, match="aprobados"):
        validar_piezas(LayerName.CIM, piezas)


# --------------------------------------------------------------------------
# El CIM completo
# --------------------------------------------------------------------------


def test_el_cim_exige_criterios_y_historias_en_cada_requisito() -> None:
    for campo in ("criterios_aceptacion", "historias"):
        datos = cim_valido()
        datos["requisitos_funcionales"][0][campo] = []
        with pytest.raises(ValidationError, match=campo):
            CIMArtifact.model_validate(datos)


def test_un_requisito_no_puede_citar_una_historia_inexistente() -> None:
    datos = cim_valido()
    datos["requisitos_funcionales"][0]["historias"] = ["HU-01", "HU-09"]
    with pytest.raises(ValidationError, match="HU-09"):
        CIMArtifact.model_validate(datos)


def test_toda_historia_queda_cubierta_por_un_requisito() -> None:
    datos = cim_valido()
    datos["requisitos_funcionales"][1]["historias"] = ["HU-02"]
    with pytest.raises(ValidationError, match="HU-03"):
        CIMArtifact.model_validate(datos)


def test_en_el_cim_se_pueden_reasignar_las_historias() -> None:
    datos = cim_valido()
    datos["requisitos_funcionales"][0]["historias"] = ["HU-01", "HU-02"]
    CIMArtifact.model_validate(datos, context=contexto_cim(requisitos_validos()))


@pytest.mark.parametrize(
    ("cambio", "mensaje"),
    [
        (lambda d: d["requisitos_funcionales"][0].update(enunciado="El sistema debe vender fiado."), "RF-01 cambio"),
        (lambda d: d["requisitos_funcionales"][1]["criterios_aceptacion"].pop(), "RF-02 cambio"),
        (lambda d: d["requisitos_no_funcionales"][0].update(criterio_medible="2 segundos"), "RNF-01 cambio"),
        (lambda d: d["requisitos_no_funcionales"].clear() or d["requisitos_no_funcionales"].append(
            {"identificador": "RNF-02", "categoria": "usabilidad", "enunciado": "Facil de usar para el cajero."}
        ), "RNF-01 falta"),
    ],
)
def test_la_lista_aprobada_no_cambia_en_el_cim(cambio: Any, mensaje: str) -> None:
    datos = cim_valido()
    cambio(datos)
    with pytest.raises(ValidationError, match=mensaje):
        CIMArtifact.model_validate(datos, context=contexto_cim(requisitos_validos()))


def test_cambios_en_requisitos_detecta_un_requisito_nuevo() -> None:
    actuales = requisitos_validos()
    actuales["requisitos_funcionales"].append(
        {"identificador": "RF-03", "enunciado": "x" * 20, "criterios_aceptacion": ["y"]}
    )
    assert cambios_en_requisitos(requisitos_validos(), actuales) == ["RF-03 no estaba aprobado"]


def test_editar_el_cim_valida_contra_la_lista_de_la_ejecucion() -> None:
    datos = cim_valido()
    datos["requisitos_funcionales"][0]["enunciado"] = "El sistema debe vender fiado a los clientes."
    valido, error = validar_artefacto(LayerName.CIM, datos, {"REQUISITOS": requisitos_validos()})
    assert valido is None and "RF-01 cambio" in error


# --------------------------------------------------------------------------
# El agente arquitecto se apoya en los RNF
# --------------------------------------------------------------------------


def test_el_arquitecto_recibe_los_requisitos() -> None:
    proyeccion = proyectar_cim(cim_valido())
    assert proyeccion["requisitos_no_funcionales"][0]["identificador"] == "RNF-01"
    assert [rf["identificador"] for rf in proyeccion["requisitos_funcionales"]] == ["RF-01", "RF-02"]


def test_la_recomendacion_debe_citar_un_rnf() -> None:
    datos = arq_valido()
    datos["factores"] = [f for f in datos["factores"] if f["referencia"] != "RNF-01"]
    with pytest.raises(ValidationError, match="requisito no funcional"):
        DecisionArquitectonica.model_validate(
            datos, context=contexto_arquitectura(cim_valido(), pim_valido())
        )


def test_un_rnf_inexistente_no_se_puede_citar() -> None:
    datos = arq_valido()
    datos["factores"][-1]["referencia"] = "RNF-07"
    with pytest.raises(ValidationError, match="RNF-07"):
        DecisionArquitectonica.model_validate(
            datos, context=contexto_arquitectura(cim_valido(), pim_valido())
        )


# --------------------------------------------------------------------------
# En el grafo
# --------------------------------------------------------------------------


def test_los_requisitos_son_la_primera_capa_tambien_sin_revision() -> None:
    registro = build_layer_registry(macro_qa=False, prompts=juego_generico())
    assert [spec.layer for spec in registro[:2]] == [LayerName.REQUISITOS, LayerName.CIM]
    assert "requisitos_agente" in build_graph(registro=registro).nodes


def test_el_cim_se_guarda_ensamblado(repo) -> None:  # noqa: F811
    motor = LLMPorCapa(
        {"RequisitosArtifact": [requisitos_validos()], "ModeloNegocio": [negocio_valido()]}
    )
    registro = build_layer_registry(macro_qa=False, prompts=juego_generico())[:2]
    sesion = Sesion(motor, registro)

    sesion.arrancar()
    final = sesion.decidir(decision="aprobar")
    assert repo.runs[RUN]["revision_pendiente"]["capa"] == "CIM"
    assert final["cim"] == cim_valido()
    assert repo.runs[RUN]["artifacts"]["CIM"] == cim_valido()


def test_el_cim_no_puede_alterar_la_lista_aprobada(repo) -> None:  # noqa: F811
    """La edicion del revisor en el segundo paso tampoco puede cambiar la lista."""
    motor = LLMPorCapa(
        {"RequisitosArtifact": [requisitos_validos()], "ModeloNegocio": [negocio_valido()]}
    )
    sesion = Sesion(motor, build_layer_registry(macro_qa=False, prompts=juego_generico())[:2])
    sesion.arrancar()
    sesion.decidir(decision="aprobar")

    editado = cim_valido()
    del editado["requisitos_funcionales"][1]
    editado["requisitos_funcionales"][0]["historias"] = ["HU-01", "HU-02", "HU-03"]
    final = sesion.decidir(decision="editar", artefacto=editado)
    assert final["status"] is RunStatus.WAITING_REVIEW
    assert "RF-02 falta" in repo.runs[RUN]["revision_pendiente"]["errores"]


def test_regenerar_el_cim_parte_del_modelo_del_negocio(repo) -> None:  # noqa: F811
    """El agente recibe su punto de partida en la forma que genera: historias con RF."""
    motor = LLMPorCapa(
        {"RequisitosArtifact": [requisitos_validos()], "ModeloNegocio": [negocio_valido()] * 2}
    )
    sesion = Sesion(motor, build_layer_registry(macro_qa=False, prompts=juego_generico())[:2])
    sesion.arrancar()
    sesion.decidir(decision="aprobar")
    final = sesion.decidir(decision="regenerar", comentario="Agrega al proveedor")

    peticion = str(motor.invocaciones_de("ModeloNegocio")[1][-1].content)
    partida = peticion.split("```json")[1]
    assert '"requisitos": [' in partida and '"requisitos_funcionales"' not in partida
    assert final["cim"] == cim_valido()


def test_la_lista_editada_y_las_respuestas_llegan_al_cim(repo) -> None:  # noqa: F811
    motor = LLMPorCapa(
        {"RequisitosArtifact": [con_preguntas()], "ModeloNegocio": [negocio_valido()]}
    )
    registro = build_layer_registry(macro_qa=False, prompts=juego_generico())[:2]
    sesion = Sesion(motor, registro)

    final = sesion.arrancar()
    assert final["status"] is RunStatus.WAITING_REVIEW
    assert repo.runs[RUN]["revision_pendiente"]["capa"] == "REQUISITOS"
    assert final["requisitos"]["preguntas"][0]["respuesta"] is None

    editada = respondidas()
    editada["requisitos_funcionales"][0]["criterios_aceptacion"].append(
        "La factura muestra el numero de caja que la emitio"
    )
    final = sesion.decidir(decision="editar", artefacto=editada)
    assert repo.runs[RUN]["revision_pendiente"]["capa"] == "CIM"
    assert final["requisitos"]["preguntas"][0]["respuesta"] == "Dos cajas"

    peticion = str(motor.invocaciones_de("ModeloNegocio")[0][-1].content)
    assert "Aclaraciones del usuario" in peticion and "Dos cajas" in peticion
    assert "numero de caja" in peticion
    assert final["cim"]["requisitos_funcionales"][0]["criterios_aceptacion"][-1].startswith(
        "La factura muestra"
    )
