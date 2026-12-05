"""Cambios incrementales del PIM (ADR-049)."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from agents.code_agent import cuerpos_heredables, generar_candidato, huella_de_contrato, puntos_para_el_modelo
from agents.prompts import paquete_generico
from graph.pipeline import build_layer_registry, run_pipeline
from schemas.layers.pim import PIMArtifact
from schemas.state import LayerName, RunStatus
from services.transformaciones.pim_a_psm import pim_a_psm
from services.transformaciones.refactorizar import (
    RefactorizacionInvalida,
    detectar_renombres,
    propagar_renombres,
    renombrar_atributo,
    renombrar_en_marcas,
)
from tests.dobles import LLMPorCapa
from tests.fixtures import cargar_caso
from tests.fixtures.artefactos import cuerpos_validos, pim_valido, requisitos_validos
from tests.test_cim_schema import cim_valido
from tests.test_cuerpos import _cond
from tests.test_reglas_m6a import _atributo, pim_gimnasio


def _ocl(pim: dict[str, Any]) -> list[str]:
    return [
        c["ocl"] for o in pim["operaciones"] for s in ("precondiciones", "postcondiciones")
        for c in o.get(s, []) if c.get("ocl")
    ]


# --------------------------------------------------------------------------
# Renombrar un atributo
# --------------------------------------------------------------------------


def test_renombrar_actualiza_el_ocl_la_entrada_y_el_filtro() -> None:
    hecho = renombrar_atributo(pim_gimnasio(), "client", "status", "estado")
    listado = hecho.pim["operaciones"][1]
    assert [e["nombre"] for e in listado["entradas"]] == ["estado"]
    assert listado["precondiciones"][0]["ocl"] == "estado = null or estado = 'activo' or estado = 'inactivo'"
    assert listado["postcondiciones"][0]["ocl"] == "result->forAll(c | estado = null or c.estado = estado)"
    assert "status" not in " ".join(_ocl(hecho.pim))
    assert hecho.cambios[0] == "Atributo 'client.status' -> 'client.estado'."
    PIMArtifact.model_validate(hecho.pim)


def test_renombrar_el_identificador_natural_y_su_entrada_homonima() -> None:
    hecho = renombrar_atributo(pim_gimnasio(), "client", "identification_number", "cedula")
    cliente = hecho.pim["entidades"][0]
    assert cliente["identificador_natural"] == ["cedula"]
    assert [e["nombre"] for e in hecho.pim["operaciones"][0]["entradas"]] == ["full_name", "cedula", "phone"]
    assert any("Identificador natural" in c for c in hecho.cambios)
    PIMArtifact.model_validate(hecho.pim)


def test_el_renombre_mira_el_tipo_y_no_el_texto() -> None:
    """`c.status` de un cliente cambia; `e.status` de una entrada al gimnasio, no."""
    pim = pim_gimnasio()
    pim["entidades"][1]["atributos"].append(
        _atributo("status", "enumeracion", valores_admitidos=["valida", "anulada"], valor_inicial="valida")
    )
    pim["operaciones"][2]["precondiciones"].append(_cond(
        "Hay entradas validas de clientes activos.",
        "check_in.allInstances()->exists(e | e.status = 'valida' and e.client.status = 'activo')",
    ))
    hecho = renombrar_atributo(pim, "client", "status", "estado")
    ocl = hecho.pim["operaciones"][2]["precondiciones"][-1]["ocl"]
    assert ocl == "check_in.allInstances()->exists(e | e.status = 'valida' and e.client.estado = 'activo')"
    assert [a["nombre"] for a in hecho.pim["entidades"][1]["atributos"]][-1] == "status"


def test_una_entrada_de_otra_operacion_que_se_compara_con_el_atributo_tambien_cambia() -> None:
    pim = pim_gimnasio()
    pim["operaciones"][2]["entradas"].append(
        {"nombre": "identification_number", "tipo_logico": "texto", "obligatorio": True, "descripcion": "Cedula del cliente."}
    )
    pim["operaciones"][2]["precondiciones"].append(_cond(
        "El cliente existe.",
        "client.allInstances()->exists(c | c.identification_number = identification_number)",
    ))
    hecho = renombrar_atributo(pim, "client", "identification_number", "cedula")
    reporte = hecho.pim["operaciones"][2]
    assert "cedula" in [e["nombre"] for e in reporte["entradas"]]
    assert reporte["precondiciones"][-1]["ocl"] == "client.allInstances()->exists(c | c.cedula = cedula)"


@pytest.mark.parametrize(
    ("entidad", "viejo", "nuevo", "motivo"),
    [
        ("socio", "status", "estado", "No existe la entidad"),
        ("client", "edad", "anios", "no tiene el atributo"),
        ("client", "status", "Estado Civil", "no es un nombre valido"),
        ("client", "status", "phone", "ya tiene un atributo"),
        ("client", "status", "check_in", "ya tiene un atributo o una relacion"),
    ],
)
def test_un_renombre_imposible_explica_por_que(entidad: str, viejo: str, nuevo: str, motivo: str) -> None:
    with pytest.raises(RefactorizacionInvalida, match=motivo):
        renombrar_atributo(pim_gimnasio(), entidad, viejo, nuevo)


def test_un_ocl_que_no_se_puede_analizar_se_deja_y_se_avisa() -> None:
    pim = pim_gimnasio()
    pim["operaciones"][1]["precondiciones"].append(_cond("Rota.", "status = = 'x'"))
    hecho = renombrar_atributo(pim, "client", "status", "estado")
    assert hecho.sin_actualizar == ["OP-02 precondiciones 2"]
    assert any("revisalo a mano" in c for c in hecho.cambios)


# --------------------------------------------------------------------------
# Una edicion manual: el renombre se detecta y se propaga
# --------------------------------------------------------------------------


def _renombrado_en_el_editor(pim: dict[str, Any], viejo: str, nuevo: str) -> dict[str, Any]:
    editado = copy.deepcopy(pim)
    for atributo in editado["entidades"][0]["atributos"]:
        if atributo["nombre"] == viejo:
            atributo["nombre"] = nuevo
    return editado


def test_se_detecta_el_renombre_hecho_en_el_editor() -> None:
    pim = pim_gimnasio()
    assert detectar_renombres(pim, _renombrado_en_el_editor(pim, "status", "estado")) == [("client", "status", "estado")]


def test_cambiar_tambien_el_tipo_no_es_un_renombre() -> None:
    pim = pim_gimnasio()
    editado = _renombrado_en_el_editor(pim, "phone", "telefono")
    editado["entidades"][0]["atributos"][2]["tipo_logico"] = "entero"
    assert detectar_renombres(pim, editado) == []


def test_el_renombre_del_editor_se_propaga_y_el_pim_queda_valido() -> None:
    pim = pim_gimnasio()
    hecho = propagar_renombres(pim, _renombrado_en_el_editor(pim, "status", "estado"))
    assert hecho.renombres == [("client", "status", "estado")]
    assert "status" not in " ".join(_ocl(hecho.pim))
    PIMArtifact.model_validate(hecho.pim)


def test_las_marcas_siguen_al_atributo() -> None:
    marcas = {"columnas": {"client.status": {"tipo_sql": "VARCHAR", "longitud": 20}}, "claves": {}}
    assert renombrar_en_marcas(marcas, "client", "status", "estado")["columnas"] == {
        "client.estado": {"tipo_sql": "VARCHAR", "longitud": 20}
    }


# --------------------------------------------------------------------------
# Cuerpos del LLM reutilizados por la huella de su contrato
# --------------------------------------------------------------------------


def _codigo_de_origen(psm: dict[str, Any]) -> dict[str, Any]:
    motor = LLMPorCapa({"CuerposDeOperaciones": [cuerpos_validos()]})
    _, candidato = generar_candidato(psm, llm=motor, paquete=paquete_generico(LayerName.CODE))
    return candidato


def test_los_cuerpos_de_contrato_intacto_no_vuelven_al_llm() -> None:
    psm = pim_a_psm(pim_valido())[0]
    heredados = cuerpos_heredables(psm, _codigo_de_origen(psm))
    assert len(heredados) == len(puntos_para_el_modelo(psm))

    motor = LLMPorCapa({})  # sin respuestas: si se le llamara, la prueba fallaria
    resultado, candidato = generar_candidato(psm, llm=motor, paquete=paquete_generico(LayerName.CODE), heredados=heredados)
    assert candidato is not None and resultado.heredados == len(heredados)
    assert resultado.token_usage.get("total", 0) == 0


def test_solo_el_cuerpo_cuyo_contrato_cambio_se_pide_de_nuevo() -> None:
    pim = pim_valido()
    psm = pim_a_psm(pim)[0]
    heredados = cuerpos_heredables(psm, _codigo_de_origen(psm))
    puntos = puntos_para_el_modelo(psm)
    # Otra descripcion en la primera operacion: su contrato ya no es el mismo.
    cambiado = copy.deepcopy(pim)
    objetivo = next(o for o in cambiado["operaciones"] if o["identificador"] == puntos[0].identificador)
    objetivo["descripcion"] = objetivo["descripcion"] + " Ahora con otra regla."
    psm_nuevo = pim_a_psm(cambiado)[0]
    huellas = {p.identificador: huella_de_contrato(psm_nuevo, p) for p in puntos_para_el_modelo(psm_nuevo)}
    assert huellas[puntos[0].identificador] not in heredados
    assert all(h in heredados for i, h in huellas.items() if i != puntos[0].identificador)

    motor = LLMPorCapa({"CuerposDeOperaciones": [cuerpos_validos()]})
    resultado, candidato = generar_candidato(
        psm_nuevo, llm=motor, paquete=paquete_generico(LayerName.CODE), heredados=heredados,
    )
    assert candidato is not None
    assert resultado.regenerados == [puntos[0].identificador]
    assert resultado.heredados == len(puntos) - 1


# --------------------------------------------------------------------------
# Ejecucion desde un PIM: arranca en el PSM
# --------------------------------------------------------------------------


def test_el_registro_desde_el_psm_empieza_en_el_psm() -> None:
    capas = [spec.layer for spec in build_layer_registry(macro_qa=False, desde=LayerName.PSM)]
    assert capas == [LayerName.PSM, LayerName.CODE]


def test_la_ejecucion_desde_el_pim_hereda_marcas_y_cuerpos_sin_llamar_al_llm() -> None:
    pim = pim_valido()
    psm = pim_a_psm(pim)[0]
    heredados = cuerpos_heredables(psm, _codigo_de_origen(psm))
    tabla = psm["tablas"][0]
    columna = next(c for c in tabla["columnas"] if c["tipo_sql"] == "VARCHAR")
    marcas = {"columnas": {f"{tabla['origen_pim']}.{columna['nombre']}": {"tipo_sql": "VARCHAR", "longitud": 33}}, "claves": {}}

    motor = LLMPorCapa({})  # ninguna capa puede llamar al modelo
    final = run_pipeline(
        cargar_caso("facturacion_tienda"),
        llm=motor,
        persistir=False,
        registro=build_layer_registry(macro_qa=False, desde=LayerName.PSM),
        semilla={LayerName.REQUISITOS: requisitos_validos(), LayerName.CIM: cim_valido(), LayerName.PIM: pim},
        desde=LayerName.PSM,
        herencia={"run_id": "origen", "marcas_psm": marcas, "cuerpos": heredados},
    )
    assert final["status"] is RunStatus.COMPLETED, final["validation_errors"]
    clave = f"{tabla['origen_pim']}.{columna['nombre']}"
    assert final["psm"]["marcas"]["columnas"][clave]["longitud"] == 33
    longitud = next(
        c["longitud"] for t in final["psm"]["tablas"] if t["nombre"] == tabla["nombre"]
        for c in t["columnas"] if c["nombre"] == columna["nombre"]
    )
    assert longitud == 33
    assert final["code"] is not None and final["token_usage"].get("CODE", {}).get("total", 0) == 0
