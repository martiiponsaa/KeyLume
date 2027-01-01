"""Punto de entrada de la app: `python -m keylume`."""

import argparse
import asyncio
import ctypes
import logging
import sys
import threading
from collections.abc import Sequence

from keylume import __version__
from keylume.config import AppPaths, BackendName
from keylume.logs import setup_logging
from keylume.platform.instance import SingleInstance
from keylume.platform.show_signal import ShowListener, request_show

log = logging.getLogger("keylume")


def _tell(message: str) -> None:
    """El .exe no tiene consola: allí los avisos van en una ventana."""
    if sys.stderr is None:
        ctypes.windll.user32.MessageBoxW(None, message, "KeyLume", 0x40)
    else:
        print(message, file=sys.stderr)


def _run(paths: AppPaths, backend: BackendName | None, tray: bool, view: str | None) -> bool:
    """La ventana ocupa el hilo principal y la app, uno propio. Devuelve si ha ido bien."""
    from keylume.app import App
    from keylume.ui.window import MainWindow

    window = MainWindow(paths)
    failed = threading.Event()
    apps: list[App] = []

    async def core() -> None:
        app = App(paths, backend=backend, tray=tray, on_open=window.show)
        apps.append(app)
        window.attach(app)
        running = asyncio.create_task(app.run())
        ready = asyncio.create_task(asyncio.to_thread(app.ready.wait, 60))
        await asyncio.wait({running, ready}, return_when=asyncio.FIRST_COMPLETED)
        if view is not None and not running.done():
            window.show(view)
        await running

    def core_thread() -> None:
        try:
            asyncio.run(core())
        except Exception:
            log.exception("Error inesperado")
            failed.set()
        finally:
            window.quit()

    thread = threading.Thread(target=core_thread, name="core")
    listener = ShowListener(window.show)
    thread.start()
    try:
        window.run()
    except KeyboardInterrupt:
        pass
    finally:
        if apps and thread.is_alive():
            apps[0].loop.call_soon_threadsafe(apps[0].quit)
        thread.join(20)
        listener.close()
    return not failed.is_set()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m keylume", description="Inicia KeyLume.")
    parser.add_argument("--version", action="version", version=f"KeyLume {__version__}")
    parser.add_argument("--backend", choices=("gamesense", "simulator"), help="ignora config.toml")
    parser.add_argument("--background", action="store_true", help="arranca sin abrir la ventana")
    parser.add_argument("--no-tray", action="store_true", help="sin icono en la bandeja")
    parser.add_argument("--calibrate", action="store_true", help="abre la calibración")
    args = parser.parse_args(argv)

    instance = SingleInstance()
    if not instance.acquired:
        request_show()
        return 0
    paths = AppPaths.resolve()
    view = None if args.background else "calibration" if args.calibrate else ""
    try:
        setup_logging(paths.log)
        ok = _run(paths, args.backend, not args.no_tray, view)
    finally:
        instance.release()
    if not ok:
        _tell(f"KeyLume se ha cerrado por un error. Detalles en {paths.log}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
