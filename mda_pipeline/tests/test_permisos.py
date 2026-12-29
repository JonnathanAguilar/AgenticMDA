"""Roles y permisos derivados del CIM (C5, ADR-036), sin red."""

from __future__ import annotations

import copy
import json

import pytest
from pydantic import ValidationError

from schemas.layers.cim import CIMArtifact
from schemas.layers.pim import PIMArtifact
from services.transformaciones.permisos import permisos_de
from tests.fixtures.artefactos import cim_valido, pim_valido


def _validar_pim(pim: dict, cim: dict | None = None) -> PIMArtifact:
    return PIMArtifact.model_validate(pim, context={"cim": cim or cim_valido()})


# --------------------------------------------------------------------------
# Matriz de permisos
# --------------------------------------------------------------------------


def test_los_roles_son_los_actores_y_cada_operacion_el_de_su_historia() -> None:
    permisos = permisos_de(cim_valido(), pim_valido())
    assert permisos is not None
    assert permisos.identificadores == ["store_owner", "store_clerk"]
    assert permisos.de("OP-01") == ["store_clerk"]
    assert permisos.de("OP-02") == ["store_owner"]
    assert permisos.no_permitido("OP-02") == "store_clerk"


def test_otros_actores_y_otras_historias_suman_roles() -> None:
    cim = cim_valido()
    cim["historias_usuario"][0]["otros_actores"] = ["store_owner"]
    assert permisos_de(cim, pim_valido()).de("OP-01") == ["store_owner", "store_clerk"]

    pim = pim_valido()
    pim["operaciones"][1]["otras_historias"] = ["HU-01"]
    permisos = permisos_de(cim_valido(), pim)
    assert permisos.de("OP-02") == ["store_owner", "store_clerk"]
    assert not permisos.restringida("OP-02")


def test_el_sistema_no_es_un_rol_y_sus_operaciones_quedan_abiertas() -> None:
    cim = cim_valido()
    cim["actores"].append({"identificador": "system", "nombre": "Sistema", "descripcion": "El propio software.",
                           "responsabilidades": ["Generar alertas"]})
    cim["historias_usuario"][2]["actor"] = "system"
    permisos = permisos_de(cim, pim_valido())
    assert "system" not in permisos.identificadores
    assert permisos.de("OP-03") == ["store_owner", "store_clerk"]


def test_sin_personas_no_hay_acceso() -> None:
    assert permisos_de({"actores": []}, pim_valido()) is None
    assert permisos_de(None, pim_valido()) is None


# --------------------------------------------------------------------------
# CIM: otros_actores
# --------------------------------------------------------------------------


def test_otros_actores_debe_nombrar_actores_declarados() -> None:
    cim = cim_valido()
    cim["historias_usuario"][0]["otros_actores"] = ["supervisor"]
    with pytest.raises(ValidationError, match="supervisor"):
        CIMArtifact.model_validate(cim)


def test_otros_actores_no_repite_el_actor_principal() -> None:
    cim = cim_valido()
    cim["historias_usuario"][0]["otros_actores"] = ["store_clerk"]
    with pytest.raises(ValidationError, match="repite el actor principal"):
        CIMArtifact.model_validate(cim)


# --------------------------------------------------------------------------
# PIM: los permisos no se modelan
# --------------------------------------------------------------------------


def test_una_entrada_de_rol_se_rechaza() -> None:
    pim = pim_valido()
    pim["operaciones"][1]["entradas"].append(
        {"nombre": "approver_role", "tipo_logico": "texto", "obligatorio": True, "descripcion": "Rol de quien anula."}
    )
    with pytest.raises(ValidationError, match="approver_role"):
        _validar_pim(pim)


def test_el_rol_que_es_atributo_de_la_entidad_propia_es_un_dato() -> None:
    """R3b medio: create_user debia recibir 'role' (obligatorio) y la regla de permisos lo prohibia."""
    pim = pim_valido()
    operacion = pim["operaciones"][1]
    entidad = next(e for e in pim["entidades"] if e["identificador"] == operacion["entidad_propietaria"])
    entidad["atributos"].append(
        {"nombre": "role", "tipo_logico": "texto", "obligatorio": False, "descripcion": "Rol registrado."}
    )
    operacion["entradas"].append(
        {"nombre": "role", "tipo_logico": "texto", "obligatorio": True, "descripcion": "Rol que se registra."}
    )
    _validar_pim(pim)


def test_una_operacion_duplicada_para_un_actor_se_rechaza() -> None:
    pim = pim_valido()
    duplicada = copy.deepcopy(pim["operaciones"][0])
    duplicada.update(identificador="OP-04", nombre="register_sale_by_clerk")
    pim["operaciones"].append(duplicada)
    with pytest.raises(ValidationError, match=r"register_sale_by_clerk\) repite OP-01"):
        _validar_pim(pim)


def test_un_agrupamiento_por_algo_que_no_es_actor_no_es_un_duplicado() -> None:
    pim = pim_valido()
    agrupado = copy.deepcopy(pim["operaciones"][2])
    agrupado.update(identificador="OP-04", nombre="summarize_daily_sales_by_product")
    pim["operaciones"].append(agrupado)
    _validar_pim(pim)


def test_una_precondicion_de_permiso_en_texto_se_rechaza() -> None:
    pim = pim_valido()
    pim["operaciones"][1]["precondiciones"].append({"texto": "Solo el cajero puede anular.", "ocl": None})
    with pytest.raises(ValidationError, match="precondicion de permiso"):
        _validar_pim(pim)


def test_otras_historias_cuentan_para_la_totalidad_y_deben_existir() -> None:
    cim = cim_valido()
    pim = pim_valido()
    # HU-03 la cubre OP-02 como otra historia: OP-03 puede trazar a otra.
    pim["operaciones"][2]["origen_cim"] = "HU-01"
    pim["operaciones"][1]["otras_historias"] = ["HU-03"]
    _validar_pim(pim, cim)
    pim["operaciones"][1]["otras_historias"] = ["HU-09"]
    with pytest.raises(ValidationError, match="HU-09"):
        _validar_pim(pim, cim)


# --------------------------------------------------------------------------
# La app generada: login, 401 y 403 contra SQLite
# --------------------------------------------------------------------------

_CLIENTE_ACCESO = '''
import json
from fastapi.testclient import TestClient
from sqlalchemy import text
from app.core.database import Base, engine
import app.models
from app.main import app

Base.metadata.create_all(engine)
with engine.begin() as c:
    c.execute(text("CREATE TABLE app_usuarios (id INTEGER PRIMARY KEY, usuario TEXT UNIQUE NOT NULL, rol TEXT NOT NULL, clave_hash TEXT NOT NULL, activa BOOLEAN NOT NULL DEFAULT 1)"))
cliente = TestClient(app)

def token(rol, clave=None):
    r = cliente.post("/auth/login", json={"usuario": rol, "clave": clave or rol})
    return r.status_code, (r.json().get("token") if r.status_code == 200 else None)

r = {}
r["sin_token"] = cliente.post("/products", json={"name": "Agua", "price": "0.5", "stock": 3, "low_stock_level": 1}).status_code
r["clave_mala"] = token("owner", "x")[0]
_, dueno = token("owner")
_, cajero = token("cashier")
h = lambda t: {"Authorization": f"Bearer {t}"}
r["dueno_crea_producto"] = cliente.post("/products", json={"name": "Agua", "price": "0.5", "stock": 3, "low_stock_level": 1}, headers=h(dueno)).status_code
producto = cliente.post("/products", json={"name": "Pan", "price": "0.2", "stock": 9, "low_stock_level": 1}, headers=h(dueno)).json()["id"]
negado = cliente.post("/products", json={"name": "Sal", "price": "0.1", "stock": 1, "low_stock_level": 1}, headers=h(cajero))
r["cajero_crea_producto"] = [negado.status_code, negado.json()]
venta = {"lines": [{"product_id": producto, "quantity": 1}]}
r["cajero_vende"] = cliente.post("/sales", json=venta, headers=h(cajero)).status_code
r["dueno_vende"] = cliente.post("/sales", json=venta, headers=h(dueno)).status_code
r["yo"] = cliente.get("/auth/yo", headers=h(cajero)).json()
r["token_falso"] = cliente.get("/auth/yo", headers=h(cajero[:-2] + "xx")).status_code
print(json.dumps(r))
'''


def _cim_comercio() -> dict:
    def historia(numero: int, actor: str, otros: list[str] | None = None) -> dict:
        return {"identificador": f"HU-{numero:02d}", "actor": actor, "otros_actores": otros or [],
                "necesidad": "Necesidad de prueba del comercio", "beneficio": "Beneficio de prueba",
                "criterios_aceptacion": ["Criterio de prueba"]}

    return {
        "actores": [
            {"identificador": "owner", "nombre": "Dueño", "descripcion": "Dueño de la tienda que administra.", "responsabilidades": ["Administrar"]},
            {"identificador": "cashier", "nombre": "Cajero", "descripcion": "Persona que cobra en la caja.", "responsabilidades": ["Vender"]},
        ],
        "historias_usuario": [historia(1, "owner"), historia(2, "owner"), historia(3, "cashier", ["owner"]), historia(4, "owner")],
        "glosario": [],
        "reglas_negocio": [],
    }


def test_la_app_generada_pide_sesion_y_respeta_los_permisos(tmp_path) -> None:
    import json
    import os
    import subprocess
    import sys

    from services.m2t_service import ensamblar, escribir_en_disco, puntos_de_extension, render_esqueleto
    from tests.test_cabecera_detalle import _derivar

    pim, psm, derivacion = _derivar()
    archivos = ensamblar(
        render_esqueleto(psm, pim, None, _cim_comercio(), derivacion.derivadas), derivacion.cuerpos, puntos_de_extension(psm, pim)
    )
    contenido = {a["ruta"]: a["contenido"] for a in archivos}
    assert "app/core/seguridad.py" in contenido
    assert "ck_app_usuarios_rol CHECK (rol IN ('owner', 'cashier'))" in contenido["sql/schema.sql"]
    destino = escribir_en_disco(archivos, "por_capas", tmp_path)
    (destino / "cliente.py").write_text(_CLIENTE_ACCESO, encoding="utf-8")
    entorno = {**os.environ, "DATABASE_URL": f"sqlite:///{(destino / 'app.db').as_posix()}"}
    salida = subprocess.run([sys.executable, "cliente.py"], cwd=destino, env=entorno, capture_output=True, text=True, timeout=120)
    assert salida.returncode == 0, salida.stderr[-3000:]
    r = json.loads(salida.stdout.strip().splitlines()[-1])

    assert r["sin_token"] == 401 and r["clave_mala"] == 401 and r["token_falso"] == 401
    assert r["dueno_crea_producto"] == 201
    codigo, cuerpo = r["cajero_crea_producto"]
    assert codigo == 403 and cuerpo["detail"]["tipo"] == "permiso" and cuerpo["detail"]["operacion"] == "OP-01"
    # La venta es del cajero y, por `otros_actores`, tambien del dueño.
    assert r["cajero_vende"] == 201 and r["dueno_vende"] == 201
    assert r["yo"] == {"usuario": "cashier", "rol": "cashier", "nombre_rol": "Cajero"}


def test_sin_personas_en_el_cim_la_app_no_pide_sesion() -> None:
    from services.m2t_service import render_esqueleto
    from tests.test_cabecera_detalle import _derivar

    pim, psm, derivacion = _derivar()
    archivos = render_esqueleto(psm, pim, None, None, derivacion.derivadas)
    assert "app/core/seguridad.py" not in archivos
    assert "requiere(" not in archivos["app/routers/product.py"]


# --------------------------------------------------------------------------
# Macro-QA: sesion por rol y sonda negativa de permisos
# --------------------------------------------------------------------------


def test_las_sondas_inician_sesion_y_prueban_el_permiso_negado() -> None:
    import httpx

    from agents.qa_agent import cabeceras_de_acceso, iniciar_sesiones, planificar_sondas, sondear
    from schemas.layers.docker import ClasificacionSonda
    from services.transformaciones.pim_a_psm import pim_a_psm

    pim = pim_valido()
    psm, _ = pim_a_psm(pim)
    permisos = permisos_de(cim_valido(), pim)
    rutas = {r["origen_pim"]: r for r in psm["rutas"]}
    recibidas: list[tuple[str, str | None]] = []

    def responder(peticion: httpx.Request) -> httpx.Response:
        if peticion.url.path == "/auth/login":
            rol = json.loads(peticion.content)["usuario"]
            return httpx.Response(200, json={"token": f"t-{rol}"})
        token = peticion.headers.get("authorization", "").removeprefix("Bearer t-") or None
        operacion = next(o for o, r in rutas.items() if r["metodo"] == peticion.method and _coincide(r["ruta"], peticion.url.path))
        recibidas.append((operacion, token))
        if token is None:
            return httpx.Response(401, json={"detail": "sin sesion"})
        if token not in permisos.de(operacion):
            return httpx.Response(403, json={"detail": {"tipo": "permiso"}})
        cuerpo = {"id": 1, "invoice_number": "F-1", "total_amount": "1.00", "status": "anulada", "invoice_count": 1}
        return httpx.Response(rutas[operacion]["codigo_exito"], json=cuerpo)

    transporte = httpx.MockTransport(responder)
    tokens = iniciar_sesiones("http://app", permisos, 5, transporte)
    assert tokens == {"store_owner": "t-store_owner", "store_clerk": "t-store_clerk"}
    encabezados, negado = cabeceras_de_acceso(permisos, tokens)
    probados: list = []
    resultados = sondear(
        "http://app", planificar_sondas(psm, pim), 5, transporte=transporte,
        encabezados=encabezados, negado=negado, permisos_probados=probados,
    )
    # Cada sonda fue con el token de un rol permitido; ninguna termino en 401 o 403.
    assert all(r.codigo_obtenido not in (401, 403) for r in resultados)
    assert any(r.clasificacion is ClasificacionSonda.CONFORME for r in resultados)
    # Todas las operaciones del fixture son de un solo rol: cada una tiene su negativa.
    assert {p.origen_pim for p in probados} == {"OP-01", "OP-02", "OP-03"}
    assert all(p.conforme and p.codigo_obtenido == 403 for p in probados)
    assert ("OP-01", "store_owner") in recibidas and ("OP-01", "store_clerk") in recibidas


def _coincide(plantilla: str, camino: str) -> bool:
    import re

    return re.fullmatch(re.sub(r"\{[^}]+\}", "[^/]+", plantilla), camino) is not None
