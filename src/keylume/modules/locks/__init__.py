"""Bloq Mayús y Bloq Num: su tecla se ilumina mientras están activos."""

from typing import ClassVar

from pydantic import Field

from keylume.sdk import HexColor, KeyId, LockKey, Module, ModuleConfig, priority_field


class LocksConfig(ModuleConfig):
    enabled: bool = True
    priority: int = priority_field(60)
    caps: bool = Field(default=True, title="Bloq Mayús")
    num: bool = Field(default=True, title="Bloq Num")
    caps_color: HexColor = Field(default=(255, 255, 255), title="Bloq Mayús")
    num_color: HexColor = Field(default=(255, 255, 255), title="Bloq Num")


class LocksModule(Module[LocksConfig]):
    id: ClassVar[str] = "locks"
    name: ClassVar[str] = "Bloqueos"
    version: ClassVar[str] = "1.0.0"
    Config: ClassVar[type[ModuleConfig]] = LocksConfig
    description = "Ilumina Bloq Mayús y Bloq Num mientras están activos."
    zone = (KeyId.CAPS_LOCK, KeyId.NUM_LOCK)

    def summary(self) -> str:
        names = [
            name
            for name, watched, key in (
                ("Mayúsculas", self.config.caps, LockKey.CAPS),
                ("Números", self.config.num, LockKey.NUM),
            )
            if watched and self.ctx.system.lock_on(key)
        ]
        return " y ".join(names) or "Ninguno activo"

    def tick(self, now: float) -> None:
        self.ctx.layer.clear()
        if self.config.caps and self.ctx.system.lock_on(LockKey.CAPS):
            self.ctx.layer.set(KeyId.CAPS_LOCK, self.config.caps_color)
        if self.config.num and self.ctx.system.lock_on(LockKey.NUM):
            self.ctx.layer.set(KeyId.NUM_LOCK, self.config.num_color)
