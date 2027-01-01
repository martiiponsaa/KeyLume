"""Apagado automático: sin usar el equipo durante un rato, o de noche.

Por inactividad, los destellos (avisos, fin de una cuenta atrás) se siguen viendo. De
noche no: nadie quiere un destello a oscuras.
"""

from datetime import time
from typing import ClassVar

from pydantic import Field

from keylume.sdk import KeyId, Module, ModuleConfig, priority_field

BLACK = (0, 0, 0)
_TIME = r"^([01]\d|2[0-3]):[0-5]\d$"


class IdleConfig(ModuleConfig):
    enabled: bool = True
    priority: int = priority_field(100)
    idle_min: float = Field(
        default=5,
        ge=0,
        le=1440,
        title="Apagar sin actividad",
        description="Minutos sin tocar el teclado ni el ratón. Con 0 no se apaga por inactividad.",
        json_schema_extra={"unit": "min"},
    )
    night: bool = Field(
        default=False,
        title="Horario nocturno",
        description="Mantiene las luces apagadas entre estas horas, aunque uses el equipo.",
    )
    night_from: str = Field(
        default="23:00", pattern=_TIME, title="Desde", json_schema_extra={"widget": "time"}
    )
    night_to: str = Field(
        default="07:00", pattern=_TIME, title="Hasta", json_schema_extra={"widget": "time"}
    )


class IdleModule(Module[IdleConfig]):
    id: ClassVar[str] = "idle"
    name: ClassVar[str] = "Reposo"
    version: ClassVar[str] = "1.0.0"
    Config: ClassVar[type[ModuleConfig]] = IdleConfig
    description = "Apaga las luces cuando no usas el equipo. Vuelven al tocar una tecla o el ratón."

    def summary(self) -> str:
        if self._is_night():
            return "Apagado por horario"
        return "Apagado por inactividad" if self._is_idle() else "Luces encendidas"

    def tick(self, now: float) -> None:
        night = self._is_night()
        if night:
            # Un destello negro tapa también los destellos de los demás. Se renueva cada vuelta.
            self.ctx.layer.flash(BLACK, 1.0)
        if night or self._is_idle():
            self.ctx.layer.fill(KeyId, BLACK)
        else:
            self.ctx.layer.clear()

    def _is_idle(self) -> bool:
        limit = self.config.idle_min * 60
        return limit > 0 and self.ctx.system.idle_s() >= limit

    def _is_night(self) -> bool:
        if not self.config.night:
            return False
        now = self.ctx.system.now().time()
        start = time.fromisoformat(self.config.night_from)
        end = time.fromisoformat(self.config.night_to)
        if start <= end:
            return start <= now < end
        return now >= start or now < end  # cruza la medianoche
