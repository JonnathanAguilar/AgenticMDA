"""Juez LLM del OE3 (ADR-056): tareas, puntuacion, mutaciones, acuerdo y regla v3."""

from __future__ import annotations

import json

import pytest

from benchmarks import juez, oe3
from benchmarks.arnes import cargar_referencias

CASO = "facturacion_tienda"


@pytest.fixture(scope="module")
def entradas():
    return cargar_referencias(CASO, "v4")


# --------------------------------------------------------------------------
# Tareas
# --------------------------------------------------------------------------


def test_la_tarea_del_cim_pide_cubrir_rf_y_rnf_y_trazar_historias_y_reglas(entradas) -> None:
    tarea = juez.tarea_de_la_ancla("CIM", entradas)
    aprobados = entradas.requisitos_aprobados
    assert tarea.aprobados == [r["identificador"] for r in aprobados["requisitos_funcionales"]] + [
        r["identificador"] for r in aprobados["requisitos_no_funcionales"]]
    assert set(tarea.candidatos) == {h["identificador"] for h in entradas.cim["historias_usuario"]} | {
        r["identificador"] for r in entradas.cim["reglas_negocio"]}
    assert "texto_del_negocio" in tarea.entrada


def test_la_tarea_del_pim_identifica_las_invariantes(entradas) -> None:
    tarea = juez.tarea_de_la_ancla("PIM", entradas)
    invariantes = sum(len(e.get("invariantes") or []) for e in entradas.pim["entidades"])
    assert sum(1 for c in tarea.candidatos if c.startswith("INV-")) == invariantes
    assert all("invariantes" not in e for e in tarea.candidato["entidades"])


def test_el_juez_no_recibe_el_modelo_generador(entradas) -> None:
    texto = json.dumps(juez.mensajes(juez.tarea_de_la_ancla("PIM", entradas)), ensure_ascii=False)
    for modelo in ("deepseek", "gpt-6", "claude", "luna"):
        assert modelo not in texto


def test_code_sin_cuerpos_del_llm_no_se_juzga(entradas) -> None:
    code = {"cuerpos": [{"operacion": "OP-01", "nombre": "register_sale", "origen": "ocl"}], "archivos": []}
    assert juez.tarea_code(code, entradas.pim) is None


def test_code_extrae_el_cuerpo_del_llm_con_su_contrato(entradas) -> None:
    code = {
        "cuerpos": [{"operacion": "OP-01", "nombre": "register_sale", "origen": "llm"}],
        "archivos": [{"ruta": "app/services/sale.py",
                      "contenido": "import x\n\ndef register_sale(db, lines):\n    return {}\n\ndef otra():\n    pass\n"}],
    }
    tarea = juez.tarea_code(code, entradas.pim)
    assert tarea.aprobados == ["OP-01"]
    cuerpo = tarea.candidato["cuerpos"][0]
    assert cuerpo["codigo"].startswith("def register_sale") and "otra" not in cuerpo["codigo"]
    assert cuerpo["contrato"]["precondiciones"]


# --------------------------------------------------------------------------
# Puntuacion
# --------------------------------------------------------------------------


def _tarea(aprobados, candidatos) -> juez.Tarea:
    return juez.Tarea(agente="CIM", aprobados=aprobados, candidatos=candidatos, entrada={}, candidato={})


def test_cobertura_fidelidad_y_f1() -> None:
    tarea = _tarea(["RF-01", "RF-02", "RF-03", "RF-04"], ["HU-01", "HU-02"])
    juicio = {
        "cobertura": [
            {"identificador": "RF-01", "estado": "cubierto"},
            {"identificador": "RF-02", "estado": "parcial"},
            {"identificador": "RF-03", "estado": "ausente"},
            {"identificador": "RF-04", "estado": "abstencion"},
        ],
        "fidelidad": [
            {"identificador": "HU-01", "estado": "trazado"},
            {"identificador": "HU-02", "estado": "inventado"},
        ],
    }
    p = juez.puntuar(tarea, juicio)
    assert p["cobertura"] == pytest.approx(0.5)  # (1 + 0,5 + 0) / 3; la abstencion no cuenta
    assert p["fidelidad"] == pytest.approx(0.5)
    assert p["f1"] == pytest.approx(0.5)
    assert p["ausentes"] == ["RF-03"] and p["inventados"] == ["HU-02"]
    assert p["abstenciones"] == 1


def test_lo_que_el_juez_no_devuelve_queda_sin_veredicto() -> None:
    tarea = _tarea(["RF-01", "RF-02"], ["HU-01"])
    p = juez.puntuar(tarea, {"cobertura": [{"identificador": "RF-01", "estado": "cubierto"},
                                           {"identificador": "RF-99", "estado": "ausente"}], "fidelidad": []})
    assert p["sin_veredicto"] == ["RF-02", "HU-01"]
    assert p["cobertura"] == 1.0 and p["fidelidad"] is None and p["f1"] is None


def test_el_juez_repregunta_una_vez_por_lo_que_falta(monkeypatch) -> None:
    import agents.base as base

    respuestas = [
        {"parsed": juez.JuicioModelo(cobertura=[], fidelidad=[]), "raw": None},
        {"parsed": juez.JuicioModelo(
            cobertura=[juez.VeredictoCobertura(identificador="RF-01", estado="cubierto", justificacion="ok")],
            fidelidad=[juez.VeredictoTraza(identificador="HU-01", estado="trazado", justificacion="ok")]), "raw": None},
    ]
    llamadas = []

    def falso(llm, esquema, mensajes):
        llamadas.append(mensajes)
        return respuestas[len(llamadas) - 1], "json_schema"

    monkeypatch.setattr(base, "invocar_estructurado", falso)
    monkeypatch.setattr(juez, "prompt_del_juez", lambda agente: "rubrica")
    juicio, _ = juez.juzgar(_tarea(["RF-01"], ["HU-01"]), llm=None)
    assert len(llamadas) == 2 and "RF-01" in llamadas[1][-1][1]
    assert juez.puntuar(_tarea(["RF-01"], ["HU-01"]), juicio)["f1"] == 1.0


# --------------------------------------------------------------------------
# Mutaciones
# --------------------------------------------------------------------------


@pytest.mark.parametrize("mutacion", juez.MUTACIONES, ids=lambda m: m.identificador)
def test_cada_mutacion_cambia_el_artefacto_sin_tocar_el_original(entradas, mutacion) -> None:
    original = entradas.cim if mutacion.agente == "CIM" else entradas.pim
    copia = json.dumps(original, sort_keys=True)
    mutado = mutacion.aplicar(original)
    assert json.dumps(original, sort_keys=True) == copia
    assert json.dumps(mutado, sort_keys=True) != copia


def test_las_mutaciones_de_invencion_agregan_un_elemento_a_trazar(entradas) -> None:
    regla = next(m for m in juez.MUTACIONES if m.identificador == "cim-inventar-regla")
    tarea = juez.tarea_cim(regla.aplicar(entradas.cim), entradas.requisitos_aprobados, entradas.requisitos)
    assert "RN-90" in tarea.candidatos


# --------------------------------------------------------------------------
# Acuerdo
# --------------------------------------------------------------------------


def test_kappa_perfecta_y_desacuerdo_total() -> None:
    assert juez.kappa_ponderada([("cubierto", "cubierto"), ("ausente", "ausente"), ("parcial", "parcial")]) == 1.0
    assert juez.kappa_ponderada([("cubierto", "ausente"), ("ausente", "cubierto")]) < 0


def test_la_kappa_ignora_las_abstenciones() -> None:
    assert juez.kappa_ponderada([("abstencion", "cubierto")]) is None


def test_spearman() -> None:
    assert juez.spearman([0.1, 0.5, 0.9], [0.2, 0.6, 0.99]) == 1.0
    assert juez.spearman([0.1, 0.5], [0.2, 0.6]) is None


# --------------------------------------------------------------------------
# Celda y regla v3
# --------------------------------------------------------------------------


def test_la_celda_suma_la_f1_del_juez_y_la_relativa_a_la_ancla() -> None:
    fila = {"metricas_v2": {}}
    juicios = [{"caso": "a", "puntaje": {"f1": 0.8, "cobertura": 0.9, "fidelidad": 0.7}},
               {"caso": "b", "puntaje": {"f1": 0.6, "cobertura": 0.6, "fidelidad": 0.6}}]
    oe3.agregar_juez(fila, juicios, {"a": 0.9, "b": 0.5})
    assert fila["metricas_v2"]["f1_juez"] == pytest.approx(0.7)
    assert fila["metricas_v2"]["f1_juez_relativa"] == pytest.approx(1.0)


def test_umbrales_v3_tienen_cuatro_candidatos_sin_anthropic_y_jueces_de_anthropic() -> None:
    regla, documento = oe3.cargar_regla_v2(oe3.UMBRALES_V3, exigir_registrados=False)
    assert len(documento["modelos"]) == 4
    assert not any(m.startswith("claude") for m in documento["modelos"])
    assert {d["proveedor"] for k, d in documento["jueces"].items() if k != "nota"} == {"anthropic"}
    assert regla.principal["CIM"] == "f1_juez" and regla.metricas["PIM"]["f1_juez_relativa"] == 0.9


def test_la_regla_v3_rechaza_un_pim_por_debajo_de_la_ancla() -> None:
    regla, _ = oe3.cargar_regla_v2(oe3.UMBRALES_V3, exigir_registrados=False)
    fila = {"exito_final": 1.0, "metricas_v2": {"f1_juez": 0.82, "f1_juez_relativa": 0.85,
                                                  "transformable_a_psm": 1.0, "consistencia_entidades": 0.9}}
    cumple, motivo, _ = regla.cumple("PIM", fila)
    assert not cumple and "f1_juez_relativa" in motivo


def test_las_huellas_de_los_prompts_cubren_los_agentes_juzgados() -> None:
    huellas = juez.huellas_de_los_prompts()
    assert set(huellas) == {"REQUISITOS", "CIM", "PIM", "CODE"} and all(len(h) == 64 for h in huellas.values())


def test_el_texto_del_dueno_se_segmenta_en_oraciones_numeradas() -> None:
    texto = ("# Mi negocio\nTengo una tienda. Vendo arroz: por libra y por kilo.\n"
             "- El IVA es el 15%. 001-001-000000123 es un ejemplo.")
    oraciones = juez.segmentar_texto(texto)
    assert [o["identificador"] for o in oraciones] == ["T-01", "T-02", "T-03", "T-04"]
    assert oraciones[1]["texto"] == "Vendo arroz: por libra y por kilo."
    assert oraciones[2]["texto"] == "El IVA es el 15%."


def test_en_requisitos_las_oraciones_de_contexto_no_cuentan_en_la_cobertura() -> None:
    requisitos = {"requisitos_funcionales": [{"identificador": "RF-01", "enunciado": "Registrar ventas."}],
                  "requisitos_no_funcionales": [], "preguntas": [], "fuera_de_alcance": []}
    tarea = juez.tarea_requisitos(requisitos, "Tengo una tienda. Quiero registrar ventas. Quiero ver informes.")
    juicio = {
        "cobertura": [
            {"identificador": "T-01", "estado": "contexto", "evidencia": [], "justificacion": "."},
            {"identificador": "T-02", "estado": "cubierto", "evidencia": ["RF-01"], "justificacion": "."},
            {"identificador": "T-03", "estado": "ausente", "evidencia": [], "justificacion": "."},
        ],
        "fidelidad": [{"identificador": "RF-01", "estado": "trazado", "origen": ["T-02"], "justificacion": "."}],
    }
    puntaje = juez.puntuar(tarea, juicio)
    assert tarea.candidatos == ["RF-01"] and puntaje["cobertura"] == 0.5 and puntaje["fidelidad"] == 1.0
    assert puntaje["contexto"] == 1 and puntaje["abstenciones"] == 0 and puntaje["sin_veredicto"] == []
    assert juez.JuicioRequisitos.model_validate(juicio)


def test_la_pagina_de_la_muestra_no_revela_el_modelo(entradas) -> None:
    from benchmarks.juez_muestra import pagina

    tarea = juez.tarea_de_la_ancla("CIM", entradas)
    html = pagina("prueba", [{"id": "A01", "agente": "CIM", "aprobados": tarea.aprobados,
                              "candidatos": tarea.candidatos, "entrada": tarea.entrada, "candidato": tarea.candidato}])
    assert html.count("<select") == len(tarea.aprobados) + len(tarea.candidatos)
    assert "deepseek" not in html and "ancla" not in html


def test_la_muestra_cubre_cada_agente_y_modelo_y_code_va_aparte(monkeypatch, tmp_path) -> None:
    """Un artefacto por (agente, modelo) con submuestra de elementos; antes la cuota se llenaba con CIM."""
    import argparse

    from benchmarks import juez, run_oe3

    modelos = ["ancla", "gpt-6-luna", "deepseek-flash", "deepseek-v4-pro", "gpt-6.1-sol"]
    registros = [
        {"agente": a, "modelo": m, "caso": "simple_tienda_barrio", "repeticion": r, "pasada": 1,
         "puntaje": {"aprobados": 30, "candidatos": 30}}
        for a in ("CIM", "PIM", "CODE") for m in modelos for r in (1, 2, 3)
    ]
    monkeypatch.setattr(run_oe3, "_leer_juicios", lambda experimento, rol: registros)
    monkeypatch.setattr(run_oe3, "JUICIOS", tmp_path)
    monkeypatch.setattr(run_oe3, "_tarea_de_registro", lambda experimento, r: juez.Tarea(
        agente=r["agente"], aprobados=[f"A{i}" for i in range(30)], candidatos=[f"C{i}" for i in range(30)],
        entrada={}, candidato={}))
    monkeypatch.setattr("benchmarks.juez_muestra.pagina", lambda nombre, artefactos: "")

    base = {"experimentos": ["oe3-v3"], "elementos": 170, "semilla": 56}
    run_oe3.muestra(argparse.Namespace(agentes=["CIM", "PIM"], **base))
    documento = json.loads((tmp_path / "muestra-oe3-v3.json").read_text(encoding="utf-8"))
    estratos = {tuple(a["clave"][:2]) for a in documento["artefactos"]}
    assert estratos == {(a, m) for a in ("CIM", "PIM") for m in modelos}
    assert documento["elementos"] >= 150
    assert all(a["candidatos"] for a in documento["artefactos"])  # cobertura y fidelidad

    run_oe3.muestra(argparse.Namespace(agentes=["CODE"], **base))
    code = json.loads((tmp_path / "muestra-oe3-v3-CODE.json").read_text(encoding="utf-8"))
    assert {a["clave"][0] for a in code["artefactos"]} == {"CODE"}
    assert (tmp_path / "muestra-oe3-v3.json").is_file()  # la de CIM/PIM no se pisa


def test_una_muestra_posterior_no_repite_artefactos_ni_sobrescribe(monkeypatch, tmp_path) -> None:
    import argparse

    import pytest

    from benchmarks import juez, run_oe3

    registros = [
        {"agente": "CIM", "modelo": "gpt-6-luna", "caso": "simple_tienda_barrio", "repeticion": r, "pasada": 1,
         "puntaje": {"aprobados": 30, "candidatos": 30}}
        for r in (1, 2, 3)
    ]
    monkeypatch.setattr(run_oe3, "_leer_juicios", lambda experimento, rol: registros)
    monkeypatch.setattr(run_oe3, "JUICIOS", tmp_path)
    monkeypatch.setattr(run_oe3, "_tarea_de_registro", lambda experimento, r: juez.Tarea(
        agente="CIM", aprobados=["A1", "A2"], candidatos=["C1", "C2"], entrada={}, candidato={}))
    base = {"experimentos": ["oe3-v3"], "agentes": ["CIM"], "elementos": 4, "semilla": 56}

    run_oe3.muestra(argparse.Namespace(nombre="primera", **base))
    primera = json.loads((tmp_path / "muestra-primera.json").read_text(encoding="utf-8"))["artefactos"][0]["clave"]
    run_oe3.muestra(argparse.Namespace(nombre="segunda", excluir=["primera"], con_rubrica=True, **base))
    segunda = json.loads((tmp_path / "muestra-segunda.json").read_text(encoding="utf-8"))["artefactos"][0]["clave"]
    assert primera != segunda

    with pytest.raises(SystemExit):
        run_oe3.muestra(argparse.Namespace(nombre="primera", **base))


def test_la_rubrica_visible_es_la_del_juez_y_no_revela_el_modelo(entradas) -> None:
    from benchmarks.juez_muestra import pagina

    tarea = juez.tarea_de_la_ancla("PIM", entradas)
    html = pagina("prueba", [{"id": "A01", "agente": "PIM", "aprobados": tarea.aprobados,
                              "candidatos": tarea.candidatos, "entrada": tarea.entrada, "candidato": tarea.candidato}],
                  con_rubrica=True)
    assert "Las entidades técnicas necesarias" in html
    assert "deepseek" not in html
