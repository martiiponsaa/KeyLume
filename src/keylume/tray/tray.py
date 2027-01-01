"""Menú de la bandeja. Corre en su propio hilo y delega todo en el bucle de la app."""

import asyncio
import logging
import os
import threading
from collections.abc import Callable, Coroutine, Iterator
from pathlib import Path
from typing import Any

import pystray

from keylume.api.server import Controller
from keylume.platform import autostart
from keylume.tray.icon import draw_icon

log = logging.getLogger(__name__)


class Tray:
    def __init__(
        self,
        controller: Controller,
        loop: asyncio.AbstractEventLoop,
        config_dir: Path,
        on_open: Callable[[], None],
        on_quit: Callable[[], None],
    ) -> None:
        self._controller = controller
        self._loop = loop
        self._config_dir = config_dir
        self._on_open = on_open
        self._on_quit = on_quit
        self._ready = threading.Event()
        self._connected = False
        self._icon = pystray.Icon(
            "KeyLume", draw_icon(False), "KeyLume", pystray.Menu(self._menu_items)
        )

    async def start(self) -> None:
        self._icon.run_detached(self._setup)
        if not await asyncio.to_thread(self._ready.wait, 10):
            log.warning("La bandeja del sistema no responde")

    def stop(self) -> None:
        self._icon.stop()

    def refresh(self) -> None:
        """Vuelve a dibujar icono y menú con el estado actual."""
        if not self._ready.is_set():
            return
        connected = self._controller.status()["backend"]["connected"]
        if connected != self._connected:
            self._connected = connected
            self._icon.icon = draw_icon(connected)
            self._icon.title = "KeyLume" if connected else "KeyLume — sin conexión"
        self._icon.update_menu()

    def notify(self, message: str) -> None:
        if self._ready.is_set():
            self._icon.notify(message[:250], "KeyLume")

    def _setup(self, icon: Any) -> None:
        icon.visible = True
        self._ready.set()

    def _menu_items(self) -> Iterator[Any]:
        status = self._controller.status()
        backend = status["backend"]
        # La opción por defecto es la que se ejecuta con un clic izquierdo en el icono.
        yield pystray.MenuItem("Abrir KeyLume", lambda icon, item: self._on_open(), default=True)
        state = "conectado" if backend["connected"] else "sin conexión"
        yield pystray.MenuItem(f"{backend['name']}: {state}", None, enabled=False)
        yield pystray.Menu.SEPARATOR
        for module in status["modules"]:
            failed = " (ha fallado)" if module["state"] == "failed" else ""
            yield self._toggle(
                module["name"] + failed,
                module["state"] == "running",
                self._module_switch(module["id"]),
            )
        yield pystray.Menu.SEPARATOR
        paused = bool(status["paused"])
        yield self._toggle(
            "Pausar todo", paused, lambda: self._call(self._controller.set_paused, not paused)
        )
        yield self._action("Recargar configuración", lambda: self._run(self._controller.reload()))
        yield self._action(
            "Abrir carpeta de configuración",
            lambda: os.startfile(self._config_dir),  # noqa: S606
        )
        if autostart.is_supported():
            enabled = autostart.is_enabled()
            yield self._toggle("Iniciar con Windows", enabled, self._autostart_switch(not enabled))
        yield pystray.Menu.SEPARATOR
        yield self._action("Salir", lambda: self._call(self._on_quit))

    def _module_switch(self, module_id: str) -> Callable[[], None]:
        def switch() -> None:
            enable = not self._controller.is_running(module_id)
            self._run(self._controller.set_module_enabled(module_id, enable))

        return switch

    def _autostart_switch(self, enable: bool) -> Callable[[], None]:
        def switch() -> None:
            autostart.set_enabled(enable)
            self._icon.update_menu()

        return switch

    @staticmethod
    def _action(text: str, action: Callable[[], object]) -> Any:
        return pystray.MenuItem(text, lambda icon, item: action())

    @staticmethod
    def _toggle(text: str, checked: bool, action: Callable[[], object]) -> Any:
        return pystray.MenuItem(text, lambda icon, item: action(), checked=lambda item: checked)

    def _call(self, function: Callable[..., None], *args: Any) -> None:
        self._loop.call_soon_threadsafe(function, *args)

    def _run(self, coroutine: Coroutine[Any, Any, Any]) -> None:
        asyncio.run_coroutine_threadsafe(coroutine, self._loop)
