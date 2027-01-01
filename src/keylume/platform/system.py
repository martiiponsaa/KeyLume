"""Estado del equipo que ven los módulos: batería, inactividad, bloqueos y hora."""

import ctypes
from ctypes import wintypes
from datetime import datetime

from keylume.platform.battery import read_battery
from keylume.sdk import BatteryStatus, LockKey

_VIRTUAL_KEYS = {LockKey.CAPS: 0x14, LockKey.NUM: 0x90}


class _LastInput(ctypes.Structure):
    _fields_ = (("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD))


class WindowsSystemInfo:
    def battery(self) -> BatteryStatus | None:
        return read_battery()

    def idle_s(self) -> float:
        """Windows solo dice cuándo fue la última entrada, no cuál: no hay ningún hook."""
        last = _LastInput(cbSize=ctypes.sizeof(_LastInput))
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(last)):
            return 0.0
        # Contador de 32 bits: da la vuelta cada 49 días.
        elapsed = (ctypes.windll.kernel32.GetTickCount() - last.dwTime) & 0xFFFFFFFF
        return float(elapsed / 1000)

    def lock_on(self, key: LockKey) -> bool:
        return bool(ctypes.windll.user32.GetKeyState(_VIRTUAL_KEYS[key]) & 1)

    def now(self) -> datetime:
        return datetime.now()
