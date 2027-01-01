"""Backend simulador: una ventana que dibuja la cuadrícula del teclado.

tkinter exige que todo se haga desde el hilo que crea la ventana, así que vive en
el suyo y recibe los fotogramas por una cola.
"""

import asyncio
import gc
import queue
import threading
import tkinter as tk
from collections.abc import Callable

from keylume.backends.base import BackendError
from keylume.core.frame import GRID, Frame
from keylume.core.keymap import KeyMap
from keylume.sdk.layer import to_hex

CELL = 44
IDLE = "#2b2b2b"


class SimulatorBackend:
    name = "simulador"
    grid = GRID

    def __init__(self, keymap: KeyMap, on_closed: Callable[[], None] | None = None) -> None:
        self._labels = {
            cell: key.value.replace("NUM_", "N ")[:6]
            for key in keymap.keys()  # noqa: SIM118
            for cell in keymap.cells(key)
        }
        self._on_closed = on_closed or (lambda: None)
        self._frames: queue.SimpleQueue[Frame | None] = queue.SimpleQueue()
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._error: str | None = None

    def is_available(self) -> bool:
        return True

    async def connect(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._ready.clear()
        self._error = None
        self._thread = threading.Thread(target=self._run, name="simulator", daemon=True)
        self._thread.start()
        if not await asyncio.to_thread(self._ready.wait, 10) or self._error:
            raise BackendError(self._error or "la ventana no responde")

    async def push(self, frame: Frame) -> None:
        self._frames.put(frame)

    async def heartbeat(self) -> None:
        return

    async def close(self) -> None:
        if self._thread is not None:
            self._frames.put(None)
            await asyncio.to_thread(self._thread.join, 2)
            self._thread = None

    def _run(self) -> None:
        try:
            self._window()
        except tk.TclError as exc:
            self._error = str(exc)
            self._ready.set()
        finally:
            gc.collect()  # los objetos de Tk deben destruirse en este hilo

    def _window(self) -> None:
        width, height = GRID
        root = tk.Tk()
        root.title("KeyLume — simulador")
        root.resizable(False, False)
        canvas = tk.Canvas(root, width=width * CELL, height=height * CELL, bg="#111111")
        canvas.pack()
        rects: list[int] = []
        for y in range(height):
            for x in range(width):
                box = (x * CELL + 2, y * CELL + 2, (x + 1) * CELL - 2, (y + 1) * CELL - 2)
                rects.append(canvas.create_rectangle(*box, fill=IDLE, outline="#444444"))
                canvas.create_text(
                    x * CELL + CELL // 2,
                    y * CELL + CELL // 2,
                    text=self._labels.get((x, y), ""),
                    fill="#999999",
                    font=("Segoe UI", 7),
                )

        def poll() -> None:
            latest: Frame | None = None
            while not self._frames.empty():
                latest = self._frames.get()
                if latest is None:
                    root.destroy()
                    return
            if latest is not None:
                for i, rect in enumerate(rects):
                    fill = IDLE if latest.pixels is None else to_hex(latest.pixels[i])
                    canvas.itemconfigure(rect, fill=fill)
            root.after(16, poll)

        def closed_by_user() -> None:
            root.destroy()
            self._on_closed()

        root.protocol("WM_DELETE_WINDOW", closed_by_user)
        root.after(0, poll)
        self._ready.set()
        root.mainloop()
