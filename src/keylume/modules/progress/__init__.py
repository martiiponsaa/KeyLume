"""Barra de progreso genérica en F1–F12, alimentada por la API local o el CLI.

Eventos: `progress.update` {source, value: 0-100} y `progress.clear` {source | None}.
"""

from dataclasses import dataclass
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
)


class ProgressConfig(ModuleConfig):
    enabled: bool = True
    priority: int = priority_field(50)
    color: HexColor = Field(default=(0, 200, 255), title="Progreso")
    background: HexColor = Field(default=(0, 16, 22), title="Fondo")
    done_color: HexColor = Field(default=(0, 255, 80), title="Terminado")
    done_hold_s: float = Field(
        default=3.0,
        ge=0,
        le=60,
        title="Mantener al terminar",
        description="Cuánto se queda la barra llena antes de desaparecer.",
        json_schema_extra={"unit": "s"},
    )
    stale_after_s: float = Field(
        default=600.0,
        ge=1,
        title="Retirar sin novedades",
        description="Quita la barra si el programa deja de informar.",
        json_schema_extra={"unit": "s"},
    )


@dataclass(slots=True)
class _Task:
    value: float
    updated: float


class ProgressModule(Module[ProgressConfig]):
    id: ClassVar[str] = "progress"
    name: ClassVar[str] = "Barra de progreso"
    version: ClassVar[str] = "1.0.0"
    Config: ClassVar[type[ModuleConfig]] = ProgressConfig
    description = "Muestra el avance de cualquier tarea que lo envíe con el comando keylume."
    zone = FUNCTION_ROW
    actions = (
        Action("Probar al 40 %", "progress.update", {"source": "prueba", "value": 40}),
        Action("Quitar barra", "progress.clear"),
    )

    async def start(self) -> None:
        self._tasks: dict[str, _Task] = {}
        self.ctx.events.subscribe("progress.update", self._on_update)
        self.ctx.events.subscribe("progress.clear", self._on_clear)

    def _on_update(self, event: Event) -> None:
        source = str(event.data["source"])
        value = min(100.0, max(0.0, float(event.data["value"])))
        previous = self._tasks.pop(source, None)
        # Se reinserta al final: la última tarea actualizada es la que se ve.
        self._tasks[source] = _Task(value, self.ctx.clock())
        if value >= 100 and (previous is None or previous.value < 100):
            self.ctx.layer.flash(self.config.done_color)

    def _on_clear(self, event: Event) -> None:
        source = event.data.get("source")
        if source is None:
            self._tasks.clear()
        else:
            self._tasks.pop(str(source), None)

    def summary(self) -> str:
        if not self._tasks:
            return "Sin tareas"
        source, task = next(reversed(self._tasks.items()))
        return f"{source}: {task.value:.0f} %"

    def tick(self, now: float) -> None:
        for source, task in list(self._tasks.items()):
            limit = self.config.done_hold_s if task.value >= 100 else self.config.stale_after_s
            if now - task.updated >= limit:
                del self._tasks[source]
        if not self._tasks:
            self.ctx.layer.clear()
            return
        task = next(reversed(self._tasks.values()))
        color = self.config.done_color if task.value >= 100 else self.config.color
        self.ctx.layer.bar(FUNCTION_ROW, task.value / 100, color, self.config.background)
