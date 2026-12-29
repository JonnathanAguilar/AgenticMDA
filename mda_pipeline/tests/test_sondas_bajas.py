"""Sondas de las bajas de catalogo y de las fechas que el OCL compara con `ahora`."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import httpx

from agents.qa_agent import fechas_futuras, planificar_sondas, sondear, valor_sintetico
from schemas.layers.docker import ClasificacionSonda
from services.transformaciones.cim_a_pim import ensamblar_pim
from services.transformaciones.crud import completar_crud, maestras
from services.transformaciones.pim_a_psm import pim_a_psm

REFERENCIAS = Path(__file__).resolve().parents[1] / "benchmarks" / "referencias"


def _artefactos(caso: str = "facturacion_tienda") -> tuple[dict[str, Any], dict[str, Any]]:
    def leer(nombre: str) -> dict:
        return json.loads((REFERENCIAS / caso / "v4" / f"{nombre}.json").read_text(encoding="utf-8"))

    cim = leer("cim")
    pim = ensamblar_pim(completar_crud(leer("pim"), cim), cim)
    psm, _ = pim_a_psm(pim)
    return pim, psm


class _Servicio:
    """Simula la app: cada alta crea una fila nueva y la baja solo acepta una fila que nadie uso."""

    def __init__(self, usadas: set[int]) -> None:
        self.siguiente = 1
        self.usadas = usadas
        self.peticiones: list[str] = []

    def __call__(self, peticion: httpx.Request) -> httpx.Response:
        self.peticiones.append(f"{peticion.method} {peticion.url.path}")
        if peticion.method == "POST":
            fila = {"id": self.siguiente}
            self.siguiente += 1
            return httpx.Response(201, json=fila)
        if peticion.method == "DELETE":
            ident = int(peticion.url.path.rsplit("/", 1)[-1])
            if ident in self.usadas:
                return httpx.Response(422, json={"detail": "Ningun registro usa esta fila.", "tipo": "regla_negocio"})
            return httpx.Response(200, json={"id": ident})
        return httpx.Response(200, json={})


def test_la_baja_de_un_catalogo_lleva_un_alta_desechable() -> None:
    pim, psm = _artefactos()
    catalogos = set(maestras(pim))
    bajas = [s for s in planificar_sondas(psm, pim) if s.metodo == "DELETE" and s.entidad in catalogos]

    assert bajas
    for baja in bajas:
        assert baja.preparacion is not None
        assert baja.preparacion.metodo == "POST" and baja.preparacion.entidad == baja.entidad
        textos = [c.valor for c in baja.preparacion.campos if isinstance(c.valor, str)]
        assert all(not t.startswith("sonda-") for t in textos)


def test_la_fila_desechable_usa_otro_valor_de_una_enumeracion() -> None:
    """Farmacia R3: role_name era unico y solo admitia 'dueno' o 'empleado'; la copia chocaba."""
    pim, psm = _artefactos("kardex_llantas")
    sondas = planificar_sondas(psm, pim)
    alta = next(s for s in sondas if s.metodo == "POST" and s.entidad == "role" and s.fase == 0)
    copia = next(s for s in sondas if s.metodo == "DELETE" and s.entidad == "role").preparacion
    original = next(c.valor for c in alta.campos if c.nombre == "role_name")
    nuevo = next(c.valor for c in copia.campos if c.nombre == "role_name")
    admitidos = next(a["valores_admitidos"] for e in pim["entidades"] if e["identificador"] == "role"
                     for a in e["atributos"] if a["nombre"] == "role_name")

    assert nuevo != original and {nuevo, original} <= set(admitidos)


def test_un_alta_que_choca_con_una_fila_unica_sembrada_se_reintenta_con_otro_valor() -> None:
    """Farmacia R3b: el rol 'dueno' ya estaba sembrado para iniciar sesion y role_name es unico."""
    pim, psm = _artefactos("kardex_llantas")
    alta = next(s for s in planificar_sondas(psm, pim) if s.metodo == "POST" and s.entidad == "role" and s.fase == 0)
    sembrado = next(c.valor for c in alta.campos if c.nombre == "role_name")
    enviados: list[str] = []

    def servicio(peticion: httpx.Request) -> httpx.Response:
        valor = json.loads(peticion.content)["role_name"]
        enviados.append(valor)
        if valor == sembrado:
            return httpx.Response(422, json={"detail": "Los datos incumplen la restriccion 'uq_roles_role_name'.",
                                             "tipo": "regla_negocio", "restriccion": "uq_roles_role_name"})
        return httpx.Response(201, json={"id": 2, "role_name": valor})

    [resultado] = sondear("http://prueba", [alta], 5, transporte=httpx.MockTransport(servicio))

    assert resultado.clasificacion is ClasificacionSonda.CONFORME
    assert enviados[0] == sembrado and enviados[1] != sembrado


def test_la_anulacion_de_un_documento_no_crea_otro() -> None:
    pim, psm = _artefactos()
    catalogos = set(maestras(pim))
    otras = [s for s in planificar_sondas(psm, pim) if s.metodo == "DELETE" and s.entidad not in catalogos]

    assert all(s.preparacion is None for s in otras)


def test_la_baja_borra_la_fila_desechable_y_no_la_usada() -> None:
    pim, psm = _artefactos()
    sondas = [s for s in planificar_sondas(psm, pim) if s.entidad == "customer"]
    # Las altas de las sondas crean las filas 1..n; todas quedan "usadas" por documentos.
    altas = sum(1 for s in sondas if s.metodo == "POST" and s.preparacion is None and s.fase == 0)
    servicio = _Servicio(usadas=set(range(1, altas + 1)))

    resultados = sondear("http://prueba", sondas, 5, transporte=httpx.MockTransport(servicio))

    baja = next(r for r in resultados if r.metodo.value == "DELETE")
    assert baja.clasificacion is ClasificacionSonda.CONFORME
    assert baja.ruta_invocada == f"/customers/{altas + 1}"


def test_la_prueba_del_dueno_no_corre_en_un_borrado() -> None:
    pim, psm = _artefactos()
    baja = next(s for s in planificar_sondas(psm, pim) if s.metodo == "DELETE" and s.entidad == "customer")
    servicio = _Servicio(usadas=set())
    probados: list = []

    sondear(
        "http://prueba", [baja], 5, transporte=httpx.MockTransport(servicio),
        capturados_iniciales={"customer": {"id": 1}},
        propios={baja.origen_pim: ("cliente", {}, ["customer_id"], 1)}, duenos_probados=probados,
    )

    assert probados == []
    assert sum(p.startswith("DELETE") for p in servicio.peticiones) == 1


def test_una_fecha_que_el_ocl_exige_posterior_a_ahora_es_futura() -> None:
    pim = {"operaciones": [{"precondiciones": [
        {"ocl": "lines->forAll(l | batch.allInstances()->select(b | b.product = l.product)"
                "->forAll(b | b.expiry_date > ahora))"},
        {"ocl": "ahora <= self.valid_until"},
        {"ocl": "self.sale_date <= ahora"},
    ]}]}

    assert fechas_futuras(pim) == {"expiry_date", "valid_until"}
    assert date.fromisoformat(valor_sintetico("date", 1, futura=True)) > date.today()
    assert valor_sintetico("date", 1) == valor_sintetico("date", 1, futura=False)


def test_el_oraculo_recibe_las_entradas_del_reintento_y_no_las_del_alta_rechazada() -> None:
    """Complejo: el rol reintentado se guardo bien, pero el oraculo lo comparaba con el primer valor."""
    from services.oraculo import Contrato, Postcondicion

    pim, psm = _artefactos("kardex_llantas")
    alta = next(s for s in planificar_sondas(psm, pim) if s.metodo == "POST" and s.entidad == "role" and s.fase == 0)
    sembrado = next(c.valor for c in alta.campos if c.nombre == "role_name")

    def servicio(peticion: httpx.Request) -> httpx.Response:
        valor = json.loads(peticion.content)["role_name"]
        if valor == sembrado:
            return httpx.Response(422, json={"detail": "uq", "tipo": "regla_negocio", "restriccion": "uq_roles_role_name"})
        return httpx.Response(201, json={"id": 2, "role_name": valor})

    class _Oraculo:
        error = None

        def __init__(self) -> None:
            self.previos: list[dict] = []
            self.verificados: list[dict] = []

        def previo(self, op: str, e: dict, ficha: int) -> None:
            self.previos.append(dict(e))

        def verificar(self, op: str, e: dict, result: Any, ficha: int) -> list:
            self.verificados.append(dict(e))
            return [[0, e.get("role_name") == (result or {}).get("role_name"), None]]

    oraculo = _Oraculo()
    contrato = Contrato(alta.origen_pim, postcondiciones=[Postcondicion(0, "Queda guardado el rol.", "x", codigo="x")])
    [resultado] = sondear("http://prueba", [alta], 5, transporte=httpx.MockTransport(servicio),
                          oraculo=oraculo, contratos_por_op={alta.origen_pim: contrato})

    assert resultado.clasificacion is ClasificacionSonda.CONFORME
    assert oraculo.verificados[-1]["role_name"] != sembrado
    assert oraculo.previos[-1]["role_name"] == oraculo.verificados[-1]["role_name"]
    assert all(p.cumple is True for p in resultado.postcondiciones)
