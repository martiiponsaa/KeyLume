"""Módulos incluidos. La lista es explícita: nunca se carga código de otras carpetas."""

from typing import Any

from keylume.modules.battery import BatteryModule
from keylume.modules.idle import IdleModule
from keylume.modules.locks import LocksModule
from keylume.modules.pomodoro import PomodoroModule
from keylume.modules.progress import ProgressModule
from keylume.modules.timer import TimerModule
from keylume.sdk import Module

BUILTIN_MODULES: tuple[type[Module[Any]], ...] = (
    ProgressModule,
    BatteryModule,
    PomodoroModule,
    TimerModule,
    LocksModule,
    IdleModule,
)
