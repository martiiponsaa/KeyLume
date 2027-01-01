import ast
import asyncio
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

import keylume.modules
from helpers import Harness
from keylume.core.frame import Frame
from keylume.modules.battery import BatteryConfig, BatteryModule
from keylume.modules.idle import IdleModule
from keylume.modules.locks import LocksConfig, LocksModule
from keylume.modules.pomodoro import PomodoroConfig, PomodoroModule
from keylume.modules.progress import ProgressConfig, ProgressModule
from keylume.modules.timer import TimerConfig, TimerModule
from keylume.sdk import (
    FUNCTION_ROW,
    NUMBER_ROW,
    NUMPAD_DIGITS,
    BatteryStatus,
    Event,
    KeyId,
    LockKey,
    scale,
)


def start(module: Any, **config: Any) -> Harness:
    h = Harness(module)
    assert asyncio.run(h.registry.apply_config({module.id: config})) == []
    return h


def count(h: Harness, frame: Frame, row: Any, color: Any) -> int:
    return sum(h.color(frame, key) == color for key in row)


def test_modules_only_import_the_sdk() -> None:
    root = Path(keylume.modules.__file__).parent
    for path in root.glob("*/**/*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = (
                [node.module or ""]
                if isinstance(node, ast.ImportFrom)
                else [a.name for a in node.names]
                if isinstance(node, ast.Import)
                else []
            )
            for name in names:
                assert not name.startswith("keylume") or name.startswith("keylume.sdk"), path


# --- progress ---


def progress(h: Harness, value: float, source: str = "a") -> None:
    h.bus.publish(Event("progress.update", {"source": source, "value": value}))


def test_progress_bar() -> None:
    h = start(ProgressModule)
    assert h.step().is_empty
    progress(h, 40)
    assert count(h, h.step(), FUNCTION_ROW, ProgressConfig().color) == 5


def test_progress_shows_the_latest_source() -> None:
    h = start(ProgressModule)
    progress(h, 100 / 12, "a")
    progress(h, 50, "b")
    assert count(h, h.step(), FUNCTION_ROW, ProgressConfig().color) == 6
    h.bus.publish(Event("progress.clear", {"source": "b"}))
    assert count(h, h.step(), FUNCTION_ROW, ProgressConfig().color) == 1
    h.bus.publish(Event("progress.clear", {"source": None}))
    assert h.step().is_empty


def test_progress_done_flashes_then_disappears() -> None:
    h = start(ProgressModule, done_hold_s=3)
    done = ProgressConfig().done_color
    progress(h, 100)
    frame = h.step()
    assert frame.pixels is not None and set(frame.pixels) == {done}
    frame = h.step(1)
    assert count(h, frame, FUNCTION_ROW, done) == 12
    assert count(h, frame, NUMBER_ROW, done) == 0
    assert h.step(2.1).is_empty


def test_progress_goes_stale() -> None:
    h = start(ProgressModule, stale_after_s=60)
    progress(h, 40)
    assert not h.step(59).is_empty
    assert h.step(1).is_empty


# --- battery ---


@pytest.mark.parametrize(
    ("percent", "color", "lit"),
    [
        (100, BatteryConfig().high_color, 10),
        (90, BatteryConfig().high_color, 10),
        (89, BatteryConfig().high_color, 9),
        (60, BatteryConfig().high_color, 7),
        (59, BatteryConfig().medium_color, 6),
        (30, BatteryConfig().medium_color, 4),
        (29, BatteryConfig().low_color, 3),
        (10, BatteryConfig().low_color, 2),
        (9, BatteryConfig().low_color, 1),
        (0, BatteryConfig().low_color, 1),
    ],
)
def test_battery_levels(percent: int, color: Any, lit: int) -> None:
    h = start(BatteryModule)
    h.system.status = BatteryStatus(percent, charging=False, plugged=False)
    frame = h.step()
    assert count(h, frame, NUMPAD_DIGITS[:lit], color) == lit
    assert count(h, frame, NUMPAD_DIGITS, color) == lit
    assert count(h, frame, NUMBER_ROW, (0, 0, 0)) == 10


@pytest.mark.parametrize(("percent", "digit"), [(5, 1), (50, 6), (89, 9), (95, 9)])
def test_battery_charging_pulses_the_next_digit(percent: int, digit: int) -> None:
    h = start(BatteryModule)
    h.system.status = BatteryStatus(percent, charging=True, plugged=True)
    frames = [h.step(0.25) for _ in range(8)]
    changing = [k for k in NUMPAD_DIGITS if len({h.color(f, k) for f in frames}) > 1]
    assert changing == [NUMPAD_DIGITS[digit]]


def test_battery_charging_pulses_and_polls() -> None:
    h = start(BatteryModule, poll_s=10)
    h.system.status = BatteryStatus(50, charging=True, plugged=True)
    frames = {h.step(0.25).pixels for _ in range(16)}
    assert 1 < len(frames) <= 8
    h.system.status = None
    assert not h.step(1).is_empty  # todavía no toca volver a consultar
    assert h.step(10).is_empty


def test_battery_full() -> None:
    h = start(BatteryModule)
    h.system.status = BatteryStatus(100, charging=True, plugged=True)
    assert count(h, h.step(), NUMPAD_DIGITS, BatteryConfig().charging_color) == 10


def flash_at(h: Harness, percent: int, plugged: bool) -> Any:
    """Consulta un nivel nuevo y devuelve el color del destello, si lo hay."""
    h.system.status = BatteryStatus(percent, charging=plugged, plugged=plugged)
    pixels = h.step(10).pixels
    assert pixels is not None
    return pixels[0] if len(set(pixels)) == 1 else None


def test_battery_alerts_once_per_limit() -> None:
    low, high = BatteryConfig().low_color, BatteryConfig().high_color
    h = start(BatteryModule)
    assert flash_at(h, 21, plugged=False) is None
    assert flash_at(h, 20, plugged=False) == low
    assert flash_at(h, 19, plugged=False) is None
    assert flash_at(h, 10, plugged=False) == low
    assert flash_at(h, 79, plugged=True) is None
    assert flash_at(h, 80, plugged=True) == high
    assert flash_at(h, 79, plugged=True) is None
    assert flash_at(h, 80, plugged=True) is None  # oscilar en el límite no repite el aviso
    assert flash_at(h, 21, plugged=False) is None
    assert flash_at(h, 20, plugged=False) == low  # al desenchufar vuelve a avisar


def test_battery_alerts_can_be_disabled_and_do_not_fire_on_start() -> None:
    h = start(BatteryModule, alerts=False)
    assert flash_at(h, 21, plugged=False) is None
    assert flash_at(h, 5, plugged=False) is None
    h = start(BatteryModule)
    assert flash_at(h, 5, plugged=False) is None


# --- pomodoro ---

WORK = PomodoroConfig().work_color
BREAK = PomodoroConfig().break_color


def test_pomodoro_keys_turn_off_with_time() -> None:
    h = start(PomodoroModule, work_min=12)
    assert h.step().is_empty
    h.hotkeys.press("pomodoro.toggle")
    assert count(h, h.step(), FUNCTION_ROW, WORK) == 12
    assert count(h, h.step(360), FUNCTION_ROW, WORK) == 6


def test_pomodoro_toggle_only_paints_its_own_keys() -> None:
    h = start(PomodoroModule)
    for _ in range(3):  # iniciar, pausar y reanudar
        h.hotkeys.press("pomodoro.toggle")
        assert count(h, h.step(), NUMBER_ROW, (0, 0, 0)) == 10


def test_pomodoro_pause_and_reset() -> None:
    h = start(PomodoroModule, work_min=12)
    h.hotkeys.press("pomodoro.toggle")
    h.step(360)
    h.hotkeys.press("pomodoro.toggle")
    assert count(h, h.step(3600), FUNCTION_ROW, scale(WORK, 0.25)) == 6
    h.bus.publish(Event("pomodoro.toggle"))
    assert count(h, h.step(60), FUNCTION_ROW, WORK) == 5
    h.hotkeys.press("pomodoro.reset")
    assert h.step().is_empty


def test_pomodoro_cycle_with_long_break() -> None:
    h = start(
        PomodoroModule,
        work_min=1,
        short_break_min=1,
        long_break_min=12,
        sessions_before_long_break=2,
    )
    h.hotkeys.press("pomodoro.toggle")
    frame = h.step(60)
    assert frame.pixels is not None and set(frame.pixels) == {BREAK}  # destello
    assert count(h, h.step(30), FUNCTION_ROW, BREAK) == 6
    frame = h.step(30)
    assert frame.pixels is not None and set(frame.pixels) == {WORK}
    assert count(h, h.step(30), FUNCTION_ROW, WORK) == 6  # la segunda sesión empieza sola
    h.step(30)
    assert count(h, h.step(360), FUNCTION_ROW, BREAK) == 6  # descanso largo
    h.step(360)
    assert count(h, h.step(30), FUNCTION_ROW, WORK) == 6  # y sigue tras el largo
    h.hotkeys.press("pomodoro.reset")
    assert h.step(2).is_empty


def test_pomodoro_hotkey_conflict_is_not_fatal() -> None:
    h = Harness(PomodoroModule)
    h.hotkeys.busy.add("ctrl+alt+p")
    asyncio.run(h.registry.apply_config({}))
    assert h.registry.is_running("pomodoro")
    asyncio.run(h.registry.apply_config({"pomodoro": {"hotkey_toggle": "ctrl+alt+o"}}))
    assert h.hotkeys.active["pomodoro.toggle"][0] == "ctrl+alt+o"


def test_pomodoro_counts_the_sessions_of_the_day(tmp_path: Path) -> None:
    blue = (0, 0, 255)

    def new() -> Harness:
        h = Harness(PomodoroModule, state_dir=tmp_path)
        config = {"work_min": 1, "short_break_min": 1, "count_color": "#0000ff"}
        assert asyncio.run(h.registry.apply_config({"pomodoro": config})) == []
        h.hotkeys.press("pomodoro.toggle")
        return h

    h = new()
    assert count(h, h.step(), NUMBER_ROW, blue) == 0
    h.step(60)
    assert count(h, h.step(2), NUMBER_ROW, blue) == 1
    h.hotkeys.press("pomodoro.reset")
    assert h.step().is_empty
    assert h.registry.infos()[0].summary == "Listo para empezar · 1 hoy"

    h = new()  # tras reiniciar la app
    assert count(h, h.step(), NUMBER_ROW, blue) == 1
    h.system.time = datetime(2026, 1, 16, 0, 1)
    assert count(h, h.step(), NUMBER_ROW, blue) == 0
    h.step(60)
    assert h.registry.infos()[0].summary.endswith("· 1 hoy")


def test_pomodoro_survives_a_broken_state_file(tmp_path: Path) -> None:
    for text in ("{", "[]", '{"day": 3, "count": "x"}'):
        (tmp_path / "pomodoro.json").write_text(text)
        h = Harness(PomodoroModule, state_dir=tmp_path)
        asyncio.run(h.registry.apply_config({}))
        h.step()
        assert h.registry.infos()[0].summary == "Listo para empezar"


# --- timer ---


def test_timer_counts_down_then_warns_and_disappears() -> None:
    color, done = TimerConfig().color, TimerConfig().done_color
    h = start(TimerModule, done_hold_s=30)
    assert h.step().is_empty
    h.bus.publish(Event("timer.start", {"minutes": 12}))
    assert count(h, h.step(), FUNCTION_ROW, color) == 12
    assert count(h, h.step(360), FUNCTION_ROW, color) == 6
    h.bus.publish(Event("timer.toggle"))
    assert count(h, h.step(3600), FUNCTION_ROW, scale(color, 0.25)) == 6
    assert h.registry.infos()[0].summary == "En pausa, quedan 6:00"
    h.bus.publish(Event("timer.toggle"))
    assert set(h.step(360).pixels or ()) == {done}
    frame = h.step(3)
    assert count(h, frame, FUNCTION_ROW, done) == 12
    assert count(h, frame, NUMBER_ROW, done) == 0
    assert h.step(28).is_empty


def test_timer_toggle_uses_the_configured_duration_and_cancel() -> None:
    h = start(TimerModule, duration_min=3)
    h.bus.publish(Event("timer.toggle"))
    h.step()
    assert h.registry.infos()[0].summary == "Quedan 3:00"
    h.bus.publish(Event("timer.cancel"))
    assert h.step().is_empty


# --- locks ---


def test_locks() -> None:
    white = LocksConfig().caps_color
    h = start(LocksModule)
    assert h.step().is_empty
    h.system.locks = {LockKey.CAPS, LockKey.NUM}
    frame = h.step()
    assert h.color(frame, KeyId.CAPS_LOCK) == h.color(frame, KeyId.NUM_LOCK) == white
    assert h.registry.infos()[0].summary == "Mayúsculas y Números"
    asyncio.run(h.registry.apply_config({"locks": {"num": False}}))
    frame = h.step()
    assert h.color(frame, KeyId.CAPS_LOCK) == white
    assert h.color(frame, KeyId.NUM_LOCK) == (0, 0, 0)


# --- idle ---


def idle_harness(**config: Any) -> Harness:
    """Con la batería encendiendo teclas, para ver si se apagan."""
    h = Harness(BatteryModule, IdleModule)
    h.system.status = BatteryStatus(21, charging=False, plugged=False)
    assert asyncio.run(h.registry.apply_config({"idle": config})) == []
    return h


def is_dark(h: Harness, seconds: float = 0) -> bool:
    return set(h.step(seconds).pixels or ()) == {(0, 0, 0)}


def test_idle_turns_the_lights_off_but_lets_alerts_through() -> None:
    h = idle_harness(idle_min=5)
    assert not is_dark(h)
    h.system.idle = 300
    assert is_dark(h)
    h.system.status = BatteryStatus(20, charging=False, plugged=False)
    assert not is_dark(h, 10)  # aviso de batería baja
    assert is_dark(h, 2)
    h.system.idle = 0
    assert not is_dark(h)


def test_idle_zero_never_turns_off() -> None:
    h = idle_harness(idle_min=0)
    h.system.idle = 99999
    assert not is_dark(h)


@pytest.mark.parametrize(
    ("start_at", "end_at", "hour", "dark"),
    [
        ("23:00", "07:00", 23, True),
        ("23:00", "07:00", 3, True),
        ("23:00", "07:00", 7, False),
        ("23:00", "07:00", 12, False),
        ("01:00", "06:00", 3, True),
        ("01:00", "06:00", 23, False),
    ],
)
def test_night_schedule(start_at: str, end_at: str, hour: int, dark: bool) -> None:
    h = idle_harness(night=True, night_from=start_at, night_to=end_at)
    h.system.time = datetime(2026, 1, 15, hour, 0)
    assert is_dark(h) is dark


def test_night_also_hides_the_alerts_and_ends_on_time() -> None:
    h = idle_harness(night=True)
    h.system.time = datetime(2026, 1, 15, 3, 0)
    h.step()
    h.system.status = BatteryStatus(20, charging=False, plugged=False)
    assert is_dark(h, 10)
    h.system.time = datetime(2026, 1, 15, 7, 0)
    assert not is_dark(h, 2)
