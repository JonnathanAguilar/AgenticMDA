"""Configuracion comun de la suite."""

from __future__ import annotations

import pytest

from tests.dobles import prompts_en_memoria


@pytest.fixture(autouse=True)
def prompts_sembrados(monkeypatch: pytest.MonkeyPatch):
    return prompts_en_memoria(monkeypatch)


@pytest.fixture(autouse=True)
def proyectos_aparte(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory):
    """Las ejecuciones de la suite no dejan proyectos en `mda_proyectos` (C7)."""
    from config.settings import get_settings

    monkeypatch.setattr(get_settings(), "proyectos_dir", str(tmp_path_factory.mktemp("proyectos")))


@pytest.fixture(autouse=True)
def un_candidato_por_capa(monkeypatch: pytest.MonkeyPatch):
    """Un solo candidato de PIM (M3): los dobles responden en secuencia y cada prueba
    declara cuantas respuestas consume la capa. `test_mejor_de_n.py` lo sube."""
    from config.settings import get_settings

    monkeypatch.setattr(get_settings(), "candidatos_pim", 1)


@pytest.fixture(autouse=True)
def sin_modelos_del_entorno(monkeypatch: pytest.MonkeyPatch):
    """Las pruebas usan los dobles: MODELOS_POR_CAPA del .env construiria modelos reales y gastaria."""
    from config.settings import get_settings

    monkeypatch.setattr(get_settings(), "modelos_por_capa", {})


@pytest.fixture(autouse=True)
def sin_verificacion_semantica(monkeypatch: pytest.MonkeyPatch):
    """ADR-061: la revision semantica del CIM llama a un modelo real; las pruebas que la ejercen la activan."""
    from config.settings import get_settings

    monkeypatch.setattr(get_settings(), "verificar_cim_semantica", False)
