import subprocess
import threading
import uuid
from pathlib import Path

import pytest

from keylume.platform import steelseries
from keylume.platform.battery import interpret
from keylume.platform.hotkeys import WindowsHotkeys, parse_combo
from keylume.platform.instance import SingleInstance
from keylume.platform.private_file import write_private
from keylume.platform.show_signal import ShowListener, request_show
from keylume.platform.system import WindowsSystemInfo
from keylume.sdk import BatteryStatus, HotkeyError, LockKey


def test_battery_interpretation() -> None:
    assert interpret(1, 8, 50) == BatteryStatus(50, charging=True, plugged=True)
    assert interpret(0, 1, 90) == BatteryStatus(90, charging=False, plugged=False)
    assert interpret(1, 128, 255) is None
    assert interpret(1, 255, 255) is None


def test_system_info_answers() -> None:
    system = WindowsSystemInfo()
    system.battery()  # no falla con ni sin batería
    assert 0 <= system.idle_s() < 40 * 86400
    assert all(isinstance(system.lock_on(key), bool) for key in LockKey)


def test_parse_combo() -> None:
    assert parse_combo("Ctrl + Alt+P") == (0x3, ord("P"))
    assert parse_combo("win+f12") == (0x8, 0x7B)
    for bad in ("p", "shift+p", "ctrl+", "ctrl+ñ", "ctrl+f25", "hyper+p", ""):
        with pytest.raises(HotkeyError):
            parse_combo(bad)


def test_hotkey_conflict_is_detected() -> None:
    first, second = WindowsHotkeys(lambda f: f()), WindowsHotkeys(lambda f: f())
    combo = "ctrl+alt+shift+win+f23"
    try:
        first.register("a", combo, lambda: None)
        with pytest.raises(HotkeyError):
            second.register("b", combo, lambda: None)
        first.unregister("a")
        second.register("b", combo, lambda: None)
    finally:
        first.close()
        second.close()


def test_single_instance() -> None:
    name = f"KeyLumeTest-{uuid.uuid4()}"
    first = SingleInstance(name)
    assert first.acquired
    assert not SingleInstance(name).acquired
    first.release()
    again = SingleInstance(name)
    assert again.acquired
    again.release()


def test_private_file_has_a_single_permission(tmp_path: Path) -> None:
    path = tmp_path / "api.json"
    write_private(path, "uno")
    write_private(path, "dos")
    assert path.read_text(encoding="utf-8") == "dos"
    acl = subprocess.run(["icacls", str(path)], capture_output=True, check=True).stdout
    assert acl.count(b":(") == 1 and b":(F)" in acl


def test_private_file_drops_permissions_windows_sets_explicitly(tmp_path: Path) -> None:
    # Una carpeta sin permisos heredables: Windows da a los archivos nuevos el DACL
    # por defecto del proceso como permisos explícitos (pasa en los runners de CI).
    folder = tmp_path / "sin-herencia"
    folder.mkdir()
    subprocess.run(
        ["icacls", str(folder), "/inheritance:r", "/grant:r", "*S-1-3-4:F"],
        capture_output=True,
        check=True,
    )
    path = folder / "api.json"
    write_private(path, "uno")
    acl = subprocess.run(["icacls", str(path)], capture_output=True, check=True).stdout
    assert acl.count(b":(") == 1 and b":(F)" in acl


def test_detects_gg_processes(monkeypatch: pytest.MonkeyPatch) -> None:
    assert any(name.lower() == "python.exe" for name in steelseries.process_names())
    for names, expected in (
        (["explorer.exe", "SteelSeriesGG.exe"], True),
        (["SteelSeriesGG92.0.0Setup.exe"], True),
        (["SteelSeriesGGUpdateServiceProxy.exe", "SteelSeriesPrism.exe"], False),
    ):
        monkeypatch.setattr(steelseries, "process_names", lambda names=names: iter(names))
        assert steelseries.is_running() is expected


def test_gg_is_launched_only_when_needed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    launched: list[Path] = []
    executable = tmp_path / "SteelSeriesGG.exe"
    running = [True]
    found: list[Path | None] = [executable]
    monkeypatch.setattr(steelseries, "is_running", lambda: running[0])
    monkeypatch.setattr(steelseries, "find_executable", lambda: found[0])
    monkeypatch.setattr(steelseries, "launch", launched.append)
    assert steelseries.ensure_running() is steelseries.GGStatus.RUNNING
    running[0] = False
    assert steelseries.ensure_running() is steelseries.GGStatus.LAUNCHED
    found[0] = None
    assert steelseries.ensure_running() is steelseries.GGStatus.NOT_INSTALLED
    assert launched == [executable]


def test_show_signal_wakes_the_open_instance() -> None:
    name = f"KeyLumeTest-{uuid.uuid4()}"
    shown = threading.Semaphore(0)
    listener = ShowListener(shown.release, name)
    try:
        for _ in range(2):
            request_show(name)
            assert shown.acquire(timeout=5)
    finally:
        listener.close()
    assert not shown.acquire(blocking=False)
