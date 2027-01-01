"""Arranque y cableado: une configuración, módulos, render, API y bandeja."""

import asyncio
import contextlib
import logging
import shutil
import threading
import time
from collections.abc import Callable, Mapping
from typing import Any

from keylume import __version__
from keylume.api.server import ApiServer
from keylume.backends.base import Backend
from keylume.backends.gamesense import GameSenseBackend
from keylume.calibration import CalibrationSession
from keylume.config import AppConfig, AppPaths, BackendName, ConfigError, ConfigStore, CoreConfig
from keylume.core.compositor import Compositor
from keylume.core.events import Bus
from keylume.core.frame import GRID
from keylume.core.keymap import KeyMap, KeyMapError
from keylume.core.registry import Registry
from keylume.core.renderer import Renderer
from keylume.modules import BUILTIN_MODULES
from keylume.platform.hotkeys import WindowsHotkeys
from keylume.platform.steelseries import GGStatus, ensure_running
from keylume.platform.system import WindowsSystemInfo
from keylume.sdk import Event, KeyId, ModuleConfig, SystemInfo, to_hex
from keylume.tray.tray import Tray

log = logging.getLogger(__name__)


class App:
    """Implementa `Controller`: todo lo que pueden pedir la API y la bandeja."""

    def __init__(
        self,
        paths: AppPaths,
        backend: BackendName | None = None,
        tray: bool = True,
        backend_instance: Backend | None = None,
        launch_gg: Callable[[], GGStatus] = ensure_running,
        on_open: Callable[[], None] = lambda: None,
        system: SystemInfo | None = None,
    ) -> None:
        self._paths = paths
        self._backend_name = backend
        self._backend_instance = backend_instance
        self._launch_gg = launch_gg
        self._on_open = on_open
        self._system = system or WindowsSystemInfo()
        self.calibration: CalibrationSession | None = None
        self.ready = threading.Event()
        self._use_tray = tray
        self._tray: Tray | None = None
        self._stop = asyncio.Event()
        self._changing = asyncio.Lock()  # recargas y cambios de módulo, de uno en uno
        self._store = ConfigStore(
            paths.config, {m.id: m.Config().model_dump(mode="json") for m in BUILTIN_MODULES}
        )

    async def run(self) -> None:
        log.info("KeyLume %s", __version__)
        self.loop = loop = asyncio.get_running_loop()
        problems: list[str] = []
        self._config = config = self._load_config(problems)
        logging.getLogger().setLevel(config.core.log_level)

        compositor = Compositor(self._load_keymap(problems), config.core.base_color)
        self._bus = Bus()
        hotkeys = WindowsHotkeys(loop.call_soon_threadsafe)
        self._registry = Registry(
            BUILTIN_MODULES,
            compositor,
            self._bus,
            hotkeys,
            self._system,
            time.monotonic,
            on_change=self._refresh_tray,
            state_dir=self._paths.module_state,
        )
        self._renderer = Renderer(
            self._create_backend(compositor.keymap, loop),
            compositor,
            self._registry.tick,
            time.monotonic,
            fps=config.core.fps,
            heartbeat_s=config.core.heartbeat_s,
            on_connection=lambda connected: self._refresh_tray(),
        )
        render: asyncio.Task[None] | None = None
        api: ApiServer | None = None
        api_task: asyncio.Task[None] | None = None
        try:
            if self._use_tray:
                self._tray = Tray(self, loop, self._paths.roaming, self._on_open, self.quit)
                await self._tray.start()
            if isinstance(self._renderer.backend, GameSenseBackend):
                await self._ensure_gg(problems)
            problems += await self._registry.apply_config(config.modules)
            if config.api.enabled:
                try:
                    api = ApiServer(self, self._paths.api_info, config.api.port)
                    api_task = asyncio.create_task(api.run())
                except OSError as exc:
                    problems.append(f"la API local no está disponible: {exc}")
            self._report(problems)
            render = asyncio.create_task(self._renderer.run())
            stop = asyncio.create_task(self._stop.wait())
            self.ready.set()
            await asyncio.wait({render, stop}, return_when=asyncio.FIRST_COMPLETED)
            stop.cancel()
            if render.done():
                await render  # solo termina por sí mismo si ha fallado: que se vea el error
        finally:
            self.ready.set()  # nadie debe quedarse esperando a un arranque fallido
            if api is not None and api_task is not None:
                api.stop()
                await asyncio.gather(api_task, return_exceptions=True)
            if render is not None:
                render.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await render
            await self._registry.stop_all()
            hotkeys.close()
            if self._tray is not None:
                self._tray.stop()
                self._tray = None
            log.info("KeyLume cerrado")

    # --- Controller ---------------------------------------------------------

    def status(self) -> dict[str, Any]:
        return {
            "version": __version__,
            "paused": self._renderer.paused,
            "backend": {
                "name": self._renderer.backend.name,
                "connected": self._renderer.connected,
            },
            "keymap_calibrated": self._renderer.compositor.keymap.calibrated,
            "modules": [
                {"id": m.id, "name": m.name, "version": m.version, "state": m.state.value}
                for m in self._registry.infos()
            ],
        }

    def has_module(self, module_id: str) -> bool:
        return module_id in self._registry

    def is_running(self, module_id: str) -> bool:
        return self._registry.is_running(module_id)

    def publish(self, event: Event) -> None:
        self._bus.publish(event)

    async def set_module_enabled(self, module_id: str, enabled: bool) -> None:
        async with self._changing:
            await self._registry.set_enabled(module_id, enabled)
            self._save(("modules", module_id), {"enabled": enabled})

    def set_paused(self, paused: bool) -> None:
        self._renderer.paused = paused
        self._refresh_tray()

    async def reload(self) -> list[str]:
        """Aplica `config.toml` en caliente. Si no es válido, no cambia nada."""
        async with self._changing:
            try:
                config = self._store.load()
            except ConfigError as exc:
                problems = [f"configuración no válida, se mantiene la anterior: {exc}"]
            else:
                problems = await self._registry.apply_config(config.modules)
                self._renderer.fps = config.core.fps
                self._renderer.heartbeat_s = config.core.heartbeat_s
                self._renderer.compositor.base_color = config.core.base_color
                logging.getLogger().setLevel(config.core.log_level)
                before = (self._config.core.backend, self._config.api)
                if (config.core.backend, config.api) != before:
                    problems.append("los cambios en core.backend y api se aplican al reiniciar")
                self._config = config.model_copy(update={"api": self._config.api, "modules": {}})
                log.info("Configuración recargada")
            self._report(problems)
            return problems

    # --- Ventana ------------------------------------------------------------

    @property
    def keymap(self) -> KeyMap:
        return self._renderer.compositor.keymap

    @property
    def registry(self) -> Registry:
        return self._registry

    @property
    def core_config(self) -> CoreConfig:
        return self._config.core

    def key_colors(self) -> dict[KeyId, str]:
        """Color de cada tecla ahora mismo. Vacío si manda el perfil de GG."""
        pixels = self._renderer.current_frame(time.monotonic()).pixels
        if pixels is None:
            return {}
        return {
            key: to_hex(pixels[y * GRID[0] + x])
            for key in self.keymap.keys()  # noqa: SIM118
            for x, y in self.keymap.cells(key)[:1]
        }

    async def update_module(self, module_id: str, values: Mapping[str, Any]) -> ModuleConfig:
        """Aplica y guarda ajustes de un módulo. Lanza `ValidationError` sin cambiar nada."""
        async with self._changing:
            current = self._registry.config(module_id).model_dump(mode="json")
            config = self._registry.module_class(module_id).Config.model_validate(
                {**current, **values}
            )
            await self._registry.set_config(module_id, config)
            self._save(("modules", module_id), config.model_dump(mode="json", include=set(values)))
            return config

    async def update_core(self, values: Mapping[str, Any]) -> CoreConfig:
        async with self._changing:
            core = CoreConfig.model_validate(
                {**self._config.core.model_dump(mode="json"), **values}
            )
            self._config = self._config.model_copy(update={"core": core})
            self._renderer.compositor.base_color = core.base_color
            self._save(("core",), core.model_dump(mode="json", include=set(values)))
            return core

    def start_calibration(self) -> None:
        self.calibration = CalibrationSession()
        self._renderer.override = self.calibration.frame()

    def answer_calibration(self, key: KeyId | None) -> None:
        if self.calibration is not None:
            self.calibration.answer(key)
            self._continue_calibration()

    def undo_calibration(self) -> None:
        if self.calibration is not None:
            self.calibration.back()
            self._continue_calibration()

    def stop_calibration(self) -> None:
        """Abandona sin guardar: sigue valiendo la calibración anterior."""
        self.calibration = None
        self._renderer.override = None

    def _continue_calibration(self) -> None:
        session = self.calibration
        if session is None:
            return
        if not session.finished:
            self._renderer.override = session.frame()
            return
        keymap = session.to_keymap()
        self.stop_calibration()
        self._renderer.compositor.keymap = keymap
        try:
            if self._paths.keymap.exists():
                shutil.copy2(self._paths.keymap, self._paths.keymap.with_suffix(".anterior.json"))
            keymap.save(self._paths.keymap)
        except OSError as exc:
            self._report([f"la calibración no se ha podido guardar: {exc}"])

    def _save(self, section: tuple[str, ...], values: Mapping[str, Any]) -> None:
        try:
            self._store.update(section, values)
        except ConfigError as exc:
            self._report([f"el cambio no se ha guardado: {exc}"])

    def notify(self, message: str) -> None:
        if self._tray is not None:
            self._tray.notify(message)

    # --- Interno ------------------------------------------------------------

    def quit(self) -> None:
        self._stop.set()

    async def _ensure_gg(self, problems: list[str]) -> None:
        """Solo al arrancar: si después la persona cierra GG, se respeta."""
        if not self._config.core.launch_steelseries:
            return
        try:
            status = await asyncio.to_thread(self._launch_gg)
        except OSError as exc:
            problems.append(f"no se puede abrir SteelSeries GG: {exc}")
            return
        if status is GGStatus.LAUNCHED:
            log.info("SteelSeries GG estaba cerrado: se abre en segundo plano")
        elif status is GGStatus.NOT_INSTALLED:
            problems.append("SteelSeries GG no está instalado: sin él no se puede usar el teclado")

    def _load_config(self, problems: list[str]) -> AppConfig:
        try:
            self._store.ensure_exists()
            return self._store.load()
        except ConfigError as exc:
            problems.append(f"se usa la configuración por defecto: {exc}")
            return AppConfig()

    def _load_keymap(self, problems: list[str]) -> KeyMap:
        if self._paths.keymap.exists():
            try:
                return KeyMap.load(self._paths.keymap)
            except KeyMapError as exc:
                problems.append(f"se usa el mapa de teclas por defecto: {exc}")
        return KeyMap.default()

    def _create_backend(self, keymap: KeyMap, loop: asyncio.AbstractEventLoop) -> Backend:
        if self._backend_instance is not None:
            return self._backend_instance
        if (self._backend_name or self._config.core.backend) == "gamesense":
            return GameSenseBackend()
        # Import tardío: la app normal no necesita cargar tkinter.
        from keylume.backends.simulator import SimulatorBackend

        def window_closed() -> None:
            loop.call_soon_threadsafe(self.quit)

        return SimulatorBackend(keymap, window_closed)

    def _refresh_tray(self) -> None:
        if self._tray is not None:
            self._tray.refresh()

    def _report(self, problems: list[str]) -> None:
        for problem in problems:
            log.warning("%s", problem)
        if problems and self._tray is not None:
            self._tray.notify("\n".join(problems))
