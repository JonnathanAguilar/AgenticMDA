"""Pruebas de los prompts versionados (ADR-018)."""

from __future__ import annotations

import json

import pytest
from jinja2.exceptions import SecurityError
from pymongo.errors import ServerSelectionTimeoutError

from agents.prompts import (
    AGENTES,
    PIEZAS,
    Paquete,
    PromptInvalido,
    calcular_hash,
    piezas_genericas,
    paquete_generico,
    renderizar,
    validar_piezas,
)
from schemas.state import LayerName
from services import prompts_repository as repo
from tests.dobles import LLMPorCapa, LLMSimulado
from tests.fixtures.artefactos import requisitos_validos
from tests.test_cim_schema import cim_valido

# --------------------------------------------------------------------------
# Contrato de variables
# --------------------------------------------------------------------------


@pytest.mark.parametrize("agente", AGENTES)
def test_las_piezas_genericas_cumplen_el_contrato(agente: LayerName) -> None:
    piezas = piezas_genericas(agente)
    assert set(piezas) == set(PIEZAS)
    assert validar_piezas(agente, piezas) == piezas


def test_la_peticion_incluye_la_entrada_de_la_capa() -> None:
    from agents.cim_agent import build_user_prompt as cim_user
    from agents.pim_agent import build_user_prompt as pim_user
    from agents.pim_agent import proyectar_cim

    lista = requisitos_validos()
    peticion = cim_user("  vendo zapatos  ", lista, paquete_generico(LayerName.CIM))
    assert "vendo zapatos" in peticion and "RF-01" in peticion
    cim = cim_valido()
    peticion = pim_user(cim, paquete_generico(LayerName.PIM))
    # El PIM recibe el CIM proyectado: sin los requisitos no funcionales (fase C).
    assert json.dumps(proyectar_cim(cim), indent=2, ensure_ascii=False) in peticion


def test_la_reparacion_envuelve_la_peticion_con_el_rechazo() -> None:
    piezas = {
        **piezas_genericas(LayerName.ARQ),
        "reparacion": "{{ peticion }}\n\n{{ retroalimentacion }}\n(intento {{ intento }})",
    }
    texto = Paquete(LayerName.ARQ, piezas).reparacion("PETICION", "- Campo 'x': falta", 3)
    assert texto.startswith("PETICION")
    assert "- Campo 'x': falta" in texto
    assert "intento 3" in texto


def _con(agente: LayerName, **cambios: str) -> dict[str, str]:
    return {**piezas_genericas(agente), **cambios}


def test_falta_una_variable_obligatoria() -> None:
    with pytest.raises(PromptInvalido) as exc:
        validar_piezas(LayerName.PIM, _con(LayerName.PIM, user="Transforma el CIM."))
    assert "cim" in exc.value.errores["user"]


def test_una_variable_desconocida_es_una_errata() -> None:
    with pytest.raises(PromptInvalido) as exc:
        validar_piezas(LayerName.PIM, _con(LayerName.PIM, user="{{ cim }} y {{ cm }}"))
    assert "cm" in exc.value.errores["user"]


def test_el_rol_no_admite_variables() -> None:
    with pytest.raises(PromptInvalido) as exc:
        validar_piezas(LayerName.CIM, _con(LayerName.CIM, system="Eres {{ rol }}."))
    assert "rol" in exc.value.errores["system"]


def test_sintaxis_invalida_y_pieza_vacia_se_reportan_por_pieza() -> None:
    with pytest.raises(PromptInvalido) as exc:
        validar_piezas(
            LayerName.CIM, _con(LayerName.CIM, user="{{ requisitos ", reparacion="   ")
        )
    assert set(exc.value.errores) == {"user", "reparacion"}
    assert "sintaxis" in exc.value.errores["user"]


def test_una_pieza_desconocida_se_rechaza() -> None:
    with pytest.raises(PromptInvalido):
        validar_piezas(LayerName.CIM, _con(LayerName.CIM, extra="texto"))


def test_la_plantilla_no_alcanza_atributos_internos() -> None:
    """Se editan desde la interfaz y se ejecutan en el servidor: sandbox."""
    with pytest.raises(SecurityError):
        renderizar("{{ ''.__class__.__mro__[1].__subclasses__() }}")


def test_el_hash_ignora_saltos_de_linea_de_windows() -> None:
    piezas = piezas_genericas(LayerName.CIM)
    windows = {k: v.replace("\n", "\r\n") + "\r\n" for k, v in piezas.items()}
    assert calcular_hash(windows) == calcular_hash(piezas)
    assert calcular_hash({**piezas, "system": "otro"}) != calcular_hash(piezas)


def test_solo_lo_no_publicado_registra_una_copia_de_las_piezas() -> None:
    piezas = piezas_genericas(LayerName.CIM)
    publicada = Paquete(LayerName.CIM, piezas, version=2, estado="publicada").referencia()
    borrador = Paquete(LayerName.CIM, piezas, version=3, estado="borrador").referencia()
    assert "piezas" not in publicada
    assert publicada["hash"] == calcular_hash(piezas)
    assert borrador["piezas"] == piezas


# --------------------------------------------------------------------------
# Repositorio: siembra y ciclo borrador -> publicada
# --------------------------------------------------------------------------


def test_la_siembra_deja_la_v1_publicada_y_activa(prompts_sembrados) -> None:
    for fila in repo.listar():
        assert fila["version_activa"] == 1
        assert fila["borrador"] is None
        detalle = repo.obtener(fila["agente"])
        assert detalle["estado"] == "publicada" and detalle["activa"]
        assert detalle["piezas"] == piezas_genericas(LayerName(fila["agente"]))


def test_la_siembra_es_idempotente(prompts_sembrados) -> None:
    repo.crear_borrador("CIM")
    assert repo.sembrar({LayerName.CIM: piezas_genericas(LayerName.CIM)}, nota="otra") == []
    assert len(prompts_sembrados["versiones"].documentos) == len(AGENTES) + 1


def _editar(agente: str, **cambios: str) -> dict:
    borrador = repo.crear_borrador(agente)
    return repo.guardar_borrador(
        agente, {**borrador["piezas"], **cambios}, borrador["hash"], nota="prueba"
    )


def test_el_borrador_toma_el_numero_siguiente_y_no_cambia_la_activa() -> None:
    borrador = _editar("CIM", system="Eres un analista.")
    assert borrador["version"] == 2 and borrador["estado"] == "borrador"
    assert borrador["base"] == 1
    assert repo.obtener("CIM")["version"] == 1
    assert repo.listar()[1]["borrador"] == 2


def test_solo_un_borrador_por_agente() -> None:
    repo.crear_borrador("PIM")
    with pytest.raises(repo.BorradorExistente):
        repo.crear_borrador("PIM")


def test_guardar_sobre_un_borrador_que_cambio_es_un_conflicto() -> None:
    borrador = repo.crear_borrador("CIM")
    piezas = {**borrador["piezas"], "system": "A"}
    repo.guardar_borrador("CIM", piezas, borrador["hash"])
    with pytest.raises(repo.ConflictoDeEdicion):
        repo.guardar_borrador("CIM", {**piezas, "system": "B"}, borrador["hash"])


def test_guardar_un_borrador_invalido_no_lo_modifica() -> None:
    borrador = repo.crear_borrador("PIM")
    with pytest.raises(PromptInvalido):
        repo.guardar_borrador("PIM", {**borrador["piezas"], "user": "sin cim"}, borrador["hash"])
    assert repo.obtener("PIM", "borrador")["hash"] == borrador["hash"]


def test_publicar_exige_nota_y_deja_activa_la_version() -> None:
    borrador = repo.crear_borrador("CIM")
    repo.guardar_borrador("CIM", {**borrador["piezas"], "system": "Nuevo"}, borrador["hash"])
    with pytest.raises(ValueError):
        repo.publicar("CIM", "  ")

    publicada = repo.publicar("CIM", "Rol mas corto")
    assert publicada["version"] == 2 and publicada["activa"]
    assert publicada["nota"] == "Rol mas corto"
    assert [a["version"] for a in repo.activaciones("CIM")] == [1, 2]
    assert repo.listar()[1]["borrador"] is None


def test_publicar_una_copia_de_otra_version_se_rechaza() -> None:
    repo.crear_borrador("CIM")
    with pytest.raises(repo.SinCambios):
        repo.publicar("CIM", "sin cambios")


def test_una_version_publicada_no_se_edita() -> None:
    _editar("CIM", system="v2")
    repo.publicar("CIM", "v2")
    # El unico camino de edicion es el borrador, y ya no lo hay.
    with pytest.raises(repo.PromptInexistente):
        repo.guardar_borrador("CIM", piezas_genericas(LayerName.CIM), "cualquiera")
    assert repo.obtener("CIM", 1)["piezas"] == piezas_genericas(LayerName.CIM)


def test_reactivar_una_version_anterior_es_un_rollback() -> None:
    _editar("ARQ", system="v2")
    repo.publicar("ARQ", "v2")

    activa = repo.activar("ARQ", 1)
    assert activa["version"] == 1
    assert [v["version"] for v in repo.versiones("ARQ")] == [2, 1]
    assert [a["version"] for a in repo.activaciones("ARQ")] == [1, 2, 1]


def test_un_borrador_no_se_activa_y_se_puede_descartar() -> None:
    repo.crear_borrador("CODE")
    with pytest.raises(ValueError):
        repo.activar("CODE", 2)
    repo.descartar_borrador("CODE")
    with pytest.raises(repo.PromptInexistente):
        repo.obtener("CODE", "borrador")
    # El numero liberado se reutiliza: nadie publico la v2.
    assert repo.crear_borrador("CODE")["version"] == 2


def test_un_agente_sin_prompts_no_es_valido() -> None:
    with pytest.raises(repo.PromptInexistente):
        repo.obtener("PSM")


# --------------------------------------------------------------------------
# Resolucion
# --------------------------------------------------------------------------


def test_el_juego_usa_la_activa_salvo_lo_fijado() -> None:
    _editar("CIM", system="v2")
    repo.publicar("CIM", "v2")
    _editar("PIM", system="borrador pim")

    juego = repo.resolver_juego({"CIM": 1, "PIM": "borrador"})
    assert juego[LayerName.CIM].version == 1
    assert juego[LayerName.PIM].estado == "borrador"
    assert juego[LayerName.PIM].system() == "borrador pim"
    assert juego[LayerName.ARQ].version == 1


def test_los_experimentos_rechazan_borradores() -> None:
    repo.crear_borrador("CIM")
    with pytest.raises(ValueError):
        repo.resolver_juego({"CIM": "borrador"}, permitir_borrador=False)


def test_una_version_fijada_inexistente_se_rechaza() -> None:
    with pytest.raises(repo.PromptInexistente):
        repo.resolver_juego({"CIM": 9})


def test_el_respaldo_restaura_las_mismas_versiones_y_la_activa() -> None:
    _editar("CIM", system="Eres un analista.")
    repo.publicar("CIM", nota="v2")
    respaldo = repo.exportar()

    # Sobre una base con prompts no se mezcla: duplicaria numeros de version.
    with pytest.raises(repo.RespaldoInvalido, match="ya tiene prompts"):
        repo.restaurar(respaldo)

    _editar("PIM", system="Cambio posterior al respaldo.")
    assert "PIM" in repo.restaurar(respaldo, reemplazar=True)
    restaurado = repo.exportar()
    assert restaurado["versiones"] == respaldo["versiones"]
    assert restaurado["prompts"] == respaldo["prompts"]
    assert repo.obtener("CIM")["version"] == 2
    assert repo.listar()[0]["borrador"] is None


def test_un_respaldo_sin_la_version_activa_se_rechaza() -> None:
    respaldo = repo.exportar()
    respaldo["versiones"] = [v for v in respaldo["versiones"] if v["agente"] != "CODE"]
    with pytest.raises(repo.RespaldoInvalido, match="CODE"):
        repo.restaurar(respaldo, reemplazar=True)
    # Nada se borro: la validacion ocurre antes de tocar la base.
    assert repo.obtener("CODE")["version"] == 1


def test_sin_atlas_no_hay_prompts(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ninguna ejecucion recurre a un texto local si Atlas no responde."""

    class Caida:
        def find_one(self, *args, **kwargs):
            raise ServerSelectionTimeoutError("sin red")

    monkeypatch.setattr(repo, "_prompts", lambda: Caida())
    with pytest.raises(repo.PromptsNoDisponibles):
        repo.resolver_juego()
    with pytest.raises(repo.PromptsNoDisponibles):
        repo.paquete_activo("CIM")


# --------------------------------------------------------------------------
# Uso por los agentes y el grafo
# --------------------------------------------------------------------------


def test_el_agente_usa_la_version_activa() -> None:
    from agents.cim_agent import generate_cim

    _editar("CIM", system="Rol de la v2")
    repo.publicar("CIM", "v2")
    motor = LLMSimulado([cim_valido()])

    generate_cim("requisitos de prueba", requisitos_validos(), llm=motor)
    assert motor.invocaciones[0][0].content == "Rol de la v2"


def test_la_reparacion_usa_la_pieza_del_paquete() -> None:
    from agents.cim_agent import generate_cim

    _editar("CIM", reparacion="{{ peticion }}\nARREGLA:\n{{ retroalimentacion }}")
    repo.publicar("CIM", "reparacion propia")
    invalido = cim_valido()
    invalido["historias_usuario"][0]["actor"] = "inexistente"
    motor = LLMSimulado([invalido, cim_valido()])

    generate_cim("requisitos de prueba", requisitos_validos(), llm=motor)
    assert "ARREGLA:" in motor.invocaciones[1][1].content


def test_la_ejecucion_registra_sus_prompts(monkeypatch: pytest.MonkeyPatch) -> None:
    from graph.pipeline import build_layer_registry, run_pipeline
    from services import state_repository

    registradas: dict = {}
    monkeypatch.setattr(
        state_repository,
        "create_run",
        lambda run_id, texto, metadata=None: registradas.update(metadata or {}),
    )
    for nombre in ("update_run_status", "append_event", "save_artifact", "save_metrics"):
        monkeypatch.setattr(state_repository, nombre, lambda *a, **k: None)
    _editar("PIM", system="pim en borrador")
    juego = repo.resolver_juego({"PIM": "borrador"})

    run_pipeline(
        "requisitos de prueba",
        llm=LLMPorCapa({"CIMArtifact": [cim_valido()]}),
        registro=build_layer_registry(macro_qa=False, prompts=juego)[:1],
    )
    # Solo la capa REQUISITOS corrio, y es lo que queda registrado.
    assert set(registradas["prompts"]) == {"REQUISITOS"}
    assert registradas["prompts"]["REQUISITOS"] == {
        "version": 1,
        "estado": "publicada",
        "hash": juego[LayerName.REQUISITOS].hash,
    }


def test_el_registro_de_capas_aplica_el_juego_resuelto() -> None:
    from graph.pipeline import build_layer_registry

    _editar("PIM", system="pim en borrador")
    juego = repo.resolver_juego({"PIM": "borrador"})
    registro = build_layer_registry(macro_qa=False, prompts=juego)
    pim = next(spec for spec in registro if spec.layer == LayerName.PIM)
    assert pim.system_prompt == "pim en borrador"
    assert pim.paquete.estado == "borrador"


# --------------------------------------------------------------------------
# Arnes de experimentos
# --------------------------------------------------------------------------


def test_los_conflictos_de_prompts_se_detectan_por_agente() -> None:
    from benchmarks.arnes import conflictos_de_prompts

    juego = repo.resolver_juego()
    mismo = {"agente": "CIM", "prompt": {"hash": juego[LayerName.CIM].hash}}
    otro = {"agente": "PIM", "prompt": {"hash": "otro"}}
    anterior = {"agente": "ARQ"}  # sin prompt registrado: anterior a la Fase A

    assert conflictos_de_prompts([mismo], juego) == []
    assert conflictos_de_prompts([mismo, otro, anterior], juego) == ["ARQ", "PIM"]
