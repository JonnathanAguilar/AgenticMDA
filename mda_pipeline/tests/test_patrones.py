"""Pruebas de la capa PATRONES: Strategy sobre las reglas de calculo (ADR-020)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from agents.code_agent import _punto
from agents.patrones_agent import build_user_prompt
from agents.prompts import paquete_generico
from schemas.layers.code import CodeArtifact, contexto_code
from schemas.layers.patrones import (
    DecisionPatrones,
    contexto_patrones,
    estrategias_aplicadas,
)
from schemas.state import LayerName
from services.m2t_service import escribir_en_disco, puntos_de_extension, render_esqueleto
from tests.fixtures.artefactos import (
    cim_con_calculo,
    code_con_politica,
    patrones_con_estrategia,
    patrones_valido,
    pim_valido,
    psm_hexagonal,
    psm_valido,
)
from tests.test_cim_schema import cim_valido
from tests.test_hexagonal import _CLIENTE


def _validar(datos: dict[str, Any], cim: dict[str, Any] | None = None) -> DecisionPatrones:
    return DecisionPatrones.model_validate(
        datos, context=contexto_patrones(cim or cim_con_calculo(), pim_valido())
    )


def _patrones_aprobados() -> dict[str, Any]:
    """La decision como se guarda: validada y ensamblada con el enunciado del CIM (M1, D8)."""
    from schemas.layers.patrones import ensamblar_patrones

    validada = _validar(patrones_con_estrategia()).model_dump(mode="json")
    return ensamblar_patrones(validada, cim_con_calculo(), None)


# --------------------------------------------------------------------------
# Contrato
# --------------------------------------------------------------------------


def test_sin_reglas_de_calculo_no_hay_estrategias() -> None:
    assert _validar(patrones_valido(), cim=cim_valido()).estrategias == []


def test_una_estrategia_valida_se_completa_con_el_enunciado_del_cim() -> None:
    """El enunciado lo copia el ensamblaje, no el validador (M1, D8)."""
    decision = _validar(patrones_con_estrategia())
    assert decision.estrategias[0].aplicar is True
    assert decision.estrategias[0].enunciado is None
    completa = _patrones_aprobados()
    assert completa["estrategias"][0]["enunciado"].startswith("El total de la factura incluye el IVA")


def test_toda_regla_de_calculo_se_considera() -> None:
    with pytest.raises(ValidationError, match=r"no se consideraron: \['RN-03'\]"):
        _validar(patrones_valido())


def test_descartar_con_motivo_tambien_cuenta_como_considerada() -> None:
    datos = patrones_valido()
    datos["descartadas"] = [{"regla": "RN-03", "motivo": "La tasa del IVA no cambiara en este negocio."}]
    assert _validar(datos).descartadas[0].regla == "RN-03"


def test_strategy_solo_sobre_reglas_de_calculo() -> None:
    datos = patrones_con_estrategia()
    datos["estrategias"].append(
        {"regla": "RN-01", "operaciones": ["OP-01"], "justificacion": "x" * 50}
    )
    with pytest.raises(ValidationError, match="RN-01 es de tipo 'restriccion'"):
        _validar(datos)


def test_las_operaciones_deben_existir() -> None:
    datos = patrones_con_estrategia()
    datos["estrategias"][0]["operaciones"] = ["OP-99"]
    with pytest.raises(ValidationError, match="OP-99"):
        _validar(datos)


def test_strategy_exige_dos_variantes() -> None:
    """Una formula fija o una tabla de valores por tipo no es una estrategia (R2-F3b)."""
    datos = patrones_con_estrategia()
    datos["estrategias"][0]["variantes"] = ["IVA del 15 %"]
    with pytest.raises(ValidationError, match="al menos dos 'variantes'"):
        _validar(datos)


def test_la_evidencia_no_puede_ser_el_enunciado_de_la_regla() -> None:
    datos = patrones_con_estrategia()
    datos["estrategias"][0]["evidencia"] = "incluye el IVA del 15% sobre el subtotal"
    with pytest.raises(ValidationError, match="cita literal del CIM"):
        _validar(datos)


def test_la_evidencia_se_compara_sin_tildes_ni_mayusculas() -> None:
    datos = patrones_con_estrategia()
    datos["estrategias"][0]["evidencia"] = "la tasa del IVA cambia cuando lo dispone la LEY"
    assert _validar(datos).estrategias[0].evidencia


def test_strategy_solo_en_operaciones_que_tocan_la_regla() -> None:
    """Una regla sobre los productos: el resumen del dia (OP-03) no la calcula."""
    cim = cim_con_calculo()
    cim["reglas_negocio"][-1]["terminos_glosario"] = ["product"]
    datos = patrones_con_estrategia()
    datos["estrategias"][0]["operaciones"] = ["OP-01", "OP-03"]
    with pytest.raises(ValidationError, match=r"las operaciones \['OP-03'\] no tocan"):
        _validar(datos, cim=cim)


def test_una_regla_no_se_decide_dos_veces() -> None:
    datos = patrones_con_estrategia()
    datos["descartadas"] = [{"regla": "RN-03", "motivo": "No conviene hacerla intercambiable."}]
    with pytest.raises(ValidationError, match="mas de una vez"):
        _validar(datos)


def test_el_usuario_puede_desactivar_una_estrategia() -> None:
    datos = patrones_con_estrategia()
    datos["estrategias"][0]["aplicar"] = False
    assert estrategias_aplicadas(_validar(datos).model_dump()) == []


def test_la_peticion_lleva_reglas_operaciones_y_patrones_del_estilo() -> None:
    # M1: la capa corre antes del PSM y recibe el estilo elegido en ARQ.
    peticion = build_user_prompt(
        cim_con_calculo(), pim_valido(), "hexagonal", paquete_generico(LayerName.PATRONES)
    )
    assert "hexagonal" in peticion and "Unit of Work" in peticion
    assert "RN-03" in peticion and '"tipo": "calculo"' in peticion
    assert "OP-01" in peticion


# --------------------------------------------------------------------------
# Materializacion con plantillas
# --------------------------------------------------------------------------


def test_cada_estrategia_genera_su_politica() -> None:
    capas = render_esqueleto(psm_valido(), pim_valido(), _patrones_aprobados())
    assert "app/politicas/rn_03.py" in capas and "app/politicas/__init__.py" in capas
    assert "politica_vigente = rn_03_estandar" in capas["app/politicas/rn_03.py"]
    assert "IVA del 15%" in capas["app/politicas/rn_03.py"]

    hexagonal = render_esqueleto(psm_hexagonal(), pim_valido(), _patrones_aprobados())
    # En la hexagonal la politica es conocimiento del dominio.
    assert "app/domain/politicas/rn_03.py" in hexagonal


def test_una_estrategia_desactivada_no_genera_nada() -> None:
    patrones = _patrones_aprobados()
    patrones["estrategias"][0]["aplicar"] = False
    capas = render_esqueleto(psm_valido(), pim_valido(), patrones)
    assert not any(r.startswith("app/politicas/") for r in capas)


def test_el_agente_de_codigo_recibe_la_politica_y_su_uso() -> None:
    puntos = [
        _punto(p) for p in puntos_de_extension(psm_valido(), pim_valido(), _patrones_aprobados())
    ]
    politica = next(p for p in puntos if p["tipo"] == "politica")
    assert (politica["identificador"], politica["nombre"]) == ("RN-03", "rn_03_estandar")
    assert any("app.politicas.rn_03" in p["politicas"] for p in puntos)


# --------------------------------------------------------------------------
# Micro-QA del codigo
# --------------------------------------------------------------------------


def _validar_codigo(codigo: dict[str, Any], estilo: str = "por_capas") -> CodeArtifact:
    psm = psm_hexagonal() if estilo == "hexagonal" else psm_valido()
    return CodeArtifact.model_validate(
        codigo, context=contexto_code(psm, pim_valido(), _patrones_aprobados())
    )


def _archivo(codigo: dict[str, Any], ruta: str) -> dict[str, Any]:
    return next(a for a in codigo["archivos"] if a["ruta"] == ruta)


@pytest.mark.parametrize("estilo", ["por_capas", "hexagonal"])
def test_un_codigo_con_su_politica_supera_el_micro_qa(estilo: str) -> None:
    assert _validar_codigo(code_con_politica(estilo), estilo)


def test_la_operacion_debe_usar_la_politica() -> None:
    codigo = code_con_politica()
    registro = _archivo(codigo, "app/services/register_sale.py")
    registro["contenido"] = registro["contenido"].replace(
        "from app.politicas.rn_03 import politica_vigente\n", ""
    ).replace("    total = politica_vigente(subtotal=total)\n", "")
    with pytest.raises(ValidationError, match="OP-01 aplica RN-03 pero no usa su politica"):
        _validar_codigo(codigo)


def test_la_politica_debe_implementarse() -> None:
    codigo = code_con_politica()
    politica = _archivo(codigo, "app/politicas/rn_03.py")
    politica["contenido"] = politica["contenido"].replace("def rn_03_estandar", "def otra_cosa").replace(
        "politica_vigente = rn_03_estandar", "politica_vigente = otra_cosa"
    )
    with pytest.raises(ValidationError, match="no declara la funcion 'rn_03_estandar'"):
        _validar_codigo(codigo)


def test_en_la_hexagonal_la_politica_no_puede_depender_de_infraestructura() -> None:
    codigo = code_con_politica("hexagonal")
    politica = _archivo(codigo, "app/domain/politicas/rn_03.py")
    politica["contenido"] = "from sqlalchemy import func\n" + politica["contenido"]
    with pytest.raises(ValidationError, match="regla de dependencia|no pueden depender"):
        _validar_codigo(codigo, "hexagonal")


# --------------------------------------------------------------------------
# El proyecto generado aplica la politica
# --------------------------------------------------------------------------


def test_el_proyecto_hexagonal_aplica_la_politica_del_iva(tmp_path: Path) -> None:
    """15,00 de subtotal con la politica del IVA del 15%: la factura registra 17,25."""
    destino = escribir_en_disco(code_con_politica("hexagonal")["archivos"], "politica", tmp_path)
    (destino / "cliente.py").write_text(_CLIENTE, encoding="utf-8")
    entorno = {**os.environ, "DATABASE_URL": f"sqlite:///{(destino / 'app.db').as_posix()}"}
    salida = subprocess.run(
        [sys.executable, "cliente.py"], cwd=destino, env=entorno, capture_output=True, text=True, timeout=120
    )
    assert salida.returncode == 0, salida.stderr[-3000:]
    alta = json.loads(salida.stdout.strip().splitlines()[-1])[0]
    assert alta[0] == 201
    assert str(alta[1]["total_amount"]) in ("17.25", "17.250")


def test_se_informan_los_patrones_que_trae_el_estilo() -> None:
    from schemas.layers.patrones import ensamblar_patrones

    decision = DecisionPatrones.model_validate(
        patrones_con_estrategia(),
        context=contexto_patrones(cim_con_calculo(), pim_valido(), "hexagonal"),
    )
    completa = ensamblar_patrones(decision.model_dump(mode="json"), cim_con_calculo(), "hexagonal")
    assert completa["patrones_del_estilo"] == ["Puertos y adaptadores", "Repository", "Unit of Work"]
