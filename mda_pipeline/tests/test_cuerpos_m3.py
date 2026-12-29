"""Un alta cuya postcondicion consulta la tabla de la entidad que crea (regresion M3)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest

from schemas.layers.pim import PIMArtifact
from services.m2t_service import ensamblar, escribir_en_disco, puntos_de_extension, render_esqueleto
from services.transformaciones.cuerpos import derivar_cuerpos
from services.transformaciones.pim_a_psm import pim_a_psm
from tests.test_cuerpos import _cond, _entrada, _op

_PROMEDIO = (
    "material.allInstances()->any(m | m = material_id).average_cost = "
    "(entry.allInstances()->select(e | e.material = material_id)->collect(e | e.quantity * e.unit_price)->sum()) / "
    "(entry.allInstances()->select(e | e.material = material_id)->collect(e | e.quantity)->sum())"
)


def pim_entradas() -> dict[str, Any]:
    atributo = lambda nombre, tipo, **extra: {  # noqa: E731
        "nombre": nombre, "tipo_logico": tipo, "obligatorio": True,
        "descripcion": f"Atributo {nombre} de prueba.", **extra,
    }
    return {
        "resumen": "Bodega: materiales y las entradas que suben su existencia y fijan su costo promedio.",
        "entidades": [
            {
                "identificador": "material",
                "descripcion": "Material que se guarda en la bodega.",
                "atributos": [
                    atributo("name", "texto"),
                    atributo("stock", "decimal", valor_inicial="0"),
                    atributo("average_cost", "decimal", valor_inicial="0"),
                ],
                "identificador_natural": ["name"],
            },
            {
                "identificador": "entry",
                "descripcion": "Ingreso de unidades de un material a un precio.",
                "atributos": [atributo("quantity", "decimal"), atributo("unit_price", "decimal")],
            },
        ],
        "relaciones": [
            {
                "identificador": "REL-01", "origen": "entry", "destino": "material",
                "cardinalidad": "muchos_a_uno", "obligatoria": True,
                "descripcion": "Cada entrada es de un material.",
            }
        ],
        "operaciones": [
            _op(1, "register_material", "material", "creacion", [_entrada("name", "texto")],
                [_cond("El nombre es obligatorio.", "name <> ''")],
                [_cond("El material queda registrado.", "material.allInstances()->exists(m | m.name = name)")]),
            _op(2, "register_entry", "entry", "creacion",
                [_entrada("material_id", "referencia"), _entrada("quantity", "decimal"), _entrada("unit_price", "decimal")],
                [_cond("La cantidad es positiva.", "quantity > 0"),
                 _cond("El material existe.", "material.allInstances()->exists(m | m = material_id)")],
                [_cond("La entrada queda registrada.",
                       "self.material = material_id and self.quantity = quantity and self.unit_price = unit_price"),
                 _cond("La existencia sube.",
                       "material.allInstances()->any(m | m = material_id).stock = "
                       "material.allInstances()->any(m | m = material_id).stock@pre + quantity"),
                 _cond("El costo promedio pondera todas las entradas del material.", _PROMEDIO)]),
            _op(3, "list_stocked_materials", "material", "listado", [],
                [_cond("Siempre se puede consultar.", "true")],
                [_cond("Solo los que tienen existencia.", "result->forAll(m | m.stock > 0)")],
                salida_es_coleccion=True),
        ],
    }


def _derivar(estilo: str):
    psm, _ = pim_a_psm(pim_entradas(), estilo)
    return psm, derivar_cuerpos(psm)


def test_el_pim_de_prueba_es_valido() -> None:
    PIMArtifact.model_validate(pim_entradas())


@pytest.mark.parametrize("estilo", ["por_capas", "hexagonal"])
def test_la_fila_nueva_se_persiste_antes_de_consultar_su_tabla(estilo: str) -> None:
    psm, derivacion = _derivar(estilo)
    assert {d.nombre: d.origen for d in derivacion.decisiones}["register_entry"] == "ocl"
    codigo = next(c["codigo"] for c in derivacion.cuerpos if c["origen_pim"] == "OP-02")

    persistir = "session.flush()" if estilo == "por_capas" else "uow.entries.agregar(entry)"
    assert codigo.index(persistir) < codigo.index("average_cost =")
    # La existencia no consulta la tabla de entradas: se asigna antes de persistir.
    assert codigo.index("stock =") < codigo.index(persistir)
    # La fila se agrega una sola vez.
    agregar = "uow.entries.agregar(entry)" if estilo == "hexagonal" else "session.add(entry)"
    assert codigo.count(agregar) == 1


_CLIENTE = textwrap.dedent(
    """
    import json
    from fastapi.testclient import TestClient
    from app.core.database import Base, engine
    import app.models  # registra las tablas
    from app.main import app

    Base.metadata.create_all(engine)
    c = TestClient(app)
    mid = c.post("/materials", json={{"name": "Cemento"}}).json()["id"]
    r = {{}}
    r["primera"] = c.post("{entradas}", json={{"material_id": mid, "quantity": "10", "unit_price": "2"}})
    r["segunda"] = c.post("{entradas}", json={{"material_id": mid, "quantity": "10", "unit_price": "4"}})
    r["material"] = c.get("{listado}")
    print(json.dumps({{k: [v.status_code, v.json()] for k, v in r.items()}}))
    """
)


def test_la_api_generada_calcula_el_promedio_con_la_entrada_nueva(tmp_path: Path) -> None:
    psm, derivacion = _derivar("por_capas")
    archivos = ensamblar(render_esqueleto(psm, derivadas=derivacion.derivadas), derivacion.cuerpos, puntos_de_extension(psm))
    rutas = {r["origen_pim"]: r for r in psm["rutas"]}
    destino = escribir_en_disco(archivos, "m3", tmp_path)
    (destino / "cliente.py").write_text(
        _CLIENTE.format(entradas=rutas["OP-02"]["ruta"], listado=rutas["OP-03"]["ruta"]), encoding="utf-8"
    )
    entorno = {**os.environ, "DATABASE_URL": f"sqlite:///{(destino / 'app.db').as_posix()}"}
    salida = subprocess.run(
        [sys.executable, "cliente.py"], cwd=destino, env=entorno, capture_output=True, text=True, timeout=120
    )
    assert salida.returncode == 0, salida.stderr[-3000:]
    r = json.loads(salida.stdout.strip().splitlines()[-1])

    assert r["primera"][0] == 201, r["primera"]
    assert r["segunda"][0] == 201, r["segunda"]
    assert r["material"][0] == 200, r["material"]
    (material,) = r["material"][1]
    assert float(material["stock"]) == 20
    assert float(material["average_cost"]) == 3
