"""Longitud que fija el negocio (reunion 03): el RUC de exactamente 13 caracteres."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from schemas.layers.pim import Atributo

REFERENCIA = Path(__file__).resolve().parents[1] / "benchmarks" / "referencias" / "facturacion_tienda" / "v4"


def _pim_con_ruc(minima: int | None = 13, maxima: int | None = 13) -> dict:
    pim = json.loads((REFERENCIA / "pim.json").read_text(encoding="utf-8"))
    pim = copy.deepcopy(pim)
    cliente = next(e for e in pim["entidades"] if e["identificador"] == "customer")
    atributo = next(a for a in cliente["atributos"] if a["nombre"] == "identification")
    atributo["longitud_minima"], atributo["longitud_maxima"] = minima, maxima
    return pim


def _psm(pim: dict) -> dict:
    from services.transformaciones.pim_a_psm import pim_a_psm

    psm, _ = pim_a_psm(pim)
    return psm


def _tabla(psm: dict, entidad: str) -> dict:
    return next(t for t in psm["tablas"] if t["origen_pim"] == entidad)


# --------------------------------------------------------------------------
# Metamodelo
# --------------------------------------------------------------------------


def _atributo(**extra) -> dict:
    return {"nombre": "tax_id", "tipo_logico": "texto", "obligatorio": True,
            "descripcion": "RUC del cliente.", **extra}


def test_un_texto_admite_longitud_exacta() -> None:
    atributo = Atributo.model_validate(_atributo(longitud_minima=13, longitud_maxima=13))
    assert (atributo.longitud_minima, atributo.longitud_maxima) == (13, 13)


def test_la_longitud_solo_aplica_a_los_textos() -> None:
    with pytest.raises(ValidationError, match="solo aplica a 'texto'"):
        Atributo.model_validate(_atributo(tipo_logico="entero", longitud_minima=13))


def test_la_minima_no_supera_a_la_maxima() -> None:
    with pytest.raises(ValidationError, match="mayor que"):
        Atributo.model_validate(_atributo(longitud_minima=14, longitud_maxima=13))


# --------------------------------------------------------------------------
# PIM -> PSM -> DDL
# --------------------------------------------------------------------------


def test_el_psm_deriva_varchar_y_check_de_longitud_exacta() -> None:
    tabla = _tabla(_psm(_pim_con_ruc()), "customer")
    columna = next(c for c in tabla["columnas"] if c["nombre"] == "identification")
    assert columna["tipo_sql"] == "VARCHAR" and columna["longitud"] == 13
    check = next(r for r in tabla["restricciones"] if r["nombre"].endswith("identification_longitud"))
    assert check["tipo"] == "verificacion" and check["expresion"] == "char_length(identification) = 13"


def test_una_longitud_minima_sin_maxima_usa_el_varchar_por_defecto() -> None:
    from services.transformaciones.pim_a_psm import LONGITUD_TEXTO

    tabla = _tabla(_psm(_pim_con_ruc(minima=10, maxima=None)), "customer")
    columna = next(c for c in tabla["columnas"] if c["nombre"] == "identification")
    assert columna["longitud"] == LONGITUD_TEXTO
    assert any(r["expresion"] == "char_length(identification) >= 10" for r in tabla["restricciones"])


def test_sin_longitud_no_hay_check_de_longitud() -> None:
    pim = json.loads((REFERENCIA / "pim.json").read_text(encoding="utf-8"))
    for tabla in _psm(pim)["tablas"]:
        assert not any(r["nombre"].endswith("_longitud") for r in tabla["restricciones"])


# --------------------------------------------------------------------------
# Pantalla y datos sinteticos
# --------------------------------------------------------------------------


def test_la_pantalla_recibe_la_longitud_exacta() -> None:
    from services.modelo_frontend import validaciones_de

    psm = _psm(_pim_con_ruc())
    regla = validaciones_de(psm)[_tabla(psm, "customer")["nombre"]]["identification"]
    assert regla == {"longitud_minima": 13, "longitud_maxima": 13}


def test_los_datos_de_ejemplo_cumplen_la_longitud() -> None:
    from services.despliegue import sql_de_ejemplo

    psm = _psm(_pim_con_ruc())
    tabla = _tabla(psm, "customer")["nombre"]
    inserciones = [l for l in sql_de_ejemplo(psm).splitlines() if l.startswith(f"INSERT INTO {tabla} ")]
    assert inserciones
    for linea in inserciones:
        columnas = linea.split("(", 1)[1].split(")", 1)[0].split(", ")
        valores = linea.split("VALUES (", 1)[1].rsplit(");", 1)[0].split(", ")
        valor = valores[columnas.index("identification")].strip("'")
        assert len(valor) == 13


def test_la_sonda_rellena_hasta_la_minima_sin_perder_el_indice() -> None:
    from agents.qa_agent import valor_sintetico

    # F12 (OE4): un texto de longitud fija es un numero de documento: solo digitos.
    valor = valor_sintetico("str", 7, longitud=13, minima=13)
    assert len(valor) == 13 and valor.isdigit() and valor.endswith("7")
    assert valor_sintetico("str", 7) == "sonda-7"
