import asyncio

from helpers import FakeBackend, FakeClock
from keylume.core.compositor import Compositor
from keylume.core.keymap import KeyMap
from keylume.core.renderer import Renderer
from keylume.sdk import KeyId, Layer

RED = (255, 0, 0)


class Setup:
    def __init__(self, clock: FakeClock) -> None:
        self.clock = clock
        self.backend = FakeBackend()
        self.layer = Layer(clock)
        self.connections: list[bool] = []
        compositor = Compositor(KeyMap.default())
        compositor.add("x", self.layer, 1)
        self.renderer = Renderer(
            self.backend,
            compositor,
            lambda now: None,
            clock,
            heartbeat_s=10,
            on_connection=self.connections.append,
        )

    def steps(self, count: int, every: float = 1.0) -> list[str]:
        """Ejecuta varias vueltas y devuelve las llamadas nuevas al backend."""
        before = len(self.backend.calls)

        async def run() -> None:
            for _ in range(count):
                await self.renderer.step()
                self.clock.advance(every)

        asyncio.run(run())
        return self.backend.calls[before:]


def test_sends_only_changes_and_heartbeats(clock: FakeClock) -> None:
    s = Setup(clock)
    assert s.steps(30) == ["connect"]  # sin nada pintado no se toca el teclado
    s.layer.set(KeyId.A, RED)
    assert s.steps(10) == ["push"]
    assert s.steps(1) == ["heartbeat"]
    s.layer.clear()
    assert s.steps(30) == ["push"]
    assert s.backend.frames[-1].is_empty


def test_pause_gives_the_keyboard_back(clock: FakeClock) -> None:
    s = Setup(clock)
    s.layer.set(KeyId.A, RED)
    s.steps(1)
    s.renderer.paused = True
    s.steps(1)
    assert s.backend.frames[-1].is_empty
    s.renderer.paused = False
    s.steps(1)
    assert not s.backend.frames[-1].is_empty


def test_retries_with_backoff(clock: FakeClock) -> None:
    s = Setup(clock)
    s.backend.broken = True
    assert s.steps(600) == ["connect"] * 15  # a los 0, 1, 3, 7, 15, 31 y 63 s, y luego cada 60 s
    s.backend.broken = False
    s.layer.set(KeyId.A, RED)
    assert s.steps(61)[:2] == ["connect", "push"]
    assert s.connections == [True]


def test_reconnects_and_repaints_after_losing_the_server(clock: FakeClock) -> None:
    s = Setup(clock)
    s.layer.set(KeyId.A, RED)
    s.steps(1)
    s.backend.broken = True
    s.layer.set(KeyId.B, RED)
    s.steps(1)
    s.backend.broken = False
    assert s.steps(3) == ["connect", "push"]
    assert s.connections == [True, False, True]


def test_backoff_grows_if_connect_works_but_push_fails(clock: FakeClock) -> None:
    s = Setup(clock)
    s.layer.set(KeyId.A, RED)

    async def failing_push(frame: object) -> None:
        s.backend.broken = True
        try:
            s.backend._call("push")
        finally:
            s.backend.broken = False

    s.backend.push = failing_push  # type: ignore[method-assign, assignment]
    assert s.steps(60).count("connect") == 6


def test_repaints_after_suspend(clock: FakeClock) -> None:
    s = Setup(clock)
    s.layer.set(KeyId.A, RED)
    s.steps(1)
    clock.advance(3600)
    assert s.steps(1) == ["push"]


def test_unavailable_backend_is_not_contacted(clock: FakeClock) -> None:
    s = Setup(clock)
    s.backend.available = False
    assert s.steps(10) == []
