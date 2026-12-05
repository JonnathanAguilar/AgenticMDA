"""El PIM modela personas, no cuentas (ADR-054)."""

from __future__ import annotations

import copy

import pytest
from pydantic import ValidationError

from schemas.layers.pim import PIMArtifact
from tests.test_responsable_implicito import PIM, _con_quien_registra

BASE = _con_quien_registra(PIM)


def _atributo(nombre: str, tipo: str = "texto") -> dict:
    return {"nombre": nombre, "tipo_logico": tipo, "obligatorio": True, "descripcion": "Dato del personal.", "valores_admitidos": [], "valor_inicial": None}


def _con_personal(*atributos: str) -> dict:
    pim = copy.deepcopy(BASE)
    personal = next(e for e in pim["entidades"] if e["identificador"] == "staff_member")
    personal["atributos"] += [_atributo(a) for a in atributos]
    return pim


def _error(pim: dict) -> str:
    with pytest.raises(ValidationError) as error:
        PIMArtifact.model_validate(pim)
    return str(error.value)


def test_la_persona_sin_credenciales_supera_el_micro_qa() -> None:
    # El PIM real ya modela al personal como persona: full_name, username, active.
    PIMArtifact.model_validate(_con_personal("shipping_code", "spinner_color", "token_number"))


@pytest.mark.parametrize("atributo", ["password", "password_hash", "hashed_password", "access_token", "pin", "clave"])
def test_una_entidad_que_guarda_credenciales_no_supera_el_micro_qa(atributo: str) -> None:
    texto = _error(_con_personal(atributo))
    assert "El acceso lo pone la plataforma" in texto
    assert f"la entidad 'staff_member' guarda credenciales: ['{atributo}']" in texto
    assert "full_name, username, active" in texto


def test_una_operacion_de_inicio_de_sesion_o_con_clave_no_supera_el_micro_qa() -> None:
    pim = copy.deepcopy(BASE)
    alta = copy.deepcopy(next(o for o in pim["operaciones"] if o["identificador"] == "OP-01"))
    inicio = {**copy.deepcopy(alta), "identificador": "OP-90", "nombre": "authenticate_user"}
    con_clave = copy.deepcopy(alta)
    con_clave.update(identificador="OP-91", nombre="register_supplier_account")
    con_clave["entradas"].append({**con_clave["entradas"][0], "nombre": "password"})
    pim["operaciones"] += [inicio, con_clave]
    texto = _error(pim)
    assert "OP-90 (authenticate_user) es un inicio o cierre de sesion" in texto
    assert "OP-91 (register_supplier_account) recibe credenciales: ['password']" in texto


def test_el_pim_real_traia_su_propio_inicio_de_sesion() -> None:
    # La regresion M6 del caso complejo: OP-14 autenticaba al personal por su usuario.
    assert "OP-14 (authenticate_staff_member) es un inicio o cierre de sesion" in _error(PIM)


def test_el_inicio_de_sesion_dice_donde_va_su_historia() -> None:
    # Sin decirlo, la trazabilidad pedia formalizar la historia y el agente recreaba la operacion.
    assert "pon su historia HU-14 en 'otras_historias' del alta de la persona" in _error(PIM)


def test_un_identificador_natural_invalido_sale_junto_con_las_demas_reglas() -> None:
    # Farmacia M6v2f y M6v2h: antes este error ocultaba los demas y gastaba un intento.
    pim = copy.deepcopy(PIM)
    next(e for e in pim["entidades"] if e["identificador"] == "staff_member")["identificador_natural"] = ["role"]
    texto = _error(pim)
    assert "'staff_member' cita ['role']" in texto
    assert "['role'] es una referencia, no un atributo" in texto
    assert "OP-14 (authenticate_staff_member) es un inicio o cierre de sesion" in texto
    assert "referencia obligatoria que nadie les da" in texto
