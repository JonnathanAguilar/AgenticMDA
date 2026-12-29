"""Medicion honesta (M5): sondas que respetan la existencia, tasa semantica y aceptacion congelada."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from agents.qa_agent import efectos_de_existencia, planificar_sondas
from schemas.layers.aceptacion import (
    EstadoCriterio,
    PlanAceptacion,
    ResultadoCriterio,
    contexto_aceptacion,
    resumir,
)
from schemas.layers.docker import Metricas
from services import aceptacion_congelada as ac
from services.transformaciones.pim_a_psm import pim_a_psm
from tests.test_cabecera_detalle import pim_comercio

REGRESION_M4 = Path(__file__).resolve().parents[2] / "evaluacion" / "regresion" / "M4"


# --------------------------------------------------------------------------
# Sondas que mueven una existencia
# --------------------------------------------------------------------------


def test_las_postcondiciones_dicen_que_consume_y_que_repone() -> None:
    efectos = efectos_de_existencia(pim_comercio())
    assert "quantity" in efectos.consumen["OP-03"]  # la venta resta la cantidad de cada linea
    assert "quantity" in efectos.reponen["OP-04"]  # la compra la suma
    assert "OP-01" not in efectos.consumen
    assert efectos.acumulados == {"stock"}


def test_se_resta_poco_se_repone_mucho_y_lo_que_consume_va_al_final() -> None:
    pim = pim_comercio()
    psm, _ = pim_a_psm(pim)
    sondas = planificar_sondas(psm, pim)
    por_operacion = {s.origen_pim: s for s in sondas}

    def campo(sonda, nombre):
        return next(c.valor for c in sonda.campos if c.nombre == nombre)

    # El alta del producto nace con una existencia que alcanza para lo que se consume.
    assert campo(por_operacion["OP-01"], "stock") == 100
    assert campo(por_operacion["OP-03"], "lines")[0]["quantity"] == 1
    assert campo(por_operacion["OP-04"], "lines")[0]["quantity"] == 100
    orden = [s.origen_pim for s in sondas]
    assert orden.index("OP-04") < orden.index("OP-03")


@pytest.mark.skipif(not (REGRESION_M4 / "complejo" / "c6").is_dir(), reason="sin la regresion de M4")
def test_el_complejo_c6_de_m4_ya_no_consume_sin_existencia() -> None:
    """Las 3 rutas no conformes del cierre de M4: perdida, movimiento y venta sin existencia."""
    base = REGRESION_M4 / "complejo" / "c6"
    pim = json.loads((base / "pim.json").read_text(encoding="utf-8"))
    psm = json.loads((base / "psm.json").read_text(encoding="utf-8"))
    efectos = efectos_de_existencia(pim)
    sondas = planificar_sondas(psm, pim)
    existencia, consumido = 0, 0
    for sonda in sondas:
        cantidad = next((c.valor for c in sonda.campos if c.nombre == "quantity"), None)
        if cantidad is None:
            continue
        if sonda.origen_pim in efectos.consumen:
            consumido += float(cantidad)
            # Lo que se consume nunca supera lo repuesto hasta ese momento.
            assert consumido <= existencia, sonda.origen_pim
        elif sonda.origen_pim in efectos.reponen:
            existencia += float(cantidad)
    assert consumido > 0
    # El aviso de reposicion exige `stock < minimum_quantity`: el minimo nace por encima
    # de lo repuesto, para que el aviso tambien se pueda sondear.
    assert efectos.umbrales == {"minimum_quantity"}
    alta = next(s for s in sondas if s.origen_pim == "OP-02")
    assert next(c.valor for c in alta.campos if c.nombre == "minimum_quantity") == "1000.00"


# --------------------------------------------------------------------------
# Tasa semantica
# --------------------------------------------------------------------------


def _metricas(**cambios) -> Metricas:
    base = {
        "rutas_totales": 10, "conformes": 8, "codigo_inesperado": 0, "rechazos_4xx": 0,
        "errores_5xx": 1, "sin_respuesta": 0, "rechazos_regla": 1, "tasa_conformidad": 0.8,
        "tasa_conformidad_ajustada": 0.8889,
    }
    return Metricas.model_validate({**base, **cambios})


def test_la_tasa_semantica_descuenta_las_conformes_que_incumplen_postcondiciones() -> None:
    assert _metricas().tasa_semantica == 0.8
    # La venta del medio c5 de M4: 201 con los totales en 0.
    assert _metricas(conformes_que_incumplen=2).tasa_semantica == 0.6
    assert "tasa_semantica" in _metricas().model_dump()
    vacia = _metricas(rutas_totales=0, conformes=0, errores_5xx=0, rechazos_regla=0, tasa_conformidad=0)
    assert vacia.tasa_semantica == 0.0


# --------------------------------------------------------------------------
# Criterios de aceptacion congelados
# --------------------------------------------------------------------------


def _borrador(tmp_path: Path) -> Path:
    """Una carpeta de caso como las de corpus/casos: texto.md y su hoja en borrador."""
    carpeta = tmp_path / "caso"
    carpeta.mkdir(parents=True)
    (carpeta / "texto.md").write_bytes(b"Vendemos productos.\nCada venta suma sus lineas.\n")
    ruta = carpeta / "aceptacion.json"
    ruta.write_text(json.dumps({
        "caso": "caso", "version": 1, "estado": "borrador", "texto": str(carpeta / "texto.md"),
        "criterios": [
            {"identificador": "CA-01", "funcionalidad": "ventas", "texto": "Una venta con dos productos suma sus lineas.",
             "origen": "Cada venta suma sus lineas"},
            {"identificador": "CA-02", "funcionalidad": "inventario", "texto": "Vender baja la existencia del producto.",
             "origen": "Vendemos productos"},
        ],
    }), encoding="utf-8")
    return ruta


def test_congelar_fija_la_fecha_y_los_dos_hashes(tmp_path: Path) -> None:
    import hashlib

    ruta = _borrador(tmp_path)
    texto = ruta.with_name("texto.md")
    congelado = ac.congelar(ruta, hoy=date(2026, 10, 17))
    assert congelado.estado is ac.EstadoCriterios.CONGELADO
    assert congelado.congelado_el == "2026-10-17"
    assert congelado.sha256 == ac.huella(congelado.criterios)
    # Sobre los bytes tal cual, sin normalizar.
    assert congelado.texto_sha256 == hashlib.sha256(texto.read_bytes()).hexdigest()
    releida = ac.leer(ruta)
    assert (releida.sha256, releida.texto_sha256) == (congelado.sha256, congelado.texto_sha256)
    # Los campos de la hoja sobreviven a la reescritura, y el archivo queda en LF.
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    assert datos["texto"] == str(texto)
    assert [c["origen"] for c in datos["criterios"]] == ["Cada venta suma sus lineas", "Vendemos productos"]
    assert b"\r\n" not in ruta.read_bytes()
    ac.verificar(releida, texto)
    with pytest.raises(ValueError, match="ya esta congelado"):
        ac.congelar(ruta)


def test_un_texto_cambiado_despues_de_congelar_no_se_mide(tmp_path: Path) -> None:
    ruta = _borrador(tmp_path)
    texto = ruta.with_name("texto.md")
    ac.congelar(ruta)
    original = texto.read_bytes()
    texto.write_bytes(original.replace(b"suma", b"sumo"))
    with pytest.raises(ValueError, match="texto_sha256 esperado"):
        ac.verificar(ac.leer(ruta), texto)
    # Tambien un cambio que la normalizacion borraria: el hash es de los bytes.
    texto.write_bytes(original.replace(b"\n", b"\r\n"))
    with pytest.raises(ValueError, match="texto_sha256 esperado"):
        ac.verificar(ac.leer(ruta), texto)


def test_una_hoja_en_borrador_no_se_mide(tmp_path: Path) -> None:
    ruta = _borrador(tmp_path)
    with pytest.raises(ValueError, match="sigue en borrador"):
        ac.verificar(ac.leer(ruta), ruta.with_name("texto.md"))


def test_el_origen_de_un_criterio_entra_en_su_hash(tmp_path: Path) -> None:
    ruta = _borrador(tmp_path)
    ac.congelar(ruta)
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    datos["criterios"][0]["origen"] = "Otra frase del texto"
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    with pytest.raises(ValueError, match="cambiaron despues de congelarlos"):
        ac.leer(ruta)


def test_un_criterio_cambiado_despues_de_congelar_no_carga(tmp_path: Path) -> None:
    ruta = _borrador(tmp_path)
    ac.congelar(ruta)
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    datos["criterios"][0]["texto"] = "Una venta con dos productos suma sus lineas y algo mas."
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    with pytest.raises(ValueError, match="cambiaron despues de congelarlos"):
        ac.leer(ruta)


def test_solo_se_mide_con_criterios_congelados(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ac, "DIRECTORIO", tmp_path)
    ruta = _borrador(tmp_path)
    assert ac.congelados_de("caso") is None  # en borrador
    assert ac.congelados_de("otro") is None  # sin archivo
    ac.congelar(ruta)
    assert ac.congelados_de("caso").version == 1


@pytest.mark.parametrize("ruta", sorted(ac.DIRECTORIO.glob("*/aceptacion.json")), ids=lambda p: p.parent.name)
def test_los_criterios_de_los_casos_son_validos(ruta: Path) -> None:
    criterios = ac.leer(ruta)
    assert criterios.caso == ruta.parent.name


def test_cada_criterio_congelado_es_una_pseudo_historia_que_el_plan_acepta(tmp_path: Path) -> None:
    from tests.fixtures.artefactos import cim_valido, pim_valido, psm_valido

    criterios = ac.congelar(_borrador(tmp_path)).model_dump(mode="json")
    historias = ac.como_historias(criterios)
    assert [h["identificador"] for h in historias] == ["CA-01", "CA-02"]
    cim = {**cim_valido(), "historias_usuario": historias}
    plan = {
        "escenarios": [],
        "no_verificables": [
            {"historia": "CA-01", "criterio": 1, "motivo": "La prueba no tiene una operacion que la ejercite."},
            {"historia": "CA-02", "criterio": 1, "motivo": "La prueba no tiene una operacion que la ejercite."},
        ],
    }
    PlanAceptacion.model_validate(plan, context=contexto_aceptacion(cim, pim_valido(), psm_valido()))
    # Un criterio olvidado se rechaza igual que con las historias del CIM.
    with pytest.raises(ValueError, match="criterios sin escenario ni motivo"):
        PlanAceptacion.model_validate(
            {**plan, "no_verificables": plan["no_verificables"][:1]},
            context=contexto_aceptacion(cim, pim_valido(), psm_valido()),
        )


def test_la_tasa_de_aceptacion_es_sobre_todos_los_criterios() -> None:
    criterios = [
        ResultadoCriterio(historia="CA-01", criterio=1, texto="a", estado=EstadoCriterio.CUMPLE),
        ResultadoCriterio(historia="CA-02", criterio=1, texto="b", estado=EstadoCriterio.NO_VERIFICABLE),
        ResultadoCriterio(historia="CA-03", criterio=1, texto="c", estado=EstadoCriterio.NO_CUMPLE),
        ResultadoCriterio(historia="CA-04", criterio=1, texto="d", estado=EstadoCriterio.NO_EJECUTADO),
    ]
    resumen = resumir(criterios, congelados={"caso": "caso", "version": 1, "sha256": "abc"})
    assert resumen.tasa_cumplimiento == 0.5  # sobre los comprobados
    assert resumen.tasa_aceptacion == 0.25  # sobre todos: el instrumento fijo
    assert resumen.model_dump()["congelados"]["sha256"] == "abc"


# --------------------------------------------------------------------------
# Aclaraciones congeladas: las respuestas del autor a las preguntas del agente
# --------------------------------------------------------------------------


def _con_aclaraciones(tmp_path: Path, respuesta: str | None = "Solo el dueño anula.") -> tuple[Path, Path]:
    ruta = _borrador(tmp_path)
    aclaraciones = ruta.with_name("aclaraciones.json")
    aclaraciones.write_text(json.dumps({
        "caso": "caso",
        "preguntas": [{
            "identificador": "PA-01", "tema": "actores", "pregunta": "¿Quién puede anular una venta?",
            "motivo": "El texto no dice quién anula.", "opciones_sugeridas": [], "respuesta": respuesta,
        }],
    }, ensure_ascii=False), encoding="utf-8")
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    datos["aclaraciones"] = str(aclaraciones)
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    return ruta, aclaraciones


def test_las_aclaraciones_se_congelan_y_se_verifican_con_la_hoja(tmp_path: Path) -> None:
    ruta, aclaraciones = _con_aclaraciones(tmp_path)
    congelado = ac.congelar(ruta)
    assert congelado.aclaraciones_sha256 == ac.huella_texto(aclaraciones)
    texto = ruta.with_name("texto.md")
    ac.verificar(ac.leer(ruta), texto, aclaraciones)
    with pytest.raises(ValueError, match="se congelo con aclaraciones y no se pasaron"):
        ac.verificar(ac.leer(ruta), texto)
    aclaraciones.write_text(aclaraciones.read_text(encoding="utf-8").replace("dueño", "cajero"), encoding="utf-8")
    with pytest.raises(ValueError, match="aclaraciones_sha256 esperado"):
        ac.verificar(ac.leer(ruta), texto, aclaraciones)


def test_no_se_congela_con_preguntas_sin_responder(tmp_path: Path) -> None:
    ruta, _ = _con_aclaraciones(tmp_path, respuesta=None)
    with pytest.raises(ValueError, match=r"sin responder: \['PA-01'\]"):
        ac.congelar(ruta)
    # Una respuesta vacia es una pregunta omitida a proposito: si se congela.
    ruta_omitida, _ = _con_aclaraciones(tmp_path / "otra", respuesta="")
    assert ac.congelar(ruta_omitida).aclaraciones_sha256


def test_una_hoja_sin_aclaraciones_no_se_mide_con_aclaraciones(tmp_path: Path) -> None:
    ruta = _borrador(tmp_path)
    ac.congelar(ruta)
    extra = tmp_path / "aclaraciones.json"
    extra.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="se congelo sin aclaraciones"):
        ac.verificar(ac.leer(ruta), ruta.with_name("texto.md"), extra)


def test_las_respuestas_entran_al_texto_como_en_la_inspeccion(tmp_path: Path) -> None:
    from schemas.layers.aclaraciones import texto_con_aclaraciones

    _, aclaraciones = _con_aclaraciones(tmp_path)
    texto = texto_con_aclaraciones("Vendo abarrotes.", ac.leer_aclaraciones(aclaraciones).model_dump(mode="json"))
    assert texto.startswith("Vendo abarrotes.") and "Respuesta: Solo el dueño anula." in texto
