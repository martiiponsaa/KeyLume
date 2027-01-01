"""Lo que la página puede pedir a la app. Cada método público es visible desde JavaScript.

pywebview llama desde hilos propios: todo se ejecuta en el bucle de la app.
"""

import asyncio
import json
import os
from collections.abc import Callable, Mapping
from importlib.resources import files
from typing import Any

from pydantic import BaseModel, ValidationError

from keylume import __version__
from keylume.app import App
from keylume.calibration import KEY_CODES
from keylume.config import AppPaths, CoreConfig
from keylume.core.keymap import DEFAULT_MODEL
from keylume.platform import autostart
from keylume.platform.legends import local_legends
from keylume.sdk import Event, KeyId
from keylume.ui.forms import describe, explain

_TIMEOUT_S = 15
_GENERAL_FIELDS = ("launch_steelseries", "base_color")


class Bridge:
    # pywebview recorre los atributos públicos: los internos llevan guion bajo.
    def __init__(self, app: App, paths: AppPaths) -> None:
        self._app = app
        self._paths = paths
        self._start_view = ""
        self._sidebar_mark = paths.local / "barra-contraida"

    def _run[T](self, function: Callable[[], T]) -> T:
        async def call() -> T:
            return function()

        return asyncio.run_coroutine_threadsafe(call(), self._app.loop).result(_TIMEOUT_S)

    def open_view(self, view: str) -> None:
        """Pantalla que la página enseñará en su próxima consulta."""
        self._start_view = view

    # --- Lectura ---

    def bootstrap(self) -> dict[str, Any]:
        """Todo lo que no cambia mientras la ventana está abierta, y los ajustes."""
        layout = files("keylume") / "assets" / "layouts" / f"{DEFAULT_MODEL}.json"
        return self._run(
            lambda: {
                "version": __version__,
                "layout": json.loads(layout.read_text(encoding="utf-8")),
                "legends": local_legends(),
                "modules": [self._module(m.id) for m in self._app.registry.infos()],
                "general": {
                    "fields": describe(CoreConfig, _GENERAL_FIELDS),
                    "values": self._app.core_config.model_dump(mode="json"),
                },
                "sidebar_collapsed": self._sidebar_mark.exists(),
                "autostart": autostart.is_enabled() if autostart.is_supported() else None,
            }
        )

    def _module(self, module_id: str) -> dict[str, Any]:
        cls = self._app.registry.module_class(module_id)
        return {
            "id": module_id,
            "name": cls.name,
            "description": cls.description,
            "zone": list(cls.zone),
            "actions": [{"label": a.label, "quick": a.quick} for a in cls.actions],
            "fields": describe(cls.Config),
            "values": self._app.registry.config(module_id).model_dump(mode="json"),
        }

    def state(self) -> dict[str, Any]:
        """Lo que cambia solo. La página lo consulta varias veces por segundo."""
        return self._run(self._state)

    def _state(self) -> dict[str, Any]:
        status = self._app.status()
        session = self._app.calibration
        start_view, self._start_view = self._start_view, ""
        return {
            "view": start_view,
            "connected": status["backend"]["connected"],
            "backend": status["backend"]["name"],
            "paused": status["paused"],
            "calibrated": self._app.keymap.calibrated,
            "colors": self._app.key_colors(),
            "modules": {
                m.id: {"state": m.state, "summary": m.summary, "notice": m.notice}
                for m in self._app.registry.infos()
            },
            "calibration": session
            and {
                "position": session.position,
                "total": len(session.cells),
                "assigned": sorted(session.assigned),
            },
        }

    # --- Cambios ---

    def set_enabled(self, module_id: str, enabled: bool) -> None:
        self._wait(self._app.set_module_enabled(module_id, bool(enabled)))

    def update(self, section: str, values: Mapping[str, Any]) -> dict[str, Any]:
        """Guarda ajustes. Devuelve los valores que quedan o los errores por campo."""
        change = (
            self._app.update_core(values)
            if section == "general"
            else self._app.update_module(section, values)
        )
        try:
            config: BaseModel = self._wait(change)
        except ValidationError as exc:
            return {"errors": explain(exc)}
        return {"values": config.model_dump(mode="json")}

    def reset(self, section: str) -> dict[str, Any]:
        """Vuelve a los valores de fábrica, sin tocar si está activado."""
        if section == "general":
            defaults = CoreConfig().model_dump(mode="json", include=set(_GENERAL_FIELDS))
        else:
            config = self._app.registry.module_class(section).Config()
            defaults = config.model_dump(mode="json", exclude={"enabled"})
        return self.update(section, defaults)

    def act(self, module_id: str, index: int) -> None:
        action = self._app.registry.module_class(module_id).actions[index]
        self._run(lambda: self._app.publish(Event(action.topic, action.data)))

    def set_paused(self, paused: bool) -> None:
        self._run(lambda: self._app.set_paused(bool(paused)))

    def set_autostart(self, enabled: bool) -> None:
        if autostart.is_supported():
            autostart.set_enabled(bool(enabled))

    def set_sidebar(self, collapsed: bool) -> None:
        """Recuerda la barra contraída: la página se destruye al cerrar la ventana."""
        if collapsed:
            self._sidebar_mark.touch()
        else:
            self._sidebar_mark.unlink(missing_ok=True)

    def open_config_folder(self) -> None:
        os.startfile(self._paths.roaming)  # noqa: S606

    # --- Calibración ---

    def calibration_start(self) -> None:
        self._run(self._app.start_calibration)

    def calibration_press(self, code: str) -> bool:
        """Pulsación física. Devuelve `False` si la tecla no se reconoce."""
        key = KEY_CODES.get(code)
        if key is None:
            return False
        self._run(lambda: self._app.answer_calibration(key))
        return True

    def calibration_pick(self, key: str | None) -> None:
        """Tecla elegida con el ratón, o `None` si no se enciende ninguna."""
        self._run(lambda: self._app.answer_calibration(KeyId(key) if key else None))

    def calibration_back(self) -> None:
        self._run(self._app.undo_calibration)

    def calibration_cancel(self) -> None:
        self._run(self._app.stop_calibration)

    def _wait(self, coroutine: Any) -> Any:
        return asyncio.run_coroutine_threadsafe(coroutine, self._app.loop).result(_TIMEOUT_S)
