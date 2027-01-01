"""Esquema de `config.toml`. Cada módulo valida su propia sección."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from keylume.sdk import HexColor

SCHEMA_VERSION = 2

BackendName = Literal["gamesense", "simulator"]


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CoreConfig(_Section):
    backend: BackendName = "gamesense"
    launch_steelseries: bool = Field(
        default=True,
        title="Abrir SteelSeries GG",
        description="Si está cerrado al iniciar KeyLume, lo abre en segundo plano.",
    )
    fps: int = Field(default=30, ge=1, le=30)
    heartbeat_s: float = Field(default=2.0, ge=1, le=50)  # la sesión de GG caduca a los 60 s
    # GameSense pinta el teclado entero: este es el color de lo que nadie pinta.
    # Apagado: con los LED tan tenues, cualquier gris se ve teñido.
    base_color: HexColor = Field(
        default=(0, 0, 0),
        title="Teclas sin usar",
        description="Color de las teclas que no pinta ningún módulo.",
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"


class ApiConfig(_Section):
    enabled: bool = True
    port: int = Field(default=0, ge=0, le=65535)  # 0 = uno libre en cada arranque


class AppConfig(_Section):
    schema_version: int = SCHEMA_VERSION
    core: CoreConfig = CoreConfig()
    api: ApiConfig = ApiConfig()
    modules: dict[str, dict[str, Any]] = Field(default_factory=dict)
