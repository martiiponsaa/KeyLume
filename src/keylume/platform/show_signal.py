"""Aviso entre procesos: abrir KeyLume otra vez enseña la ventana que ya existe."""

import ctypes
import threading
from collections.abc import Callable
from ctypes import wintypes

EVENT_NAME = "KeyLumeShowWindow"
_ANY_PROCESS = wintypes.DWORD(-1)
_INFINITE = 0xFFFFFFFF


def _kernel32() -> ctypes.WinDLL:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateEventW.argtypes = (
        wintypes.LPVOID,
        wintypes.BOOL,
        wintypes.BOOL,
        wintypes.LPCWSTR,
    )
    kernel32.CreateEventW.restype = wintypes.HANDLE
    for name in ("SetEvent", "CloseHandle"):
        getattr(kernel32, name).argtypes = (wintypes.HANDLE,)
    kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    return kernel32


def request_show(name: str = EVENT_NAME) -> None:
    """Pide a la instancia abierta que enseñe su ventana."""
    kernel32 = _kernel32()
    # Solo el proceso que acaba de abrir la persona puede ceder el primer plano.
    ctypes.windll.user32.AllowSetForegroundWindow(_ANY_PROCESS)
    handle = kernel32.CreateEventW(None, False, False, name)
    if handle:
        kernel32.SetEvent(handle)
        kernel32.CloseHandle(handle)


class ShowListener:
    def __init__(self, on_show: Callable[[], None], name: str = EVENT_NAME) -> None:
        self._kernel32 = _kernel32()
        self._handle = self._kernel32.CreateEventW(None, False, False, name)
        self._on_show = on_show
        self._closing = False
        self._thread = threading.Thread(target=self._run, name="show-signal", daemon=True)
        if self._handle:
            self._thread.start()

    def _run(self) -> None:
        while self._kernel32.WaitForSingleObject(self._handle, _INFINITE) == 0:
            if self._closing:
                return
            self._on_show()

    def close(self) -> None:
        if self._handle:
            self._closing = True
            self._kernel32.SetEvent(self._handle)
            self._thread.join(2)
            self._kernel32.CloseHandle(self._handle)
            self._handle = None
