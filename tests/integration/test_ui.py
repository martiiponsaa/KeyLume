"""Puente de la ventana contra la app real, sin abrir WebView2."""

import asyncio
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from helpers import FakeBackend, FakeSystem
from keylume.app import App
from keylume.config import AppPaths, ConfigStore
from keylume.core.keymap import KeyMap
from keylume.modules import BUILTIN_MODULES
from keylume.sdk import KeyId
from keylume.ui.bridge import Bridge
from keylume.ui.forms import describe
from keylume.ui.window import load_page


@pytest.fixture
def paths(tmp_path: Path) -> AppPaths:
    return AppPaths(tmp_path / "roaming", tmp_path / "local")


@pytest.fixture
def bridge(paths: AppPaths) -> Iterator[Bridge]:
    apps: list[App] = []
    created = threading.Event()

    async def core() -> None:
        apps.append(App(paths, tray=False, backend_instance=FakeBackend(), system=FakeSystem()))
        created.set()
        await apps[0].run()

    thread = threading.Thread(target=lambda: asyncio.run(core()))
    thread.start()
    assert created.wait(10) and apps[0].ready.wait(10)
    yield Bridge(apps[0], paths)
    apps[0].loop.call_soon_threadsafe(apps[0].quit)
    thread.join(10)
    assert not thread.is_alive()


def saved(paths: AppPaths, module: str) -> dict[str, object]:
    return ConfigStore(paths.config, {}).load().modules[module]


def wait_color(bridge: Bridge, key: str, color: str) -> None:
    """Los módulos pintan en la siguiente vuelta del render, no al momento."""
    deadline = time.monotonic() + 5
    while bridge.state()["colors"].get(key) != color:
        assert time.monotonic() < deadline, bridge.state()["colors"].get(key)
        time.sleep(0.02)


def test_page_is_self_contained() -> None:
    # El espacio de nombres de SVG es un identificador: no se descarga nada.
    page = load_page().replace("http://www.w3.org/2000/svg", "")
    assert "/*STYLE*/" not in page and "/*SCRIPT*/" not in page
    assert "http://" not in page and "https://" not in page


def test_every_visible_setting_has_a_control() -> None:
    for module in BUILTIN_MODULES:
        defaults = module.Config().model_dump(mode="json")
        fields = describe(module.Config)
        # Un campo sin título no aparecería en la ventana.
        assert {f["name"] for f in fields} == set(defaults) - {"enabled"}
        assert all(f["kind"] in ("number", "color", "hotkey", "switch", "time") for f in fields)


def test_bootstrap_and_state(bridge: Bridge) -> None:
    data = bridge.bootstrap()
    assert [m["id"] for m in data["modules"]] == [m.id for m in BUILTIN_MODULES]
    assert [f["name"] for f in data["general"]["fields"]] == ["launch_steelseries", "base_color"]
    bridge.set_enabled("battery", False)
    assert bridge.state()["modules"]["battery"]["state"] == "stopped"
    bridge.act("progress", 0)
    assert bridge.state()["modules"]["progress"]["summary"] == "prueba: 40 %"
    wait_color(bridge, "F5", "#00c8ff")
    wait_color(bridge, "A", "#000000")
    bridge.set_paused(True)
    assert bridge.state()["colors"] == {}


def test_sidebar_state_is_remembered(bridge: Bridge) -> None:
    for collapsed in (True, False):
        bridge.set_sidebar(collapsed)
        assert bridge.bootstrap()["sidebar_collapsed"] is collapsed


def test_changes_are_applied_and_saved(bridge: Bridge, paths: AppPaths) -> None:
    bridge.act("progress", 0)
    assert bridge.update("progress", {"color": "#ff0000"})["values"]["color"] == "#ff0000"
    wait_color(bridge, "F1", "#ff0000")
    assert saved(paths, "progress")["color"] == "#ff0000"
    bridge.update("general", {"base_color": "#010203"})
    wait_color(bridge, "A", "#010203")
    bridge.set_enabled("progress", False)
    assert bridge.reset("progress")["values"]["color"] == "#00c8ff"
    assert saved(paths, "progress")["enabled"] is False  # restaurar no lo reactiva


def test_invalid_changes_explain_the_problem_and_change_nothing(
    bridge: Bridge, paths: AppPaths
) -> None:
    assert bridge.update("battery", {"medium_from": 101}) == {
        "errors": {"medium_from": "El máximo es 100."}
    }
    assert "night_from" in bridge.update("idle", {"night_from": "25:00"})["errors"]
    assert bridge.update("pomodoro", {"work_min": 0})["errors"] == {
        "work_min": "Tiene que ser mayor que 0."
    }
    assert "medium_from" in bridge.update("battery", {"medium_from": None})["errors"]
    assert saved(paths, "battery")["medium_from"] == 30


def test_calibration(bridge: Bridge, paths: AppPaths) -> None:
    bridge.calibration_start()
    assert bridge.calibration_press("Escape")
    assert not bridge.calibration_press("AudioVolumeUp")
    bridge.calibration_pick("FN")
    bridge.calibration_back()
    session = bridge.state()["calibration"]
    assert (session["position"], session["assigned"]) == (1, ["ESC"])
    bridge.calibration_cancel()
    assert bridge.state()["calibration"] is None
    assert not paths.keymap.exists()

    for _ in range(2):
        bridge.calibration_start()
        bridge.calibration_press("KeyQ")
        for _ in range(131):
            bridge.calibration_pick(None)
    state = bridge.state()
    assert state["calibration"] is None and state["calibrated"]
    assert KeyMap.load(paths.keymap).cells(KeyId.Q) == ((0, 0),)
    assert paths.keymap.with_suffix(".anterior.json").exists()
