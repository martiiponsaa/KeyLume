"""Batería mediante GetSystemPowerStatus."""

import ctypes
from ctypes import wintypes

from keylume.sdk import BatteryStatus

_NO_BATTERY = 128
_CHARGING = 8
_UNKNOWN = 255


class _PowerStatus(ctypes.Structure):
    _fields_ = (
        ("ACLineStatus", wintypes.BYTE),
        ("BatteryFlag", ctypes.c_ubyte),
        ("BatteryLifePercent", ctypes.c_ubyte),
        ("SystemStatusFlag", ctypes.c_ubyte),
        ("BatteryLifeTime", wintypes.DWORD),
        ("BatteryFullLifeTime", wintypes.DWORD),
    )


def interpret(ac_line: int, flag: int, percent: int) -> BatteryStatus | None:
    if flag == _UNKNOWN or flag & _NO_BATTERY or percent > 100:
        return None
    return BatteryStatus(percent=percent, charging=bool(flag & _CHARGING), plugged=ac_line == 1)


def read_battery() -> BatteryStatus | None:
    status = _PowerStatus()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
        return None
    return interpret(status.ACLineStatus, status.BatteryFlag, status.BatteryLifePercent)
