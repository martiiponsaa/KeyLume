"""Temporizador: una cuenta atrás libre en las teclas F.

Eventos: `timer.start` {minutes}, `timer.toggle` y `timer.cancel`.
"""

import math
from enum import Enum
from typing import ClassVar

from pydantic import Field

from keylume.sdk import (
    FUNCTION_ROW,
    Action,
    Event,
    HexColor,
    Module,
    ModuleConfig,
    priority_field,
    scale,
)


class TimerConfig(ModuleConfig):
    enabled: bool = True
    priority: int = priority_field(45)
    duration_min: float = Field(
        default=10,
        gt=0,
        le=1440,
        title="Duración",
        description="La que usa el botón Iniciar. Con el comando keylume puedes poner otra.",
        json_schema_extra={"unit": "min"},
    )
    done_hold_s: float = Field(
        default=30,
        ge=0,
        le=3600,
        title="Mantener al terminar",
        description="Cuánto se quedan encendidas las teclas cuando acaba.",
        json_schema_extra={"unit": "s"},
    )
    color: HexColor = Field(default=(150, 0, 255), title="Cuenta atrás")
    done_color: HexColor = Field(default=(0, 255, 80), title="Terminado")


class State(Enum):
    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"
    DONE = "done"


class TimerModule(Module[TimerConfig]):
    id: ClassVar[str] = "timer"
    name: ClassVar[str] = "Temporizador"
    version: ClassVar[str] = "1.0.0"
    Config: ClassVar[type[ModuleConfig]] = TimerConfig
    description = "Cuenta atrás en las teclas F, con un destello al terminar."
    zone = FUNCTION_ROW
    actions = (
        Action("Iniciar o pausar", "timer.toggle", quick=True),
        Action("Cancelar", "timer.cancel"),
    )

    async def start(self) -> None:
        self.state = State.IDLE
        self._duration = 0.0
        self._left = 0.0  # en DONE, lo que falta para retirar el aviso
        self._last = self.ctx.clock()
        self.ctx.events.subscribe("timer.start", self._on_start)
        self.ctx.events.subscribe("timer.toggle", lambda event: self.toggle())
        self.ctx.events.subscribe("timer.cancel", lambda event: self.cancel())

    def _on_start(self, event: Event) -> None:
        self._begin(float(event.data["minutes"]))

    def _begin(self, minutes: float) -> None:
        self.state = State.RUNNING
        self._duration = self._left = minutes * 60
        self._last = self.ctx.clock()

    def toggle(self) -> None:
        if self.state is State.RUNNING:
            self.state = State.PAUSED
        elif self.state is State.PAUSED:
            self.state = State.RUNNING
        else:
            self._begin(self.config.duration_min)

    def cancel(self) -> None:
        self.state = State.IDLE

    def summary(self) -> str:
        if self.state is State.IDLE:
            return "Listo para empezar"
        if self.state is State.DONE:
            return "Terminado"
        minutes, seconds = divmod(math.ceil(self._left), 60)
        prefix = "En pausa, quedan" if self.state is State.PAUSED else "Quedan"
        return f"{prefix} {minutes}:{seconds:02}"

    def tick(self, now: float) -> None:
        elapsed, self._last = max(0.0, now - self._last), now
        if self.state in (State.RUNNING, State.DONE):
            self._left -= elapsed
            if self._left <= 0:
                self._advance()
        if self.state is State.IDLE:
            self.ctx.layer.clear()
        elif self.state is State.DONE:
            self.ctx.layer.fill(FUNCTION_ROW, self.config.done_color)
        else:
            paused = self.state is State.PAUSED
            color = scale(self.config.color, 0.25) if paused else self.config.color
            self.ctx.layer.bar(FUNCTION_ROW, self._left / self._duration, color, (0, 0, 0))

    def _advance(self) -> None:
        if self.state is State.RUNNING:
            self.state = State.DONE
            self._left = self.config.done_hold_s
            self.ctx.layer.flash(self.config.done_color, 2.0)
        else:
            self.state = State.IDLE
