import asyncio
from typing import Any, ClassVar

from helpers import Harness
from keylume.core.registry import ModuleState
from keylume.sdk import Event, KeyId, Module, ModuleConfig

RED, BLUE = (255, 0, 0), (0, 0, 255)


class PaintConfig(ModuleConfig):
    enabled: bool = True
    boom: str = ""


class Painter(Module[PaintConfig]):
    id: ClassVar[str] = "painter"
    name: ClassVar[str] = "Painter"
    version: ClassVar[str] = "1"
    Config: ClassVar[type[ModuleConfig]] = PaintConfig
    color = RED
    stops: ClassVar[list[str]] = []

    def _maybe_fail(self, where: str) -> None:
        if self.config.boom == where:
            raise RuntimeError(where)

    async def start(self) -> None:
        self.ctx.events.subscribe("hit", lambda event: self._maybe_fail("event"))
        self.ctx.hotkeys.register("go", "ctrl+alt+x", lambda: self._maybe_fail("hotkey"))
        self._maybe_fail("start")

    async def stop(self) -> None:
        self.stops.append(self.id)
        self._maybe_fail("stop")

    def tick(self, now: float) -> None:
        self._maybe_fail("tick")
        self.ctx.layer.set(KeyId.A, self.color)


class Other(Painter):
    id: ClassVar[str] = "other"
    color = BLUE


def states(h: Harness) -> dict[str, ModuleState]:
    return {m.id: m.state for m in h.registry.infos()}


def apply(h: Harness, **modules: dict[str, Any]) -> list[str]:
    return asyncio.run(h.registry.apply_config(modules))


def test_priorities_and_hot_changes() -> None:
    h = Harness(Painter, Other)
    assert apply(h, painter={"priority": 90}, other={"priority": 10}) == []
    assert h.color(h.step(), KeyId.A) == RED
    apply(h, painter={"priority": 5}, other={"priority": 10})
    assert h.color(h.step(), KeyId.A) == BLUE
    asyncio.run(h.registry.set_enabled("other", False))
    assert h.color(h.step(), KeyId.A) == RED
    asyncio.run(h.registry.set_enabled("painter", False))
    assert h.step().is_empty
    assert h.hotkeys.active == {}


def test_failures_are_isolated() -> None:
    for where in ("start", "tick", "event", "hotkey"):
        h = Harness(Painter, Other)
        apply(h, painter={"priority": 90, "boom": where}, other={"priority": 10})
        h.step()
        h.bus.publish(Event("hit"))
        if "painter.go" in h.hotkeys.active:
            h.hotkeys.press("painter.go")
        assert states(h) == {"painter": ModuleState.FAILED, "other": ModuleState.RUNNING}, where
        assert h.color(h.step(), KeyId.A) == BLUE, where
        assert list(h.hotkeys.active) == ["other.go"], where


def test_failed_module_can_be_restarted() -> None:
    h = Harness(Painter)
    apply(h, painter={"boom": "tick"})
    h.step()
    Painter.stops.clear()
    apply(h, painter={})
    assert Painter.stops == ["painter"]
    assert states(h) == {"painter": ModuleState.RUNNING}


def test_error_on_stop_does_not_propagate() -> None:
    h = Harness(Painter)
    apply(h, painter={"boom": "stop"})
    asyncio.run(h.registry.stop_all())
    assert states(h) == {"painter": ModuleState.STOPPED}


def test_invalid_sections_are_reported_and_keep_the_previous_config() -> None:
    h = Harness(Painter, Other)
    apply(h, painter={"priority": 5}, other={"priority": 10})
    problems = apply(h, painter={"priority": 500}, other={"priority": 10}, ghost={})
    assert problems[0] == "módulo desconocido: ghost"
    assert problems[1].startswith("painter.priority: ")
    assert h.color(h.step(), KeyId.A) == BLUE


def test_late_hotkey_after_stop_is_ignored() -> None:
    h = Harness(Painter)
    apply(h, painter={"boom": "hotkey"})
    callback = h.hotkeys.active["painter.go"][1]
    asyncio.run(h.registry.set_enabled("painter", False))
    callback()
    assert states(h) == {"painter": ModuleState.STOPPED}
