"""Instancia única mediante un mutex con nombre, por sesión de usuario."""

import ctypes
from ctypes import wintypes

_ERROR_ALREADY_EXISTS = 183

# El instalador usa este mismo nombre (AppMutex) para saber si la app está abierta.
MUTEX_NAME = "KeyLumeSingleInstance"


class SingleInstance:
    def __init__(self, name: str = MUTEX_NAME) -> None:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
        self._kernel32 = kernel32
        self._handle = kernel32.CreateMutexW(None, False, name)
        self.acquired = bool(self._handle) and ctypes.get_last_error() != _ERROR_ALREADY_EXISTS
        if not self.acquired:
            self.release()

    def release(self) -> None:
        if self._handle:
            self._kernel32.CloseHandle(self._handle)
            self._handle = None
        self.acquired = False
