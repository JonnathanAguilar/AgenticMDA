"""Crea los modelos de chat (LLM) y elige el proveedor activo.

Asi el resto del sistema usa `get_llm()` sin conocer la libreria de cada proveedor.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from config.settings import LLMProvider, get_settings

if TYPE_CHECKING:  # pragma: no cover - solo para tipado estatico
    from langchain_core.language_models.chat_models import BaseChatModel


class UnsupportedProviderError(ValueError):
    """El proveedor solicitado no esta soportado por la factory."""


class MissingAPIKeyError(RuntimeError):
    """El proveedor es valido pero no tiene clave de API configurada."""


DEFAULT_MODELS: dict[LLMProvider, str] = {
    LLMProvider.DEEPSEEK: "deepseek-flash",
    LLMProvider.OPENAI: "gpt-5.6-luna",
    LLMProvider.ANTHROPIC: "claude-sonnet-5-5",
}


def _declarado_en_catalogo(model: str) -> tuple[bool, float | None, dict[str, Any]]:
    """Temperatura y argumentos con que el catalogo (`benchmarks/modelos.json`) declara un modelo.

    Algunos modelos rechazan `temperature`.
    """
    from benchmarks.modelos import catalogo

    for entrada in catalogo().values():
        if entrada.modelo == model:
            return True, entrada.temperatura, dict(entrada.extra)
    return False, None, {}


def nombre_modelo(llm: object) -> str:
    """Nombre del modelo de un motor ya construido, sin importar el proveedor."""
    for atributo in ("model_name", "model"):
        valor = getattr(llm, atributo, None)
        if isinstance(valor, str) and valor:
            return valor
    return type(llm).__name__


def _coerce_provider(provider: LLMProvider | str) -> LLMProvider:
    try:
        return LLMProvider(provider)
    except ValueError as exc:
        soportados = ", ".join(p.value for p in LLMProvider)
        raise UnsupportedProviderError(
            f"Proveedor de LLM no soportado: '{provider}'. Soportados: {soportados}."
        ) from exc


def get_llm(
    provider: LLMProvider | str | None = None,
    model: str | None = None,
    temperature: float | None = None,
    *,
    sin_temperatura: bool = False,
    extra: dict[str, Any] | None = None,
) -> BaseChatModel:
    """Crea un modelo de chat listo para salida estructurada. Lo que no se indique sale de la configuracion.

    Solo lo construye: no llama a la API. `sin_temperatura` omite la temperatura para los modelos
    que la rechazan.
    """
    settings = get_settings()

    resolved_provider = _coerce_provider(provider or settings.llm_provider)
    if model is None:
        model = (
            settings.llm_model
            if resolved_provider == settings.llm_provider
            else DEFAULT_MODELS[resolved_provider]
        )
    if temperature is None and not sin_temperatura:
        en_catalogo, temperatura_declarada, extra_declarado = _declarado_en_catalogo(model)
        if en_catalogo:
            temperature = temperatura_declarada
            sin_temperatura = temperatura_declarada is None
            extra = {**extra_declarado, **(extra or {})}
        else:
            temperature = settings.llm_temperature
    if sin_temperatura:
        temperature = None

    api_key = settings.api_key_for(resolved_provider)
    if api_key is None:
        raise MissingAPIKeyError(
            f"Falta la clave de API para '{resolved_provider.value}'. "
            f"Define {resolved_provider.value.upper()}_API_KEY en el archivo .env."
        )

    comunes = {
        "model": model,
        "temperature": temperature,
        "max_retries": settings.llm_max_retries,
        "timeout": settings.llm_timeout_seconds,
        # Se fija explicitamente en todos los proveedores: el PSM de un dominio
        # extenso puede superar el default del proveedor y truncarse a mitad de la
        # llamada a herramienta, dejando un JSON incompleto.
        "max_tokens": settings.llm_max_output_tokens,
        "api_key": api_key,
    }

    if resolved_provider is LLMProvider.DEEPSEEK:
        from langchain_deepseek import ChatDeepSeek

        # El modo de razonamiento viene activado por defecto en los modelos V4
        # y hay que desactivarlo por dos razones concretas del pipeline:
        #
        # 1. Rechaza el `tool_choice` forzado que `with_structured_output()`
        #    necesita para garantizar la salida estructurada (error 400
        #    "Thinking mode does not support this tool_choice").
        # 2. Ignora `temperature`, lo que anularia el determinismo con el que
        #    se fijo temperatura 0 para que los experimentos sean reproducibles.
        return ChatDeepSeek(
            **{"extra_body": {"thinking": {"type": "disabled"}}, **comunes, **(extra or {})},
        )

    if resolved_provider is LLMProvider.OPENAI:
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(**{**comunes, **(extra or {})})

    if resolved_provider is LLMProvider.ANTHROPIC:
        from langchain_anthropic import ChatAnthropic

        # ChatAnthropic nombra el modelo y el limite de salida distinto al resto
        # de integraciones, y exige `stop` explicito. Los argumentos del catalogo
        # (p. ej. `effort` o un `timeout` mayor para Opus) se combinan como
        # diccionario para poder sustituir los comunes sin repetir la clave.
        return ChatAnthropic(
            **{
                "model_name": model,
                "temperature": temperature,
                "max_retries": settings.llm_max_retries,
                "timeout": settings.llm_timeout_seconds,
                "max_tokens_to_sample": settings.llm_max_output_tokens,
                "stop": None,
                "api_key": api_key,
                **(extra or {}),
            }
        )

    raise UnsupportedProviderError(  # pragma: no cover - inalcanzable
        f"Proveedor sin implementacion: {resolved_provider}"
    )


def describe_active_llm() -> dict[str, object]:
    """Resumen del motor activo, para el endpoint de salud y la bitacora."""
    settings = get_settings()
    return {
        "provider": settings.llm_provider.value,
        "model": settings.llm_model,
        "temperature": settings.llm_temperature,
        "api_key_configured": settings.api_key_for(settings.llm_provider) is not None,
    }
