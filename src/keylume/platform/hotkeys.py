"""Atajos globales con RegisterHotKey.

No hay ningún hook de teclado: Windows solo avisa de las combinaciones registradas.
RegisterHotKey exige registrar y recibir desde el mismo hilo, de ahí el hilo propio.
"""

import ctypes
import itertools
import logging
import queue
import threading
from collections.abc import Callable
from concurrent.futures import Future
from ctypes import wintypes

from keylume.sdk import HotkeyError

log = logging.getLogger(__name__)

_MODIFIERS = {"alt": 0x1, "ctrl": 0x2, "shift": 0x4, "win": 0x8}
_MOD_NOREPEAT = 0x4000
_WM_HOTKEY = 0x0312
_WM_QUIT = 0x0012
_WM_WAKE = 0x8000  # WM_APP: hay trabajo en la cola
_PM_NOREMOVE = 0
_NAMED_KEYS = {
    "space": 0x20,
    "pageup": 0x21,
    "pagedown": 0x22,
    "end": 0x23,
    "home": 0x24,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "insert": 0x2D,
    "delete": 0x2E,
    "pause": 0x13,
}


def parse_combo(combo: str) -> tuple[int, int]:
    """`ctrl+alt+p` → (modificadores, código de tecla virtual)."""
    *modifiers, key = [part.strip().lower() for part in combo.split("+")]
    flags = 0
    for modifier in modifiers:
        if modifier not in _MODIFIERS:
            raise HotkeyError(f"modificador desconocido: {modifier!r}")
        flags |= _MODIFIERS[modifier]
    if not flags & ~_MODIFIERS["shift"]:
        raise HotkeyError("el atajo necesita ctrl, alt o win")
    if len(key) == 1 and key.isascii() and key.isalnum():
        return flags, ord(key.upper())
    if key in _NAMED_KEYS:
        return flags, _NAMED_KEYS[key]
    if key.startswith("f") and key[1:].isdecimal() and 1 <= int(key[1:]) <= 24:
        return flags, 0x6F + int(key[1:])
    raise HotkeyError(f"tecla desconocida: {key!r}")


class WindowsHotkeys:
    """`dispatch` lleva cada pulsación al hilo de la app (`loop.call_soon_threadsafe`)."""

    def __init__(self, dispatch: Callable[[Callable[[], None]], object]) -> None:
        self._dispatch = dispatch
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._ids = itertools.count(1)
        self._names: dict[str, int] = {}
        self._callbacks: dict[int, Callable[[], None]] = {}
        self._jobs: queue.SimpleQueue[tuple[Callable[[], None], Future[None]]] = queue.SimpleQueue()
        self._ready = threading.Event()
        self._thread_id = 0
        self._thread = threading.Thread(target=self._run, name="hotkeys", daemon=True)
        self._thread.start()
        self._ready.wait(5)

    def register(self, name: str, combo: str, callback: Callable[[], None]) -> None:
        flags, key = parse_combo(combo)
        self.unregister(name)
        hotkey_id = next(self._ids)

        def job() -> None:
            if not self._user32.RegisterHotKey(None, hotkey_id, flags | _MOD_NOREPEAT, key):
                raise HotkeyError("ya lo usa otra aplicación")

        self._callbacks[hotkey_id] = callback
        try:
            self._call(job)
        except HotkeyError:
            del self._callbacks[hotkey_id]
            raise
        self._names[name] = hotkey_id

    def unregister(self, name: str) -> None:
        hotkey_id = self._names.pop(name, None)
        if hotkey_id is not None:
            self._callbacks.pop(hotkey_id, None)
            self._call(lambda: self._user32.UnregisterHotKey(None, hotkey_id))

    def close(self) -> None:
        """Al terminar el hilo, Windows libera los atajos que queden."""
        self._user32.PostThreadMessageW(self._thread_id, _WM_QUIT, 0, 0)
        self._thread.join(2)

    def _call(self, job: Callable[[], None]) -> None:
        future: Future[None] = Future()
        self._jobs.put((job, future))
        self._user32.PostThreadMessageW(self._thread_id, _WM_WAKE, 0, 0)
        try:
            future.result(timeout=2)
        except TimeoutError as exc:
            raise HotkeyError("el servicio de atajos no responde") from exc

    def _run(self) -> None:
        message = wintypes.MSG()
        # Crea la cola de mensajes del hilo antes de que nadie le escriba.
        self._user32.PeekMessageW(ctypes.byref(message), None, 0, 0, _PM_NOREMOVE)
        self._thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        self._ready.set()
        while self._user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == _WM_WAKE:
                self._run_jobs()
            elif message.message == _WM_HOTKEY:
                callback = self._callbacks.get(message.wParam)
                if callback is not None:
                    self._dispatch(callback)

    def _run_jobs(self) -> None:
        while not self._jobs.empty():
            job, future = self._jobs.get()
            try:
                job()
            except Exception as exc:
                future.set_exception(exc)
            else:
                future.set_result(None)
