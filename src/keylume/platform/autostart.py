"""Arranque con Windows: la misma clave HKCU que escribe el instalador."""

import sys
import winreg

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_VALUE = "KeyLume"


def is_supported() -> bool:
    """Solo tiene sentido en la app instalada, no al ejecutar desde el código."""
    return bool(getattr(sys, "frozen", False))


def is_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
            winreg.QueryValueEx(key, _VALUE)
    except OSError:
        return False
    return True


def set_enabled(enabled: bool) -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
        if enabled:
            winreg.SetValueEx(key, _VALUE, 0, winreg.REG_SZ, f'"{sys.executable}" --background')
        elif is_enabled():
            winreg.DeleteValue(key, _VALUE)
