"""Configuracion central del pipeline Agentic MDA."""

from __future__ import annotations

from pathlib import Path

from enum import Enum
from functools import lru_cache
from urllib.parse import quote_plus

from pydantic import Field, SecretStr, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict

from schemas.layers.psm import EstiloArquitectonico, PilaTecnologica


class LLMProvider(str, Enum):
    """Motores de inferencia soportados por la factory de LLMs."""

    DEEPSEEK = "deepseek"
    OPENAI = "openai"
    ANTHROPIC = "anthropic"


class Settings(BaseSettings):
    """Contrato único de configuracion."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Identidad del proyecto ---
    app_name: str = "Agentic MDA"
    app_version: str = "1.0.0"

    # --- Claves de proveedores de LLM ---
    deepseek_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None

    # --- Motor de inferencia activo ---
    llm_provider: LLMProvider = LLMProvider.DEEPSEEK
    llm_model: str = "deepseek-flash"
    # Temperatura 0: la generacion de modelos MDA debe ser lo mas
    # determinista posible para que los experimentos sean reproducibles.
    llm_temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    llm_max_retries: int = Field(default=2, ge=0)
    llm_timeout_seconds: int = Field(default=120, gt=0)
    llm_max_output_tokens: int = Field(default=128_000, gt=0)
    modelos_por_capa: dict[str, str] = Field(default_factory=dict)

    # --- Persistencia de artefactos (MongoDB Atlas) ---
    mongodb_username: str | None = None
    mongodb_password: SecretStr | None = None
    mongodb_uri: str | None = None
    mongodb_db: str = "agentic_mda"
    mongodb_timeout_ms: int = Field(default=10_000, gt=0)

    # --- Control del pipeline y de los bucles de autocorreccion ---
    max_self_healing_attempts: int = Field(default=3, ge=1)
    # ADR-061: revision semantica del CIM con el modelo de la capa, despues del Micro-QA determinista.
    verificar_cim_semantica: bool = True
    candidatos_pim: int = Field(default=3, ge=1, le=5)
    temperatura_candidatos: float = Field(default=0.7, ge=0.0, le=2.0)

    max_reparaciones_en_ejecucion: int = Field(default=2, ge=0, le=5)
    generated_output_dir: str = str(
        Path(__file__).resolve().parents[2] / "mda_generated"
    )
    proyectos_dir: str = str(Path(__file__).resolve().parents[2] / "mda_proyectos")

    # --- Plataforma objetivo de la generacion de codigo ---
    target_stack: PilaTecnologica = PilaTecnologica.FASTAPI_POSTGRESQL
    target_architecture: EstiloArquitectonico = EstiloArquitectonico.POR_CAPAS
    zona_horaria: str = Field(
        default="America/Guayaquil", pattern=r"^[A-Za-z_]+(/[A-Za-z0-9_+-]+)*$"
    )

    # --- Configuracion de los experimentos ---
    # Retiran capas del registro sin borrar su codigo. Sin ARQ, el PSM usa `target_architecture` (por capas) y no se consulta al modelo; sin PATRONES, ninguna operacion aplica Strategy. Por defecto el pipeline no cambia.
    omitir_arq: bool = False
    omitir_patrones: bool = False

    # --- Macro-QA sobre el sistema en ejecucion (capa DOCKER) ---
    # Activa la capa terminal que construye la imagen, levanta el servicio con
    # PostgreSQL y sondea cada ruta del PSM.
    enable_macro_qa: bool = True
    # Cotas de tiempo por etapa. Un contenedor colgado no debe dejar la ejecucion bloqueada: agotar una cota es un resultado del informe, no una excepcion.
    docker_build_timeout_s: int = Field(default=600, gt=0)
    docker_ready_timeout_s: int = Field(default=120, gt=0)
    docker_probe_timeout_s: int = Field(default=10, gt=0)

    # --- Observabilidad ---
    log_level: str = "INFO"

    # --- Capa expositiva --------------------------------------------------
    cors_origins: list[str] = ["http://localhost:3000"]
    max_concurrent_runs: int = Field(default=1, ge=1)
    # Intervalo de sondeo de la bitacora en Atlas del stream SSE. Medio segundo es imperceptible frente a capas que tardan decenas de segundos.
    sse_poll_interval_s: float = Field(default=0.5, gt=0)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def resolved_mongodb_uri(self) -> str | None:
        """URI de Mongo con credenciales inyectadas y URL-encoded."""
        if not self.mongodb_uri:
            return None

        uri = self.mongodb_uri
        if self.mongodb_username:
            user = quote_plus(self.mongodb_username)
            for marker in ("<db_username>", "<username>", "{username}"):
                uri = uri.replace(marker, user)
        if self.mongodb_password:
            password = quote_plus(self.mongodb_password.get_secret_value())
            for marker in ("<db_password>", "<password>", "{password}"):
                uri = uri.replace(marker, password)
        return uri

    def api_key_for(self, provider: LLMProvider) -> SecretStr | None:
        """Devuelve la clave configurada para un proveedor dado."""
        return {
            LLMProvider.DEEPSEEK: self.deepseek_api_key,
            LLMProvider.OPENAI: self.openai_api_key,
            LLMProvider.ANTHROPIC: self.anthropic_api_key,
        }[provider]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Instancia unica de configuracion (cacheada para todo el proceso)."""
    return Settings()
