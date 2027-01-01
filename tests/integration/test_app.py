"""La app completa, con un GG falso y el CLI de verdad contra la API local."""

import asyncio
import json
import time
from pathlib import Path

import pytest

from helpers import FakeGameSense, FakeSystem
from keylume.app import App
from keylume.backends.gamesense import GameSenseBackend
from keylume.cli.main import main as cli
from keylume.config import AppPaths
from keylume.core.frame import GRID
from keylume.core.keymap import KeyMap
from keylume.platform.steelseries import GGStatus
from keylume.sdk import FUNCTION_ROW

CYAN = [0, 200, 255]


def lit_function_keys(gamesense: FakeGameSense) -> int:
    frames = [body for path, body in gamesense.requests if path == "/game_event"]
    if not frames:
        return 0
    bitmap = frames[-1]["data"]["frame"]["bitmap"]
    cells = [KeyMap.default().cells(key)[0] for key in FUNCTION_ROW]
    return sum(bitmap[y * GRID[0] + x] == CYAN for x, y in cells)


def test_cli_to_keyboard(
    tmp_path: Path,
    gamesense: FakeGameSense,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("KEYLUME_HOME", str(tmp_path))
    paths = AppPaths.resolve()
    core_props = tmp_path / "coreProps.json"
    core_props.write_text(json.dumps({"address": gamesense.address}))

    async def until(condition: object) -> None:
        deadline = time.monotonic() + 10
        while not condition():  # type: ignore[operator]
            assert time.monotonic() < deadline, "tiempo agotado"
            await asyncio.sleep(0.02)

    async def keylume(*args: str) -> int:
        return await asyncio.to_thread(cli, args)

    async def scenario() -> None:
        app = App(
            paths,
            tray=False,
            backend_instance=GameSenseBackend(core_props),
            launch_gg=lambda: GGStatus.RUNNING,
            system=FakeSystem(),
        )
        running = asyncio.create_task(app.run())
        await until(paths.api_info.exists)
        assert await keylume("progress", "40", "--source", "test") == 0
        await until(lambda: lit_function_keys(gamesense) == 5)

        assert await keylume("status") == 0
        assert await keylume("timer", "10") == 0
        assert await keylume("timer", "--toggle") == 0
        assert app.registry.infos()[3].summary.startswith("En pausa, quedan ")
        assert await keylume("timer", "--cancel") == 0
        assert await keylume("disable", "progress") == 0
        assert "enabled = false" in paths.config.read_text(encoding="utf-8")
        assert await keylume("progress", "50") == 1
        assert await keylume("enable", "progress") == 0
        assert await keylume("enable", "ghost") == 1

        paths.config.write_text("[core]\nfps = 999", encoding="utf-8")
        assert await keylume("reload") == 1
        assert app.is_running("progress")  # se mantiene la configuración anterior

        app.quit()
        await running

    asyncio.run(scenario())
    assert gamesense.paths()[-1] == "/stop_game"
    assert not paths.api_info.exists()
    output = capsys.readouterr()
    assert "SteelSeries GG: conectado" in output.out
    assert "no está activo" in output.err
    assert cli(["status"]) == 1  # con la app cerrada


def test_starts_with_broken_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KEYLUME_HOME", str(tmp_path))
    paths = AppPaths.resolve()
    paths.roaming.mkdir(parents=True)
    paths.config.write_text("roto =")
    paths.keymap.write_text("{")

    def broken_launch() -> GGStatus:
        raise OSError("acceso denegado")

    async def scenario() -> None:
        app = App(
            paths,
            tray=False,
            backend_instance=GameSenseBackend(tmp_path / "no-hay.json"),
            launch_gg=broken_launch,
            system=FakeSystem(),
        )
        running = asyncio.create_task(app.run())
        while not paths.api_info.exists():  # noqa: ASYNC110
            await asyncio.sleep(0.02)
        status = app.status()
        assert not status["backend"]["connected"]
        assert {m["state"] for m in status["modules"]} == {"running"}
        app.quit()
        await running

    asyncio.run(asyncio.wait_for(scenario(), 20))
    assert paths.config.read_text() == "roto ="  # nunca se pisa lo que escribió la persona


@pytest.mark.parametrize("enabled", [True, False])
def test_opens_gg_once_and_connects_when_ready(
    tmp_path: Path, gamesense: FakeGameSense, monkeypatch: pytest.MonkeyPatch, enabled: bool
) -> None:
    monkeypatch.setenv("KEYLUME_HOME", str(tmp_path))
    paths = AppPaths.resolve()
    paths.roaming.mkdir(parents=True)
    paths.config.write_text(f"[core]\nlaunch_steelseries = {str(enabled).lower()}")
    core_props = tmp_path / "coreProps.json"
    launches: list[int] = []

    def launch() -> GGStatus:
        launches.append(1)
        core_props.write_text(json.dumps({"address": gamesense.address}))
        return GGStatus.LAUNCHED

    async def scenario() -> None:
        backend = GameSenseBackend(core_props)
        app = App(paths, tray=False, backend_instance=backend, launch_gg=launch)
        running = asyncio.create_task(app.run())
        while not paths.api_info.exists():  # noqa: ASYNC110
            await asyncio.sleep(0.02)
        await asyncio.sleep(0.2)
        assert app.status()["backend"]["connected"] is enabled
        app.quit()
        await running

    asyncio.run(asyncio.wait_for(scenario(), 20))
    assert len(launches) == enabled
