"""Ventana WebView2. Al cerrarla, la app sigue en la bandeja.

pywebview exige el hilo principal, así que la app corre en otro. El motor web solo
existe mientras la ventana está abierta: son unos 250 MB que en segundo plano sobran.
"""

import ctypes
import logging
import threading
from ctypes import wintypes
from importlib.resources import files
from typing import Any

from keylume.app import App
from keylume.config import AppPaths
from keylume.ui.bridge import Bridge

log = logging.getLogger(__name__)
# Al cerrar, pywebview intenta responder a una página que ya no existe. No es un fallo.
logging.getLogger("pywebview").addFilter(
    lambda record: "Error occurred in script" not in record.getMessage()
)

TITLE = "KeyLume"
SIZE = (1080, 740)
MIN_SIZE = (820, 600)
BACKGROUND = "#0d0d0f"
_CAPTION_COLOR = 0x000F0D0D  # BACKGROUND en formato 0x00BBGGRR
_DWM_DARK_MODE = 20
_DWM_CAPTION_COLOR = 35
_SPI_GETWORKAREA = 0x30
_SWP_NOZORDER = 0x4


def load_page() -> str:
    """Una sola página con todo dentro: no hace falta ningún servidor local."""
    web = files("keylume") / "ui" / "web"
    page = (web / "index.html").read_text(encoding="utf-8")
    for name, mark in (("style.css", "/*STYLE*/"), ("app.js", "/*SCRIPT*/")):
        page = page.replace(mark, (web / name).read_text(encoding="utf-8"))
    return page


class MainWindow:
    def __init__(self, paths: AppPaths) -> None:
        self._paths = paths
        self._wake = threading.Event()
        self._lock = threading.Lock()  # entre pedir la ventana y crearla
        self._quitting = False
        self._window: Any = None
        self._bridge: Bridge | None = None
        self._app: App | None = None
        self._start_view = ""

    def attach(self, app: App) -> None:
        self._app = app

    def show(self, view: str = "") -> None:
        """Se puede llamar desde cualquier hilo."""
        with self._lock:
            window = self._window
            if window is None:
                self._start_view = view or self._start_view
                self._wake.set()
                return
        if self._bridge is not None and view:
            self._bridge.open_view(view)
        window.restore()
        window.show()
        self._to_front()

    def quit(self) -> None:
        """Se puede llamar desde cualquier hilo."""
        with self._lock:
            self._quitting = True
            self._wake.set()
            window = self._window
        if window is not None:
            window.destroy()

    def run(self) -> None:
        """Ocupa el hilo principal hasta `quit()`."""
        while not self._quitting:
            if not self._wake.wait(0.5):  # con plazo, para que Ctrl+C funcione
                continue
            self._wake.clear()
            if self._quitting:
                return
            try:
                self._open()
            except Exception:
                log.exception("No se puede abrir la ventana")
                if self._app is not None:
                    self._app.loop.call_soon_threadsafe(
                        self._app.notify,
                        "No se puede abrir la ventana. KeyLume sigue funcionando desde este icono.",
                    )
            finally:
                self._window = None

    def _open(self) -> None:
        import webview  # tarda: solo si hace falta la ventana

        if self._app is None:
            raise RuntimeError("falta attach()")
        self._bridge = Bridge(self._app, self._paths)
        window = webview.create_window(
            TITLE,
            html=load_page(),
            js_api=self._bridge,
            width=SIZE[0],
            height=SIZE[1],
            min_size=MIN_SIZE,
            background_color=BACKGROUND,
        )
        if window is None:
            raise RuntimeError("pywebview no ha creado la ventana")
        window.events.before_show += self._prepare
        window.events.closing += self._on_closing
        window.events.shown += self._to_front
        with self._lock:
            if self._quitting:
                return
            self._bridge.open_view(self._start_view)
            self._start_view = ""
            self._window = window
            self._wake.clear()  # un doble clic en el icono no debe reabrirla tras la X
        icon = files("keylume") / "assets" / "keylume.ico"
        webview.start(gui="edgechromium", icon=str(icon))

    def _handle(self) -> int:
        return int(self._window.native.Handle.ToInt64())

    def _prepare(self) -> None:
        self._style_caption()
        self._center()

    def _center(self) -> None:
        """En medio del área libre de la pantalla, sin contar la barra de tareas."""
        user32 = ctypes.windll.user32
        handle = ctypes.c_void_p(self._handle())
        area, window = wintypes.RECT(), wintypes.RECT()
        user32.SystemParametersInfoW(_SPI_GETWORKAREA, 0, ctypes.byref(area), 0)
        user32.GetWindowRect(handle, ctypes.byref(window))
        width = min(window.right - window.left, area.right - area.left)
        height = min(window.bottom - window.top, area.bottom - area.top)
        x = area.left + (area.right - area.left - width) // 2
        y = area.top + (area.bottom - area.top - height) // 2
        user32.SetWindowPos(handle, None, x, y, width, height, _SWP_NOZORDER)

    def _style_caption(self) -> None:
        """Barra de título nativa, del mismo color que la página."""
        for attribute, value in ((_DWM_DARK_MODE, 1), (_DWM_CAPTION_COLOR, _CAPTION_COLOR)):
            data = ctypes.c_int(value)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(self._handle()), attribute, ctypes.byref(data), ctypes.sizeof(data)
            )

    def _to_front(self) -> None:
        if self._window is not None:
            ctypes.windll.user32.SetForegroundWindow(ctypes.c_void_p(self._handle()))

    def _on_closing(self) -> None:
        self._window = None  # desde aquí, `show()` abre una nueva
        if self._app is not None and not self._quitting:
            self._app.loop.call_soon_threadsafe(self._after_close)

    def _after_close(self) -> None:
        if self._app is None:
            return
        self._app.stop_calibration()  # el teclado no puede quedarse en blanco y negro
        seen = self._paths.local / "aviso-segundo-plano"
        if not seen.exists():  # una única vez
            seen.touch()
            self._app.notify(
                "KeyLume sigue funcionando. Para cerrarlo, clic derecho en este icono y Salir."
            )
