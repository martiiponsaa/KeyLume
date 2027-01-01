"""Contrato de los módulos y lo que el núcleo les ofrece."""

import logging
from abc import ABC
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any, ClassVar, Protocol

from pydantic import BaseModel, ConfigDict, Field

from keylume.sdk.events import Event, EventHandler
from keylume.sdk.keys import KeyId
from keylume.sdk.layer import Layer


def priority_field(default: int) -> Any:
    return Field(
        default=default,
        ge=0,
        le=100,
        title="Prioridad",
        description="Si dos módulos usan las mismas teclas, se ve el que tenga el número más alto.",
    )


class HotkeyError(Exception):
    """El atajo no es válido o ya lo usa otra aplicación."""


@dataclass(frozen=True, slots=True)
class BatteryStatus:
    percent: int
    charging: bool
    plugged: bool


class LockKey(StrEnum):
    CAPS = "caps"
    NUM = "num"


class KeyMapView(Protocol):
    """Mapa de teclas en solo lectura."""

    def __contains__(self, key: object) -> bool: ...
    def keys(self) -> tuple[KeyId, ...]: ...


class EventBus(Protocol):
    def subscribe(self, topic: str, handler: EventHandler) -> None: ...
    def publish(self, event: Event) -> None: ...


class HotkeyService(Protocol):
    def register(self, name: str, combo: str, callback: Callable[[], None]) -> None:
        """Registra un atajo (`ctrl+alt+p`). Lanza `HotkeyError` si no se puede."""

    def unregister(self, name: str) -> None: ...


class SystemInfo(Protocol):
    def battery(self) -> BatteryStatus | None:
        """Estado de la batería, o `None` si el equipo no tiene."""

    def idle_s(self) -> float:
        """Segundos desde la última vez que se tocó el teclado o el ratón."""

    def lock_on(self, key: LockKey) -> bool:
        """Si Bloq Mayús o Bloq Num está activo."""

    def now(self) -> datetime:
        """Fecha y hora locales. Para medir tiempos, `ctx.clock`."""


class Storage(Protocol):
    """Datos propios del módulo que sobreviven a un reinicio. Solo valores de JSON."""

    def load(self) -> dict[str, Any]: ...
    def save(self, data: Mapping[str, Any]) -> None: ...


@dataclass(frozen=True, slots=True)
class Action:
    """Botón que la ventana enseña para un módulo: publica un evento en el bus."""

    label: str
    topic: str
    data: Mapping[str, Any] = field(default_factory=dict)
    quick: bool = False  # también en la página de inicio


class ModuleConfig(BaseModel):
    """Configuración común; cada módulo hereda y añade sus campos.

    La ventana genera el formulario a partir de aquí: `title` y `description` de cada
    `Field`, y en `json_schema_extra`, `unit` (texto) y `widget` (`hotkey` o `time`).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = False
    priority: int = priority_field(50)


@dataclass(frozen=True, slots=True)
class ModuleContext:
    """Lo único que un módulo ve del núcleo.

    Las suscripciones y los atajos se liberan solos al parar el módulo.
    """

    layer: Layer
    keys: KeyMapView
    events: EventBus
    hotkeys: HotkeyService
    system: SystemInfo
    storage: Storage
    clock: Callable[[], float]
    log: logging.Logger


class Module[ConfigT: ModuleConfig](ABC):
    id: ClassVar[str]
    name: ClassVar[str]
    version: ClassVar[str]
    Config: ClassVar[type[ModuleConfig]]
    description: ClassVar[str] = ""
    zone: ClassVar[tuple[KeyId, ...]] = ()  # teclas que usa, para señalarlas en la ventana
    actions: ClassVar[tuple[Action, ...]] = ()

    def __init__(self, ctx: ModuleContext, config: ConfigT) -> None:
        self.ctx = ctx
        self.config = config
        self.notice = ""  # problema que la persona debería conocer

    async def start(self) -> None:  # noqa: B027
        """Abre recursos, se suscribe a eventos y registra atajos."""

    async def stop(self) -> None:  # noqa: B027
        """Libera los recursos. Debe ser idempotente."""

    def tick(self, now: float) -> None:  # noqa: B027
        """Animación. Se llama en cada vuelta del render: nunca debe bloquear."""

    def summary(self) -> str:
        """Estado actual en pocas palabras, para la ventana."""
        return ""

    def on_config_changed(self, config: ConfigT) -> None:
        self.config = config
