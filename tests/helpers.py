"""Dobles de prueba compartidos: reloj, backend, atajos, sistema y un GG falso."""

import json
import logging
import threading
from collections.abc import Callable
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

from keylume.backends.base import BackendError
from keylume.core.compositor import Compositor
from keylume.core.events import Bus
from keylume.core.frame import GRID, Frame
from keylume.core.keymap import KeyMap
from keylume.core.registry import Registry
from keylume.sdk import BatteryStatus, HotkeyError, KeyId, LockKey


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeBackend:
    name = "falso"
    grid = GRID

    def __init__(self) -> None:
        self.available = True
        self.broken = False
        self.calls: list[str] = []
        self.frames: list[Frame] = []

    def is_available(self) -> bool:
        return self.available

    def _call(self, name: str) -> None:
        self.calls.append(name)
        if self.broken:
            raise BackendError("roto")

    async def connect(self) -> None:
        self._call("connect")

    async def push(self, frame: Frame) -> None:
        self._call("push")
        self.frames.append(frame)

    async def heartbeat(self) -> None:
        self._call("heartbeat")

    async def close(self) -> None:
        self.calls.append("close")


class FakeHotkeys:
    def __init__(self) -> None:
        self.active: dict[str, tuple[str, Callable[[], None]]] = {}
        self.busy: set[str] = set()

    def register(self, name: str, combo: str, callback: Callable[[], None]) -> None:
        if combo in self.busy:
            raise HotkeyError("ocupado")
        self.active[name] = (combo, callback)

    def unregister(self, name: str) -> None:
        self.active.pop(name, None)

    def press(self, name: str) -> None:
        self.active[name][1]()


class FakeSystem:
    def __init__(self) -> None:
        self.status: BatteryStatus | None = None
        self.idle = 0.0
        self.locks: set[LockKey] = set()
        self.time = datetime(2026, 1, 15, 12, 0)

    def battery(self) -> BatteryStatus | None:
        return self.status

    def idle_s(self) -> float:
        return self.idle

    def lock_on(self, key: LockKey) -> bool:
        return key in self.locks

    def now(self) -> datetime:
        return self.time


class Harness:
    """Registro real con todo lo demás falso."""

    def __init__(self, *modules: Any, state_dir: Path | None = None) -> None:
        self.clock = FakeClock()
        self.hotkeys = FakeHotkeys()
        self.system = FakeSystem()
        self.bus = Bus()
        self.keymap = KeyMap.default()
        self.compositor = Compositor(self.keymap)
        self.registry = Registry(
            modules,
            self.compositor,
            self.bus,
            self.hotkeys,
            self.system,
            self.clock,
            state_dir=state_dir,
        )

    def step(self, seconds: float = 0.0) -> Frame:
        self.clock.advance(seconds)
        self.registry.tick(self.clock())
        return self.compositor.compose(self.clock())

    def color(self, frame: Frame, key: KeyId) -> tuple[int, int, int] | None:
        if frame.pixels is None:
            return None
        x, y = self.keymap.cells(key)[0]
        return frame.pixels[y * GRID[0] + x]


class FakeGameSense:
    """Servidor HTTP que graba las peticiones como si fuera SteelSeries GG."""

    def __init__(self) -> None:
        self.requests: list[tuple[str, dict[str, Any]]] = []
        self.status = 200
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers["Content-Length"]))
                outer.requests.append((self.path, json.loads(body)))
                self.send_response(outer.status)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, format: str, *args: Any) -> None:
                logging.getLogger("gg").debug(format, *args)

        self._server = HTTPServer(("127.0.0.1", 0), Handler)
        self.address = f"127.0.0.1:{self._server.server_port}"
        threading.Thread(target=self._server.serve_forever, args=(0.01,), daemon=True).start()

    def paths(self) -> list[str]:
        return [path for path, _ in self.requests]

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
