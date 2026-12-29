"""Frontera de alcance: lo que el negocio pide y el sistema no hace (REQUISITOS y CIM)."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from agents.cim_agent import proyectar_requisitos
from graph.pipeline import validar_artefacto
from schemas.layers.cim import (
    CIMArtifact,
    contexto_cim,
    desensamblar_cim,
    ensamblar_cim,
    requisitos_de_cim,
)
from schemas.layers.requisitos import (
    CategoriaExclusion,
    RequisitosArtifact,
    contexto_requisitos,
)
from schemas.state import LayerName
from tests.fixtures.artefactos import cim_valido, negocio_valido, requisitos_validos

TEXTO = (
    "Necesito registrar las ventas y generar facturas electrónicas. "
    "Que el sistema envíe la factura al SRI y me avise por WhatsApp."
)


def _exclusion(identificador: str = "FA-01", cita: str = "envíe la factura al SRI") -> dict[str, Any]:
    return {
        "identificador": identificador,
        "cita": cita,
        "categoria": "integracion_externa",
        "motivo": "Conectarse con el SRI es una integración con otro sistema.",
        "alternativa": "La factura queda completa en el sistema.",
    }


def _requisitos(*exclusiones: dict[str, Any]) -> dict[str, Any]:
    return {**requisitos_validos(), "fuera_de_alcance": list(exclusiones)}


def test_la_lista_sin_frontera_sigue_siendo_valida() -> None:
    assert RequisitosArtifact.model_validate(requisitos_validos()).fuera_de_alcance == []


def test_una_exclusion_que_cita_el_texto_es_valida() -> None:
    lista = RequisitosArtifact.model_validate(_requisitos(_exclusion()), context=contexto_requisitos(TEXTO))
    assert lista.fuera_de_alcance[0].categoria is CategoriaExclusion.INTEGRACION_EXTERNA


def test_la_cita_no_distingue_mayusculas_espacios_ni_comillas() -> None:
    cita = '«ENVÍE  la factura\nal SRI».'
    RequisitosArtifact.model_validate(_requisitos(_exclusion(cita=cita)), context=contexto_requisitos(TEXTO))


def test_una_exclusion_inventada_no_pasa_el_micro_qa() -> None:
    with pytest.raises(ValidationError, match="no estan en el texto del negocio"):
        RequisitosArtifact.model_validate(
            _requisitos(_exclusion(cita="cobrar con tarjeta de crédito")), context=contexto_requisitos(TEXTO)
        )


def test_sin_texto_o_en_una_edicion_humana_la_cita_no_se_comprueba() -> None:
    inventada = _requisitos(_exclusion(cita="cobrar con tarjeta de crédito"))
    RequisitosArtifact.model_validate(inventada)
    RequisitosArtifact.model_validate(inventada, context={**contexto_requisitos(TEXTO), "edicion_humana": True})
    # La API valida las ediciones sin el texto: la exclusion pedida en el chat pasa.
    valido, error = validar_artefacto(LayerName.REQUISITOS, inventada, {})
    assert error is None and valido["fuera_de_alcance"][0]["cita"] == "cobrar con tarjeta de crédito"


def test_las_exclusiones_no_repiten_identificador() -> None:
    with pytest.raises(ValidationError, match="fuera_de_alcance"):
        RequisitosArtifact.model_validate(_requisitos(_exclusion(), _exclusion(cita="por WhatsApp")))


def test_la_categoria_viene_del_catalogo() -> None:
    with pytest.raises(ValidationError, match="categoria"):
        RequisitosArtifact.model_validate(_requisitos({**_exclusion(), "categoria": "contabilidad"}))


# --------------------------------------------------------------------------
# La frontera viaja al CIM y no cambia en el segundo paso
# --------------------------------------------------------------------------


def test_el_cim_lleva_la_frontera_aprobada() -> None:
    requisitos = _requisitos(_exclusion())
    cim = ensamblar_cim(negocio_valido(), requisitos)
    assert cim["fuera_de_alcance"] == requisitos["fuera_de_alcance"]
    CIMArtifact.model_validate(cim, context=contexto_cim(requisitos))
    assert "fuera_de_alcance" not in desensamblar_cim(cim)
    assert requisitos_de_cim(cim)["fuera_de_alcance"] == requisitos["fuera_de_alcance"]


def test_la_frontera_no_se_cambia_en_el_modelo_del_negocio() -> None:
    requisitos = _requisitos(_exclusion())
    cim = ensamblar_cim(negocio_valido(), requisitos)
    cim["fuera_de_alcance"][0] = {**cim["fuera_de_alcance"][0], "motivo": "Otro motivo distinto del aprobado."}
    with pytest.raises(ValidationError, match="FA-01 cambio"):
        CIMArtifact.model_validate(cim, context=contexto_cim(requisitos))
    sin_frontera = {**cim, "fuera_de_alcance": []}
    with pytest.raises(ValidationError, match="FA-01 falta"):
        CIMArtifact.model_validate(sin_frontera, context=contexto_cim(requisitos))


def test_un_cim_anterior_sin_frontera_sigue_cargando() -> None:
    datos = cim_valido()
    datos.pop("fuera_de_alcance", None)
    assert CIMArtifact.model_validate(datos).fuera_de_alcance == []


def test_el_agente_cim_ve_la_frontera_para_no_modelarla() -> None:
    assert proyectar_requisitos(_requisitos(_exclusion()))["fuera_de_alcance"][0]["identificador"] == "FA-01"


# --------------------------------------------------------------------------
# Categorias de calidad de ISO/IEC 25010:2023
# --------------------------------------------------------------------------


def _rnf(categoria: str) -> dict[str, Any]:
    return {"identificador": "RNF-01", "categoria": categoria, "enunciado": "El cobro no debe tardar mucho."}


def test_las_categorias_son_las_nueve_de_iso_25010_2023() -> None:
    from schemas.layers.requisitos import CategoriaCalidad

    assert len(CategoriaCalidad) == 9


@pytest.mark.parametrize(
    ("valor", "esperada"),
    [
        ("eficiencia de desempeño", "eficiencia_de_desempeno"),
        ("Capacidad de Interacción", "capacidad_de_interaccion"),
        ("rendimiento", "eficiencia_de_desempeno"),
        ("usabilidad", "capacidad_de_interaccion"),
        ("portabilidad", "flexibilidad"),
        ("proteccion", "proteccion"),
    ],
)
def test_la_categoria_acepta_la_frase_y_los_nombres_de_2011(valor: str, esperada: str) -> None:
    from schemas.layers.requisitos import RequisitoNoFuncional

    assert RequisitoNoFuncional.model_validate(_rnf(valor)).categoria.value == esperada


def test_una_categoria_que_no_es_de_la_norma_se_rechaza() -> None:
    from schemas.layers.requisitos import RequisitoNoFuncional

    with pytest.raises(ValidationError, match="categoria"):
        RequisitoNoFuncional.model_validate(_rnf("escalabilidad"))


# --------------------------------------------------------------------------
# Preguntas trazadas a la lista (contra el anclaje a un numero fijo)
# --------------------------------------------------------------------------


def _pregunta(afecta: list[str], respuesta: str | None = None) -> dict[str, Any]:
    return {
        "identificador": "PA-01", "tema": "reglas", "pregunta": "¿Se puede vender sin existencia?",
        "motivo": "Cambia el criterio de la venta.", "opciones_sugeridas": [], "afecta": afecta, "respuesta": respuesta,
    }


def test_una_pregunta_del_agente_dice_que_requisito_cambiaria() -> None:
    RequisitosArtifact.model_validate(
        {**requisitos_validos(), "preguntas": [_pregunta(["RF-01"])]}, context=contexto_requisitos(TEXTO)
    )


@pytest.mark.parametrize(("afecta", "error"), [([], "no dice que requisito"), (["RF-99"], "no existen")])
def test_una_pregunta_sin_traza_es_relleno_y_no_pasa(afecta: list[str], error: str) -> None:
    with pytest.raises(ValidationError, match=error):
        RequisitosArtifact.model_validate(
            {**requisitos_validos(), "preguntas": [_pregunta(afecta)]}, context=contexto_requisitos(TEXTO)
        )


def test_respondidas_ediciones_y_artefactos_anteriores_no_exigen_traza() -> None:
    sin_traza = {**requisitos_validos(), "preguntas": [_pregunta([])]}
    RequisitosArtifact.model_validate(sin_traza)
    RequisitosArtifact.model_validate(sin_traza, context={**contexto_requisitos(TEXTO), "edicion_humana": True})
    respondida = {**requisitos_validos(), "preguntas": [_pregunta([], respuesta="No, nunca.")]}
    RequisitosArtifact.model_validate(respondida, context=contexto_requisitos(TEXTO))
