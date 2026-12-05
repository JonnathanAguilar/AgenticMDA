"""Dueno de la instancia (M6g, P4, ADR-051): un cliente que inicia sesion actua sobre su registro."""

from __future__ import annotations

import copy
import json
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from agents.qa_agent import REFERENCIA_AJENA, Sonda, _sonda_del_dueno, iniciar_sesiones
from schemas.layers.cim import CIMArtifact
from schemas.layers.pim import PIMArtifact
from services.m2t_service import render_esqueleto
from services.transformaciones.permisos import permisos_de, permisos_desde
from services.transformaciones.pim_a_psm import pim_a_psm
from tests.test_cim_schema import cim_valido
from tests.test_cuerpos import _cond, _entrada, _op
from tests.test_reglas_m6a import pim_gimnasio

ACCESO = {
    "roles": [{"identificador": "receptionist", "nombre": "Recepcionista"},
              {"identificador": "gym_client", "nombre": "Cliente del gimnasio"}],
    "permisos": {"OP-01": ["receptionist"], "OP-02": ["receptionist"], "OP-03": ["receptionist"],
                 "OP-04": ["receptionist", "gym_client"]},
    "duenos": {"gym_client": "client"},
}


def pim_con_entrada(acceso: dict[str, Any] | None = ACCESO) -> dict[str, Any]:
    pim = pim_gimnasio()
    pim["operaciones"].append(_op(
        4, "register_check_in", "check_in", "creacion",
        [_entrada("client_id", "referencia")],
        [_cond("El cliente existe.", "client.allInstances()->exists(c | c = client_id)")],
        [_cond("Queda la entrada del cliente.", "self.client = client_id")],
    ))
    if acceso is not None:
        pim["acceso"] = copy.deepcopy(acceso)
    return pim


# --------------------------------------------------------------------------
# CIM y permisos
# --------------------------------------------------------------------------


def test_un_actor_registrado_cita_un_termino_del_glosario() -> None:
    cim = cim_valido()
    cim["actores"][0]["registrado_como"] = "no_existe"
    with pytest.raises(ValidationError, match="registrados como un termino que no esta en el glosario"):
        CIMArtifact.model_validate(cim)
    cim["actores"][0]["registrado_como"] = cim["glosario"][0]["identificador"]
    CIMArtifact.model_validate(cim)


def test_el_dueno_se_deriva_del_cim_solo_si_la_entidad_existe() -> None:
    cim = {"actores": [
        {"identificador": "receptionist", "nombre": "Recepcionista"},
        {"identificador": "gym_client", "nombre": "Cliente", "registrado_como": "client"},
        {"identificador": "visitor", "nombre": "Visitante", "registrado_como": "guest"},
    ], "historias_usuario": []}
    assert permisos_de(cim, pim_gimnasio()).duenos == {"gym_client": "client"}


def test_los_permisos_del_psm_conservan_el_dueno() -> None:
    seguridad = pim_a_psm(pim_con_entrada())[0]["seguridad"]
    assert permisos_desde(seguridad).duenos == {"gym_client": "client"}


# --------------------------------------------------------------------------
# PIM: el dueno se identifica por el identificador natural
# --------------------------------------------------------------------------


def _regla(pim: dict[str, Any], cim: dict[str, Any]) -> None:
    PIMArtifact._duenos_identificables(PIMArtifact.model_validate(pim), SimpleNamespace(context={"cim": cim}))


CIM_DUENO = {"actores": [{"identificador": "gym_client", "nombre": "Cliente", "registrado_como": "client"}]}


def test_un_dueno_con_identificador_natural_de_texto_es_valido() -> None:
    _regla(pim_con_entrada(None), CIM_DUENO)


def test_un_dueno_sin_identificador_natural_se_rechaza() -> None:
    pim = pim_con_entrada(None)
    pim["entidades"][0]["identificador_natural"] = []
    with pytest.raises(ValueError, match="necesita un identificador_natural de UN atributo de texto"):
        _regla(pim, CIM_DUENO)


def test_un_dueno_de_una_entidad_que_no_esta_en_el_pim_se_rechaza() -> None:
    cim = {"actores": [{"identificador": "gym_client", "nombre": "Cliente", "registrado_como": "member"}]}
    with pytest.raises(ValueError, match="no es una entidad del PIM"):
        _regla(pim_con_entrada(None), cim)


# --------------------------------------------------------------------------
# PSM y codigo
# --------------------------------------------------------------------------


def test_el_psm_dice_que_entradas_pone_la_sesion() -> None:
    duenos = pim_a_psm(pim_con_entrada())[0]["seguridad"]["duenos"]
    assert duenos == {"gym_client": {
        "entidad": "client", "tabla": "clients", "columna": "identification_number",
        "entradas": {"OP-04": ["client_id"]},
    }}


def test_sin_dueno_la_seguridad_no_cambia() -> None:
    acceso = {k: v for k, v in ACCESO.items() if k != "duenos"}
    assert pim_a_psm(pim_con_entrada(acceso))[0]["seguridad"]["duenos"] == {}


def _archivos(pim: dict[str, Any]) -> dict[str, str]:
    return render_esqueleto(pim_a_psm(pim)[0], pim)


def test_la_ruta_toma_la_referencia_de_la_sesion() -> None:
    archivos = _archivos(pim_con_entrada())
    rutas = archivos["app/routers/check_in.py"]
    assert 'client_id=instancia_de_la_sesion(usuario, "client", datos.client_id)' in rutas
    assert 'usuario: dict = Depends(requiere("OP-04"))' in rutas
    seguridad = archivos["app/core/seguridad.py"]
    assert '"/activar"' in seguridad and "def instancia_de_la_sesion" in seguridad
    assert json.loads(seguridad.split("DUENOS: dict[str, dict[str, str]] = ")[1].splitlines()[0]) == {
        "gym_client": {"entidad": "client", "tabla": "clients", "columna": "identification_number"},
    }
    for ruta in ("app/routers/check_in.py", "app/core/seguridad.py", "app/routers/client.py"):
        compile(archivos[ruta], ruta, "exec")


def test_las_rutas_del_personal_no_cambian() -> None:
    rutas = _archivos(pim_con_entrada())["app/routers/client.py"]
    assert "instancia_de_la_sesion(" not in rutas
    assert 'dependencies=[Depends(requiere("OP-01"))]' in rutas


def test_tambien_en_el_estilo_hexagonal() -> None:
    pim = pim_con_entrada()
    archivos = render_esqueleto(pim_a_psm(pim, estilo="hexagonal")[0], pim)
    rutas = next(v for k, v in archivos.items() if k.endswith("check_in.py") and "instancia_de_la_sesion" in v)
    compile(rutas, "rutas", "exec")


# --------------------------------------------------------------------------
# Macro-QA: la sonda del dueno y su sesion
# --------------------------------------------------------------------------


def _sonda() -> Sonda:
    return Sonda(metodo="POST", ruta="/check-ins", origen_pim="OP-04", codigo_esperado=201, entidad="check_in")


def _probar(respuesta: httpx.Response) -> tuple[Any, dict[str, Any]]:
    enviado: dict[str, Any] = {}

    def atender(peticion: httpx.Request) -> httpx.Response:
        enviado.update(json.loads(peticion.content))
        return respuesta

    with httpx.Client(base_url="http://app", transport=httpx.MockTransport(atender)) as cliente:
        resultado = _sonda_del_dueno(cliente, _sonda(), "/check-ins", {"client_id": 5}, ("gym_client", {}, ["client_id"], 1))
    return resultado[0], enviado


def test_la_sonda_envia_una_referencia_ajena_y_cumple_si_queda_la_propia() -> None:
    resultado, enviado = _probar(httpx.Response(201, json={"id": 9, "client_id": 1}))
    assert enviado["client_id"] == REFERENCIA_AJENA
    assert resultado.conforme and "registro propio" in resultado.detalle


def test_si_la_app_usa_la_referencia_enviada_no_cumple() -> None:
    resultado, _ = _probar(httpx.Response(422, json={"detail": "El cliente no existe."}))
    assert not resultado.conforme and "uso la referencia enviada" in resultado.detalle


def test_si_queda_sobre_otro_registro_no_cumple() -> None:
    resultado, _ = _probar(httpx.Response(201, json={"id": 9, "client_id": 7}))
    assert not resultado.conforme and "client_id=7" in resultado.detalle


def test_el_dueno_activa_su_cuenta_y_entra_con_su_identificador() -> None:
    llamadas: list[tuple[str, dict[str, Any]]] = []

    def atender(peticion: httpx.Request) -> httpx.Response:
        cuerpo = json.loads(peticion.content)
        llamadas.append((peticion.url.path, cuerpo))
        if peticion.url.path == "/auth/activar":
            return httpx.Response(201, json={})
        return httpx.Response(200, json={"token": f"t-{cuerpo['usuario']}"})

    permisos = permisos_desde(ACCESO)
    tokens = iniciar_sesiones("http://app", permisos, 5, httpx.MockTransport(atender), duenos={"gym_client": "0102030405"})
    assert tokens == {"receptionist": "t-receptionist", "gym_client": "t-0102030405"}
    assert ("/auth/activar", {"rol": "gym_client", "usuario": "0102030405", "clave": "qa-gym_client"}) in llamadas
