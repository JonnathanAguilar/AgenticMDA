"""Cuentas de la plataforma (ADR-054): primer ingreso, gestión por el administrador y clave propia."""

from __future__ import annotations

import json
import os
import subprocess
import sys

from services.transformaciones.permisos import Permisos, Rol

_CLIENTE = '''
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
h = lambda t: {"Authorization": f"Bearer {t}"}
login = lambda u, c: cliente.post("/auth/login", json={"usuario": u, "clave": c})

r = {}
r["estado_inicial"] = cliente.get("/auth/estado").json()
r["sin_usuarios_de_prueba"] = login("owner", "owner").status_code
primera = cliente.post("/auth/primer-ingreso", json={"usuario": "ana", "clave": "secreta1"})
r["primer_ingreso"] = [primera.status_code, primera.json().get("rol")]
ana = primera.json()["token"]
r["segundo_primer_ingreso"] = cliente.post("/auth/primer-ingreso", json={"usuario": "otro", "clave": "secreta1"}).status_code
r["clave_corta"] = cliente.post("/auth/cuentas", json={"usuario": "luis", "rol": "cashier", "clave": "123"}, headers=h(ana)).status_code
r["rol_inexistente"] = cliente.post("/auth/cuentas", json={"usuario": "luis", "rol": "jefe", "clave": "caja1234"}, headers=h(ana)).status_code
r["crea_cajero"] = cliente.post("/auth/cuentas", json={"usuario": "luis", "rol": "cashier", "clave": "caja1234"}, headers=h(ana)).status_code
r["repetida"] = cliente.post("/auth/cuentas", json={"usuario": "luis", "rol": "cashier", "clave": "caja1234"}, headers=h(ana)).status_code
luis = login("luis", "caja1234").json()["token"]
r["cajero_no_administra"] = cliente.get("/auth/cuentas", headers=h(luis)).status_code
r["clave_actual_mala"] = cliente.post("/auth/clave", json={"actual": "x", "nueva": "nueva123"}, headers=h(luis)).status_code
r["cambia_su_clave"] = cliente.post("/auth/clave", json={"actual": "caja1234", "nueva": "nueva123"}, headers=h(luis)).status_code
r["entra_con_la_nueva"] = login("luis", "nueva123").status_code
r["no_con_la_vieja"] = login("luis", "caja1234").status_code
r["desactiva"] = cliente.patch("/auth/cuentas/luis", json={"activa": False}, headers=h(ana)).json()
desactivado = login("luis", "nueva123")
r["desactivada_no_entra"] = [desactivado.status_code, desactivado.json()["detail"]]
r["se_desactiva_a_si_misma"] = cliente.patch("/auth/cuentas/ana", json={"activa": False}, headers=h(ana)).status_code
r["restablece"] = cliente.patch("/auth/cuentas/luis", json={"activa": True, "clave": "otra1234"}, headers=h(ana)).status_code
r["entra_restablecido"] = login("luis", "otra1234").status_code
r["cuentas"] = cliente.get("/auth/cuentas", headers=h(ana)).json()
with engine.connect() as c:
    r["clave_cifrada"] = all("$" in f.clave_hash and "otra1234" not in f.clave_hash for f in c.execute(text("SELECT clave_hash FROM app_usuarios")))
print(json.dumps(r))
'''


def test_el_administrador_es_el_rol_con_mas_operaciones_y_no_un_dueno_de_su_registro() -> None:
    permisos = Permisos(
        roles=[Rol("cashier", "Cajero"), Rol("owner", "Dueño"), Rol("client", "Cliente")],
        por_operacion={"OP-01": ["owner"], "OP-02": ["owner", "cashier"], "OP-03": ["client", "owner", "cashier"]},
        duenos={"client": "customer"},
    )
    assert permisos.administrador == "owner"
    # Si todos son duenos de su registro (el personal de bodega), igual hay administrador.
    todos = Permisos(roles=[Rol("keeper", "Bodeguero"), Rol("manager", "Gerente")],
                     por_operacion={"OP-01": ["manager"]}, duenos={"keeper": "staff", "manager": "staff"})
    assert todos.administrador == "manager"


def test_sin_usuarios_de_prueba_la_primera_visita_crea_al_administrador_y_este_gestiona_las_cuentas(tmp_path) -> None:
    from services.m2t_service import ensamblar, escribir_en_disco, puntos_de_extension, render_esqueleto
    from tests.test_cabecera_detalle import _derivar
    from tests.test_permisos import _cim_comercio

    pim, psm, derivacion = _derivar()
    archivos = ensamblar(
        render_esqueleto(psm, pim, None, _cim_comercio(), derivacion.derivadas), derivacion.cuerpos, puntos_de_extension(psm, pim)
    )
    contenido = {a["ruta"]: a["contenido"] for a in archivos}
    assert 'ADMINISTRADOR: str = "owner"' in contenido["app/core/seguridad.py"]
    assert "activa BOOLEAN NOT NULL DEFAULT TRUE" in contenido["sql/schema.sql"]
    destino = escribir_en_disco(archivos, "por_capas", tmp_path)
    (destino / "cliente.py").write_text(_CLIENTE, encoding="utf-8")
    entorno = {
        **os.environ,
        "DATABASE_URL": f"sqlite:///{(destino / 'app.db').as_posix()}",
        "USUARIOS_DE_PRUEBA": "false",
    }
    salida = subprocess.run([sys.executable, "cliente.py"], cwd=destino, env=entorno, capture_output=True, text=True, timeout=120)
    assert salida.returncode == 0, salida.stderr[-3000:]
    r = json.loads(salida.stdout.strip().splitlines()[-1])

    assert r["estado_inicial"] == {
        "demostracion": False, "hay_cuentas": False, "administrador": "owner", "nombre_administrador": "Dueño",
    }
    assert r["sin_usuarios_de_prueba"] == 401
    assert r["primer_ingreso"] == [201, "owner"]
    assert r["segundo_primer_ingreso"] == 409
    assert (r["clave_corta"], r["rol_inexistente"], r["crea_cajero"], r["repetida"]) == (422, 422, 201, 409)
    assert r["cajero_no_administra"] == 403
    assert (r["clave_actual_mala"], r["cambia_su_clave"], r["entra_con_la_nueva"], r["no_con_la_vieja"]) == (422, 200, 200, 401)
    assert r["desactiva"]["activa"] is False
    assert r["desactivada_no_entra"][0] == 401 and "desactivada" in r["desactivada_no_entra"][1]
    assert r["se_desactiva_a_si_misma"] == 409
    assert (r["restablece"], r["entra_restablecido"]) == (200, 200)
    assert r["cuentas"] == [
        {"usuario": "ana", "rol": "owner", "nombre_rol": "Dueño", "activa": True},
        {"usuario": "luis", "rol": "cashier", "nombre_rol": "Cajero", "activa": True},
    ]
    assert r["clave_cifrada"] is True
