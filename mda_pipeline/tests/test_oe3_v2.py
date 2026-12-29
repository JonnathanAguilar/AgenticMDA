"""OE3 v2 (M6c): entradas congeladas v3, metricas sin referencias manuales y regla de escalado."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from benchmarks import oe3


def _ensayo(caso: str, estado: str = "valido", costo: float | None = 0.01, **metricas) -> dict:
    return {
        "caso": caso, "estado": estado, "agente": "PIM", "modelo": "m", "intentos": 1,
        "detalle_intentos": [{"desenlace": "valido" if estado == "valido" else "rechazado", "tokens": {"total": 10}}],
        "tokens": {"total": 10}, "segundos": 1.0, "costo_usd": costo, "metricas_v2": metricas,
    }


# --------------------------------------------------------------------------
# Consistencia entre repeticiones
# --------------------------------------------------------------------------


def test_la_consistencia_es_el_jaccard_medio_por_caso() -> None:
    ensayos = [
        _ensayo("a", entidades=["product", "sale"]),
        _ensayo("a", entidades=["product", "sale"]),
        _ensayo("a", entidades=["product", "invoice"]),
        _ensayo("b", entidades=["client"]),
        _ensayo("b", entidades=["client"]),
    ]
    # caso a: pares 1.0, 1/3, 1/3 -> 0.5556; caso b: 1.0 -> media 0.7778
    assert oe3.consistencia(ensayos, "entidades") == pytest.approx(0.7778, abs=1e-4)


def test_un_caso_con_una_sola_repeticion_no_aporta_consistencia() -> None:
    assert oe3.consistencia([_ensayo("a", glosario=["x"])], "glosario") is None


def test_la_celda_promedia_las_metricas_de_los_validos() -> None:
    fila = oe3.resumir_celda_v2([
        _ensayo("a", transformable=True, derivacion_sin_llm=0.8),
        _ensayo("a", transformable=False, derivacion_sin_llm=None),
        _ensayo("a", estado="agotado", transformable=True, derivacion_sin_llm=0.1),
    ])
    assert fila["exito_final"] == pytest.approx(0.6667, abs=1e-4)
    assert fila["metricas_v2"]["transformable_a_psm"] == 0.5
    assert fila["metricas_v2"]["derivacion_sin_llm"] == 0.8
    assert fila["costo_medio_ensayo_usd"] == 0.01


# --------------------------------------------------------------------------
# Metricas del CODE
# --------------------------------------------------------------------------


def _sonda(op: str, clasificacion: str = "conforme", cumple: bool | None = None) -> dict:
    sonda = {
        "metodo": "GET", "ruta": f"/{op}", "ruta_invocada": f"/{op}", "origen_pim": op,
        "codigo_esperado": 200, "codigo_obtenido": 200 if clasificacion == "conforme" else 500,
        "clasificacion": clasificacion, "segundos": 0.1,
    }
    if cumple is not None:
        sonda["postcondiciones"] = [{"indice": 0, "texto": "post", "ocl": "true", "cumple": cumple}]
    return sonda


def test_la_tasa_semantica_del_llm_solo_mira_las_rutas_que_escribio_el_modelo() -> None:
    code = {"cuerpos": [
        {"operacion": "OP-01", "nombre": "a", "origen": "plantilla"},
        {"operacion": "OP-02", "nombre": "b", "origen": "llm"},
        {"operacion": "OP-03", "nombre": "c", "origen": "llm"},
    ]}
    informe = {
        "sondas": [_sonda("OP-01"), _sonda("OP-02", cumple=True), _sonda("OP-03", cumple=False)],
        "metricas": {"tasa_semantica": 0.6667},
        "aceptacion": {"criterios": [{"estado": "cumple"}, {"estado": "no_cumple"}, {"estado": "no_verificable"},
                                     {"estado": "cumple"}]},
    }
    datos = oe3.metricas_code(code, informe)
    assert datos["operaciones_llm"] == ["OP-02", "OP-03"]
    assert datos["tasa_semantica_llm"] == 0.5
    assert datos["rutas_llm"] == 2
    # Cumplidos sobre TODOS los criterios (M5): lo no verificable no se descuenta.
    assert datos["aceptacion"] == 0.5


def test_sin_cuerpos_del_llm_la_tasa_no_aplica() -> None:
    code = {"cuerpos": [{"operacion": "OP-01", "nombre": "a", "origen": "ocl"}]}
    datos = oe3.metricas_code(code, {"sondas": [_sonda("OP-01")], "metricas": {}})
    assert datos["tasa_semantica_llm"] is None


# --------------------------------------------------------------------------
# Regla y escalado
# --------------------------------------------------------------------------


def _regla() -> oe3.ReglaV2:
    return oe3.ReglaV2(
        validez={"CODE": 0.9},
        metricas={"CODE": {"aceptacion": 0.8, "tasa_semantica_llm": 0.9}},
        principal={"CODE": "aceptacion"},
    )


@pytest.mark.parametrize("fila, cumple, motivo", [
    ({"exito_final": 0.85, "metricas_v2": {}}, False, "validez 0.85 < 0.9"),
    ({"exito_final": 1.0, "metricas_v2": {"aceptacion": 0.7, "tasa_semantica_llm": 1.0}}, False, "aceptacion 0.7 < 0.8"),
    ({"exito_final": 1.0, "metricas_v2": {"aceptacion": 0.9, "tasa_semantica_llm": 0.95}}, True, "cumple los umbrales"),
])
def test_la_regla_exige_validez_y_todas_las_metricas(fila: dict, cumple: bool, motivo: str) -> None:
    assert _regla().cumple("CODE", fila)[:2] == (cumple, motivo)


def test_una_metrica_que_no_aplica_no_hace_fallar() -> None:
    cumple, _, no_aplican = _regla().cumple("CODE", {"exito_final": 1.0, "metricas_v2": {"aceptacion": 0.9}})
    assert cumple and no_aplican == ["tasa_semantica_llm"]


def test_el_escalado_se_detiene_en_el_primero_que_cumple() -> None:
    filas = {
        "barato": {"exito_final": 1.0, "metricas_v2": {"aceptacion": 0.6, "tasa_semantica_llm": 1.0}},
        "medio": {"exito_final": 1.0, "metricas_v2": {"aceptacion": 0.85, "tasa_semantica_llm": 0.95}},
        "caro": {"exito_final": 1.0, "metricas_v2": {"aceptacion": 1.0, "tasa_semantica_llm": 1.0}},
    }
    evaluados: list[str] = []

    def evaluar(modelo: str) -> dict:
        evaluados.append(modelo)
        return filas[modelo]

    resultado = oe3.escalar_v2("CODE", ["barato", "medio", "caro"], evaluar, _regla())
    assert resultado["elegido"] == "medio" and resultado["conforme"]
    assert evaluados == ["barato", "medio"]  # el caro no se paga


def test_si_ninguno_cumple_se_propone_el_mejor_no_conforme() -> None:
    filas = {
        "a": {"exito_final": 1.0, "metricas_v2": {"aceptacion": 0.6}},
        "b": {"exito_final": 1.0, "metricas_v2": {"aceptacion": 0.7}},
        "c": {"exito_final": 0.8, "metricas_v2": {"aceptacion": 0.9}},
    }
    resultado = oe3.escalar_v2("CODE", ["a", "b", "c"], lambda m: filas[m], _regla())
    assert resultado == {**resultado, "elegido": "b", "conforme": False}


def test_el_orden_usa_el_costo_medido_antes_que_el_precio_de_lista() -> None:
    class Precio:
        def __init__(self, entrada: float, salida: float) -> None:
            self.entrada, self.salida = entrada, salida

    lista = {"razona": Precio(0.1, 0.5), "directo": Precio(0.3, 1.0), "sin_precio": None}

    def precio_de(nombre: str) -> Precio:
        if lista[nombre] is None:
            raise LookupError(nombre)
        return lista[nombre]

    # Por lista, el que razona parece mas barato; medido, gasta mas por ensayo.
    assert oe3.orden_de_la_escalera("PIM", ["razona", "directo", "sin_precio"], None, precio_de, 0.8) == [
        "razona", "directo", "sin_precio"]
    medido = {"PIM": {"razona": 0.09, "directo": 0.02}}
    assert oe3.orden_de_la_escalera("PIM", ["razona", "directo", "sin_precio"], medido, precio_de, 0.8) == [
        "directo", "razona", "sin_precio"]


# --------------------------------------------------------------------------
# Umbrales y entradas v3
# --------------------------------------------------------------------------


def test_los_umbrales_v2_traen_la_escalera_y_no_corren_sin_registrar() -> None:
    regla, documento = oe3.cargar_regla_v2(exigir_registrados=False)
    assert len(documento["modelos"]) == 6
    assert regla.metricas["CODE"] == {"aceptacion": 0.8, "tasa_semantica_llm": 0.9}
    assert regla.principal["CODE"] == "aceptacion"
    if documento["estado"] != "registrado":
        with pytest.raises(oe3.UmbralesNoRegistrados):
            oe3.cargar_regla_v2()


def test_las_entradas_v3_se_cargan_con_la_lista_aprobada_de_la_corrida() -> None:
    from benchmarks.arnes import cargar_referencias

    entradas = cargar_referencias("simple_tienda_barrio", "v3")
    assert entradas.aprobados is not None
    assert entradas.requisitos_aprobados is entradas.aprobados
    assert entradas.psm.get("modelo_logico"), "el PSM v3 se deriva con la transformacion vigente"


def test_una_entrada_v3_alterada_no_se_usa(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import benchmarks.congelar_entradas as congelar
    from benchmarks.arnes import cargar_referencias

    shutil.copytree(congelar.REFERENCIAS / "simple_tienda_barrio" / "v3", tmp_path / "simple_tienda_barrio" / "v3")
    monkeypatch.setattr(congelar, "REFERENCIAS", tmp_path)
    cim = tmp_path / "simple_tienda_barrio" / "v3" / "cim.json"
    datos = json.loads(cim.read_text(encoding="utf-8"))
    datos["dominio"] = "otro"
    cim.write_text(json.dumps(datos), encoding="utf-8")
    with pytest.raises(ValueError, match="cambio despues de congelarse"):
        cargar_referencias("simple_tienda_barrio", "v3", raiz=tmp_path)


def test_el_ensayo_de_code_mide_los_criterios_congelados_con_el_instrumento_fijo(monkeypatch: pytest.MonkeyPatch) -> None:
    import agents.qa_agent as qa
    from benchmarks.arnes import _macro_qa, cargar_referencias

    capturado: dict = {}

    def falso(estado: dict, directorio_base=None, **extra) -> dict:
        capturado.update(estado=estado, extra=extra)
        return {"veredicto": "evaluado"}

    monkeypatch.setattr(qa, "ejecutar_macro_qa", falso)
    entradas = cargar_referencias("simple_tienda_barrio", "v3")
    instrumento = {"paquete": "paquete-de-aceptacion", "llm": "deepseek-flash"}
    _macro_qa(entradas, {"archivos": {}}, "ens-1", instrumento)
    assert capturado["estado"]["criterios_aceptacion"]["caso"] == "simple_tienda_barrio"
    assert capturado["estado"]["cim"] == entradas.cim
    assert capturado["extra"]["paquete_aceptacion"] == "paquete-de-aceptacion"
    assert capturado["extra"]["llm"] == "deepseek-flash"
    # El plan tambien es instrumento fijo: el de la ejecucion aprobada, igual en todos los ensayos.
    from benchmarks.arnes import plan_congelado

    assert capturado["extra"]["plan_previo"] == plan_congelado("simple_tienda_barrio")


def test_los_planes_congelados_son_los_de_las_ejecuciones_ancla() -> None:
    from benchmarks.arnes import plan_congelado
    from schemas.layers.aceptacion import PlanAceptacion

    documento = json.loads(oe3.UMBRALES_V3.read_text(encoding="utf-8"))
    raiz = oe3.UMBRALES_V3.resolve().parents[2]
    for caso, ancla in documento["agentes"]["CODE"]["anclas_aceptacion"].items():
        if caso.startswith("_"):
            continue
        plan = plan_congelado(caso)
        assert plan is not None, caso
        PlanAceptacion.model_validate(plan)
        # El plan con que se midieron la ancla y los ensayos es el registrado, byte a byte.
        import hashlib

        texto = (Path(__file__).resolve().parents[1] / "benchmarks" / "planes_aceptacion" / f"{caso}.json").read_text(encoding="utf-8")
        assert hashlib.sha256(texto.encode("utf-8")).hexdigest() == ancla["plan_sha256"], caso
        assert (raiz / ancla["informe"].replace("diagnostico/", "evaluacion/", 1)).parent.joinpath("code.json").is_file() or not (raiz / ancla["informe"].replace("diagnostico/", "evaluacion/", 1)).parent.is_dir()


def test_la_aceptacion_atribuible_solo_cuenta_los_criterios_que_pasan_por_el_llm() -> None:
    code = {"cuerpos": [{"operacion": "OP-01", "nombre": "a", "origen": "ocl"},
                        {"operacion": "OP-02", "nombre": "b", "origen": "llm"}]}
    informe = {"sondas": [], "metricas": {}, "aceptacion": {"criterios": [
        {"estado": "cumple", "pasos": [{"operacion": "OP-01", "correcto": True}]},
        {"estado": "no_cumple", "pasos": [{"operacion": "OP-01", "correcto": False}]},
        {"estado": "cumple", "pasos": [{"operacion": "OP-01", "correcto": True}, {"operacion": "OP-02", "correcto": True}]},
    ]}}
    datos = oe3.metricas_code(code, informe)
    assert datos["aceptacion"] == pytest.approx(0.6667, abs=1e-4)
    # El criterio que falla no pasa por el codigo del modelo: no se le imputa.
    assert datos["aceptacion_llm"] == 1.0 and datos["criterios_llm"] == 1


def test_una_aceptacion_sin_medir_no_cumple() -> None:
    cumple, motivo, _ = _regla().cumple("CODE", {"exito_final": 1.0, "metricas_v2": {"tasa_semantica_llm": 1.0}})
    assert not cumple and motivo == "aceptacion sin medicion"


# --------------------------------------------------------------------------
# Dispersion entre casos (R3-F3): solo se informa, la regla sigue con medias
# --------------------------------------------------------------------------


def test_la_dispersion_muestra_el_caso_que_la_media_esconde() -> None:
    """1/20 en un caso y 20/20 en otro: media 0,525, pero un caso casi no funciona."""
    d = oe3.dispersion({"a": [1 / 20], "b": [20 / 20]}, umbral=0.8)

    assert d["minimo"] == 0.05 and d["maximo"] == 1.0 and d["peor_caso"] == "a"
    assert d["mediana"] == 0.525
    assert d["ensayos_que_cumplen"] == [1, 2]
    assert d["ic95_casos"][0] <= 0.05 and d["ic95_casos"][1] >= 1.0


def test_el_intervalo_se_remuestrea_por_caso_y_no_por_ensayo() -> None:
    """Tres ensayos iguales de un caso no estrechan el intervalo: cuentan como un caso."""
    d = oe3.dispersion({"a": [0.2, 0.2, 0.2], "b": [0.9]})

    assert d["por_caso"] == {"a": 0.2, "b": 0.9}
    assert d["ic95_casos"] == [0.2, 0.9]


def test_la_celda_y_el_juez_informan_la_dispersion_por_caso() -> None:
    ensayos = [
        {"caso": c, "estado": "valido", "intentos": 1, "tokens": {"total": 1}, "segundos": 1.0,
         "costo_usd": 0.01, "detalle_intentos": [], "metricas_v2": {"aceptacion": a}}
        for c, a in (("a", 0.3), ("a", 0.4), ("b", 1.0))
    ]
    fila = oe3.resumir_celda_v2(ensayos, {"aceptacion": 0.8})
    juicios = [{"caso": "a", "puntaje": {"f1": 0.5}}, {"caso": "b", "puntaje": {"f1": 0.9}}]
    oe3.agregar_juez(fila, juicios, {}, {"f1_juez": 0.8})

    assert fila["dispersion"]["aceptacion"]["peor_caso"] == "a"
    assert fila["dispersion"]["aceptacion"]["ensayos_que_cumplen"] == [1, 3]
    assert fila["dispersion"]["f1_juez"]["minimo"] == 0.5
    assert fila["dispersion"]["validez"]["minimo"] == 1.0
    # La regla no cambia: sigue leyendo la media.
    assert fila["metricas_v2"]["aceptacion"] == 0.5667


# --------------------------------------------------------------------------
# Contingencia del acuerdo autor-juez (umbrales_v3, enmienda del 3-nov-2026)
# --------------------------------------------------------------------------

_CONTINGENCIA = {"kappa_minima": 0.6, "minimo_elementos": 150}


def _regla_v3() -> oe3.ReglaV2:
    regla, _ = oe3.cargar_regla_v2(oe3.UMBRALES_V3)
    return regla


def _acuerdo(kappa: float | None, n: int) -> dict:
    return {"autor_vs_principal": {"kappa_ponderada": kappa, "n": n}}


def test_con_acuerdo_suficiente_el_juez_queda_en_la_regla() -> None:
    regla = _regla_v3()
    nueva, estado = oe3.regla_segun_acuerdo(regla, _acuerdo(0.72, 180), _CONTINGENCIA)
    assert nueva is regla
    assert estado["juez_en_la_regla"] is True
    assert "f1_juez" in nueva.metricas["CIM"]


@pytest.mark.parametrize("acuerdo", [None, _acuerdo(0.55, 200), _acuerdo(0.8, 120), _acuerdo(None, 200)])
def test_sin_acuerdo_suficiente_el_juez_sale_de_la_regla(acuerdo) -> None:
    nueva, estado = oe3.regla_segun_acuerdo(_regla_v3(), acuerdo, _CONTINGENCIA)
    assert estado["juez_en_la_regla"] is False
    for agente in ("CIM", "PIM"):
        assert not set(oe3.METRICAS_DEL_JUEZ) & set(nueva.metricas[agente])
    assert nueva.principal["CIM"] == "consistencia_glosario"
    assert nueva.principal["PIM"] == "transformable_a_psm"
    assert nueva.metricas["CODE"] == _regla_v3().metricas["CODE"]


def test_sin_el_juez_decide_lo_determinista() -> None:
    fila = {"exito_final": 1.0, "metricas_v2": {
        "f1_juez": 0.5, "f1_juez_relativa": 0.5, "consistencia_glosario": 0.9}}
    regla = _regla_v3()
    assert regla.cumple("CIM", fila)[0] is False
    sin_juez, _ = oe3.regla_segun_acuerdo(regla, _acuerdo(0.4, 200), _CONTINGENCIA)
    assert sin_juez.cumple("CIM", fila)[0] is True


def test_la_contingencia_registrada_es_la_que_usa_el_codigo() -> None:
    documento = json.loads(oe3.UMBRALES_V3.read_text(encoding="utf-8"))
    assert documento["estado"] == "registrado"
    assert documento["diseno"]["calibracion"]["contingencia_acuerdo"]["kappa_minima"] == 0.6
    assert documento["diseno"]["calibracion"]["contingencia_acuerdo"]["minimo_elementos"] == 150


# --------------------------------------------------------------------------
# Aceptacion relativa en CODE (umbrales_v3, enmienda 2 del 3-nov-2026)
# --------------------------------------------------------------------------

_ANCLAS = {"simple_tienda_barrio": 1.0, "tienda_mascotas": 1.0, "kardex_llantas": 1.0,
           "facturacion_tienda": 0.3529, "inventario_proveedores": 0.6875, "farmacia": 0.9286}


def _ensayo_code(caso: str, aceptacion: float) -> dict:
    return {**_ensayo(caso, aceptacion=aceptacion), "agente": "CODE"}


def test_la_relativa_tiene_tope_uno_y_no_aplica_sin_ancla() -> None:
    assert oe3.aceptacion_relativa(0.5625, 0.625) == 0.9
    assert oe3.aceptacion_relativa(0.9, 0.625) == 1.0
    assert oe3.aceptacion_relativa(0.5, None) is None
    assert oe3.aceptacion_relativa(None, 1.0) is None


def test_los_fallos_de_la_entrada_no_cuentan_contra_el_modelo() -> None:
    """El ejemplo de la enmienda: dos fallos propios sobre el techo de la entrada."""
    acept = {"simple_tienda_barrio": 1.0, "tienda_mascotas": 1.0, "kardex_llantas": 1.0,
             "facturacion_tienda": 0.3529, "inventario_proveedores": 0.5625, "farmacia": 12 / 14}
    fila = oe3.resumir_celda_v2([_ensayo_code(c, a) for c, a in acept.items()], anclas_aceptacion=_ANCLAS)
    regla, _ = oe3.cargar_regla_v2(oe3.UMBRALES_V3)
    assert fila["metricas_v2"]["aceptacion"] < 0.8
    assert fila["metricas_v2"]["aceptacion_relativa"] >= 0.9
    assert regla.cumple("CODE", fila)[0] is True
    assert fila["dispersion"]["aceptacion_relativa"]["peor_caso"] == "inventario_proveedores"


def test_un_modelo_que_escribe_mal_el_codigo_no_cumple() -> None:
    # Pierde entre un 23 y un 31 % de lo posible en tres casos: media relativa 0,865.
    acept = dict(_ANCLAS, kardex_llantas=9 / 13, simple_tienda_barrio=8 / 11, tienda_mascotas=20 / 26)
    fila = oe3.resumir_celda_v2([_ensayo_code(c, a) for c, a in acept.items()], anclas_aceptacion=_ANCLAS)
    regla, _ = oe3.cargar_regla_v2(oe3.UMBRALES_V3)
    assert fila["metricas_v2"]["aceptacion_relativa"] < 0.9
    assert regla.cumple("CODE", fila)[0] is False


def test_las_anclas_registradas_son_las_medidas_con_el_plan_del_caso() -> None:
    documento = json.loads(oe3.UMBRALES_V3.read_text(encoding="utf-8"))
    registro = json.loads((Path(__file__).resolve().parents[1] / "benchmarks" / "planes_aceptacion"
                           / "_registro.json").read_text(encoding="utf-8"))
    huellas = documento["huellas_entradas_v5"]
    assert oe3.anclas_de_aceptacion(documento) == _ANCLAS
    for caso, ancla in documento["agentes"]["CODE"]["anclas_aceptacion"].items():
        if caso.startswith("_"):
            continue
        assert ancla["run_id"] == huellas[caso]["run_id"]
        assert ancla["valor"] == registro[caso]["aceptacion_ancla"]
        assert ancla["plan_sha256"] == registro[caso]["sha256"]