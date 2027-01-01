"""Nivel de batería en el teclado numérico: se encienden las cifras de 0 a la decena actual."""

import math
from typing import ClassVar

from pydantic import Field

from keylume.sdk import (
    NUMPAD_DIGITS,
    BatteryStatus,
    Color,
    HexColor,
    Module,
    ModuleConfig,
    priority_field,
    scale,
)

PULSE_PERIOD_S = 2.0
PULSE_STEPS = 8  # pocos escalones: cada cambio es un envío a GG


class BatteryConfig(ModuleConfig):
    enabled: bool = True
    priority: int = priority_field(30)
    high_color: HexColor = Field(default=(0, 200, 60), title="Alta")
    medium_color: HexColor = Field(default=(255, 200, 0), title="Media")
    low_color: HexColor = Field(default=(255, 0, 0), title="Baja")
    charging_color: HexColor = Field(default=(0, 120, 255), title="Enchufado")
    background: HexColor = Field(default=(12, 12, 12), title="Fondo")
    high_from: int = Field(
        default=60, ge=0, le=100, title="Alta desde", json_schema_extra={"unit": "%"}
    )
    medium_from: int = Field(
        default=30, ge=0, le=100, title="Media desde", json_schema_extra={"unit": "%"}
    )
    alerts: bool = Field(
        default=True,
        title="Avisos",
        description="Destello al quedar poca batería o al llegar a la carga recomendada.",
    )
    low_alert: int = Field(
        default=20, ge=1, le=100, title="Avisar al bajar a", json_schema_extra={"unit": "%"}
    )
    critical_alert: int = Field(
        default=10,
        ge=1,
        le=100,
        title="Último aviso al bajar a",
        description="El destello dura el doble.",
        json_schema_extra={"unit": "%"},
    )
    charged_alert: int = Field(
        default=80,
        ge=1,
        le=100,
        title="Avisar al cargar hasta",
        description="Para desenchufar a tiempo y cuidar la batería.",
        json_schema_extra={"unit": "%"},
    )
    poll_s: float = Field(
        default=10.0,
        ge=1,
        le=600,
        title="Consultar cada",
        json_schema_extra={"unit": "s"},
    )


class BatteryModule(Module[BatteryConfig]):
    id: ClassVar[str] = "battery"
    name: ClassVar[str] = "Batería"
    version: ClassVar[str] = "1.2.0"
    Config: ClassVar[type[ModuleConfig]] = BatteryConfig
    description = "Enseña la carga en el teclado numérico: con un 70 % se encienden del 0 al 7."
    zone = NUMPAD_DIGITS

    async def start(self) -> None:
        self._status: BatteryStatus | None = None
        self._next_poll = self.ctx.clock()
        self._alerted: set[int] = set()  # avisos ya dados desde el último cambio de cargador

    def summary(self) -> str:
        if self._status is None:
            return "Sin batería"
        state = "cargando" if self._status.charging else "enchufado"
        return f"{self._status.percent} %" + (f", {state}" if self._status.plugged else "")

    def tick(self, now: float) -> None:
        if now >= self._next_poll:
            previous, self._status = self._status, self.ctx.system.battery()
            if previous is not None and self._status is not None:
                self._alert(previous, self._status)
            self._next_poll = now + self.config.poll_s
        layer = self.ctx.layer
        status = self._status
        if status is None:
            layer.clear()
            return
        color = self._color(status)
        top = min(9, status.percent // 10)
        layer.fill(NUMPAD_DIGITS[: top + 1], color)
        layer.fill(NUMPAD_DIGITS[top + 1 :], self.config.background)
        if status.charging and status.percent < 100:
            # Late la siguiente cifra que se encenderá; desde el 90 %, el propio 9.
            filling = NUMPAD_DIGITS[min(9, top + 1)]
            phase = math.floor(now / PULSE_PERIOD_S * PULSE_STEPS) / PULSE_STEPS
            layer.set(filling, scale(color, 0.55 + 0.45 * math.cos(2 * math.pi * phase)))

    def _alert(self, before: BatteryStatus, status: BatteryStatus) -> None:
        """Destella al cruzar un límite, una vez por cada vez que se enchufa o desenchufa."""
        if before.plugged != status.plugged:
            self._alerted.clear()
        config = self.config
        if status.plugged:
            crossed = {n for n in (config.charged_alert,) if before.percent < n <= status.percent}
        else:
            limits = (config.low_alert, config.critical_alert)
            crossed = {n for n in limits if status.percent <= n < before.percent}
        new = crossed - self._alerted
        self._alerted |= crossed
        if not new or not config.alerts:
            return
        if status.plugged:
            self.ctx.layer.flash(config.high_color, 1.0)
        else:
            critical = config.critical_alert in new
            self.ctx.layer.flash(config.low_color, 2.0 if critical else 1.0)

    def _color(self, status: BatteryStatus) -> Color:
        if status.plugged:
            return self.config.charging_color
        if status.percent >= self.config.high_from:
            return self.config.high_color
        if status.percent >= self.config.medium_from:
            return self.config.medium_color
        return self.config.low_color
