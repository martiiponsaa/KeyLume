"""Pomodoro: las teclas F se apagan a medida que pasa la sesión.

Trabajo y descanso se alternan solos hasta reiniciar. La fila 1-0 cuenta las sesiones
terminadas hoy.
Atajos: iniciar/pausar y reiniciar. Eventos: `pomodoro.toggle` y `pomodoro.reset`.
"""

import math
from collections.abc import Callable
from enum import Enum
from typing import ClassVar

from pydantic import Field

from keylume.sdk import (
    FUNCTION_ROW,
    NUMBER_ROW,
    Action,
    Color,
    HexColor,
    HotkeyError,
    Module,
    ModuleConfig,
    priority_field,
    scale,
)


class PomodoroConfig(ModuleConfig):
    enabled: bool = True
    priority: int = priority_field(40)
    work_min: float = Field(
        default=25,
        gt=0,
        le=240,
        title="Trabajo",
        description="Los cambios de duración se aplican a la siguiente fase.",
        json_schema_extra={"unit": "min"},
    )
    short_break_min: float = Field(
        default=5, gt=0, le=120, title="Descanso", json_schema_extra={"unit": "min"}
    )
    long_break_min: float = Field(
        default=15, gt=0, le=240, title="Descanso largo", json_schema_extra={"unit": "min"}
    )
    sessions_before_long_break: int = Field(
        default=4,
        ge=1,
        le=12,
        title="Descanso largo cada",
        json_schema_extra={"unit": "sesiones"},
    )
    show_count: bool = Field(
        default=True,
        title="Contar sesiones",
        description="Enciende en la fila 1-0 una tecla por cada sesión terminada hoy.",
    )
    hotkey_toggle: str = Field(
        default="ctrl+alt+p", title="Iniciar o pausar", json_schema_extra={"widget": "hotkey"}
    )
    hotkey_reset: str = Field(
        default="ctrl+alt+shift+p", title="Reiniciar", json_schema_extra={"widget": "hotkey"}
    )
    work_color: HexColor = Field(default=(255, 60, 0), title="Trabajo")
    break_color: HexColor = Field(default=(0, 200, 120), title="Descanso")
    count_color: HexColor = Field(default=(255, 60, 0), title="Sesiones de hoy")


class Phase(Enum):
    IDLE = "idle"
    WORK = "work"
    BREAK = "break"


class PomodoroModule(Module[PomodoroConfig]):
    id: ClassVar[str] = "pomodoro"
    name: ClassVar[str] = "Pomodoro"
    version: ClassVar[str] = "1.2.0"
    Config: ClassVar[type[ModuleConfig]] = PomodoroConfig
    description = "Las teclas F se apagan con el tiempo. Trabajo y descanso se alternan solos."
    zone = FUNCTION_ROW + NUMBER_ROW
    actions = (
        Action("Iniciar o pausar", "pomodoro.toggle", quick=True),
        Action("Reiniciar", "pomodoro.reset"),
    )

    async def start(self) -> None:
        self.phase = Phase.IDLE
        self.paused = False
        self._sessions = 0
        self._load_count()
        self._duration = 0.0
        self._left = 0.0
        self._last = self.ctx.clock()
        self.ctx.events.subscribe("pomodoro.toggle", lambda event: self.toggle())
        self.ctx.events.subscribe("pomodoro.reset", lambda event: self.reset())
        self._register_hotkeys()

    def on_config_changed(self, config: PomodoroConfig) -> None:
        old, self.config = self.config, config
        if (old.hotkey_toggle, old.hotkey_reset) != (config.hotkey_toggle, config.hotkey_reset):
            self.ctx.hotkeys.unregister("toggle")
            self.ctx.hotkeys.unregister("reset")
            self._register_hotkeys()

    def _register_hotkeys(self) -> None:
        self.notice = ""
        self._register("toggle", self.config.hotkey_toggle, self.toggle)
        self._register("reset", self.config.hotkey_reset, self.reset)

    def _register(self, name: str, combo: str, callback: Callable[[], None]) -> None:
        try:
            self.ctx.hotkeys.register(name, combo, callback)
        except HotkeyError as exc:  # sigue siendo útil desde el CLI
            self.notice = f"El atajo {combo} no funciona: {exc}."
            self.ctx.log.warning("Atajo %s no disponible: %s", combo, exc)

    def toggle(self) -> None:
        if self.phase is Phase.IDLE:
            self._enter(Phase.WORK, self.config.work_min)
        else:
            self.paused = not self.paused

    def reset(self) -> None:
        self.phase = Phase.IDLE
        self.paused = False
        self._sessions = 0

    def _load_count(self) -> None:
        data = self.ctx.storage.load()
        count = data.get("count")
        self._day = str(data.get("day", ""))
        self._count = count if isinstance(count, int) and count > 0 else 0

    def _today(self) -> str:
        return self.ctx.system.now().date().isoformat()

    @property
    def sessions_today(self) -> int:
        return self._count if self._day == self._today() else 0

    def _count_session(self) -> None:
        self._count = self.sessions_today + 1
        self._day = self._today()
        self.ctx.storage.save({"day": self._day, "count": self._count})

    def summary(self) -> str:
        today = f" · {self.sessions_today} hoy" if self.sessions_today else ""
        return self._phase_summary() + today

    def _phase_summary(self) -> str:
        if self.phase is Phase.IDLE:
            return "Listo para empezar"
        minutes, seconds = divmod(max(0, math.ceil(self._left)), 60)
        name = "Trabajo" if self.phase is Phase.WORK else "Descanso"
        return f"{'En pausa' if self.paused else name}, quedan {minutes}:{seconds:02}"

    def _enter(self, phase: Phase, minutes: float) -> None:
        self.phase = phase
        self.paused = False
        self._duration = self._left = minutes * 60
        self._last = self.ctx.clock()

    def _finish_phase(self) -> None:
        if self.phase is Phase.WORK:
            self._sessions += 1
            self._count_session()
            long_break = self._sessions % self.config.sessions_before_long_break == 0
            minutes = self.config.long_break_min if long_break else self.config.short_break_min
            self._enter(Phase.BREAK, minutes)
            self.ctx.layer.flash(self.config.break_color, 1.0)
        else:
            self._enter(Phase.WORK, self.config.work_min)
            self.ctx.layer.flash(self.config.work_color, 1.0)

    def tick(self, now: float) -> None:
        elapsed, self._last = max(0.0, now - self._last), now
        if self.phase is not Phase.IDLE and not self.paused:
            self._left -= elapsed
            if self._left <= 0:
                self._finish_phase()
        if self.phase is Phase.IDLE:
            self.ctx.layer.clear()
            return
        self.ctx.layer.clear()
        if self.config.show_count:
            done = NUMBER_ROW[: self.sessions_today]  # a partir de diez, todas encendidas
            self.ctx.layer.fill(done, self._dim(self.config.count_color))
        self.ctx.layer.bar(FUNCTION_ROW, self._left / self._duration, self._color(), (0, 0, 0))

    def _color(self) -> Color:
        color = self.config.work_color if self.phase is Phase.WORK else self.config.break_color
        return self._dim(color)

    def _dim(self, color: Color) -> Color:
        return scale(color, 0.25) if self.paused else color
