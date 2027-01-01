"""Bucle de render: compone, envía solo los cambios y mantiene viva la sesión."""

import asyncio
import logging
from collections.abc import Callable

from keylume.backends.base import Backend, BackendError
from keylume.core.compositor import Compositor
from keylume.core.frame import EMPTY_FRAME, Frame

log = logging.getLogger(__name__)

RETRY_MIN_S = 1.0
RETRY_MAX_S = 60.0
# Un salto así entre dos vueltas significa que el equipo ha estado suspendido.
SUSPEND_GAP_S = 5.0


class Renderer:
    def __init__(
        self,
        backend: Backend,
        compositor: Compositor,
        tick: Callable[[float], None],
        clock: Callable[[], float],
        fps: int = 30,
        heartbeat_s: float = 2.0,
        on_connection: Callable[[bool], None] | None = None,
    ) -> None:
        self.backend = backend
        self.compositor = compositor
        self.fps = fps
        self.heartbeat_s = heartbeat_s
        self.paused = False
        self.override: Frame | None = None  # la calibración pinta por encima de todo
        self.connected = False
        self._tick = tick
        self._clock = clock
        self._on_connection = on_connection or (lambda connected: None)
        self._sent: Frame = EMPTY_FRAME
        self._last_send = 0.0
        self._last_step: float | None = None
        self._retry_at = 0.0
        self._retry_delay = RETRY_MIN_S
        self._warned = False

    async def run(self) -> None:
        try:
            while True:
                started = self._clock()
                await self.step()
                elapsed = self._clock() - started
                await asyncio.sleep(max(0.0, 1 / self.fps - elapsed))
        finally:
            await self.backend.close()

    async def step(self) -> None:
        """Una vuelta del bucle. Pública para poder probarla con un reloj falso."""
        now = self._clock()
        resumed = self._last_step is not None and now - self._last_step > SUSPEND_GAP_S
        self._last_step = now
        self._tick(now)

        if not self.connected and not await self._try_connect(now):
            return
        frame = self.current_frame(now)
        try:
            if frame != self._sent or (resumed and not frame.is_empty):
                await self.backend.push(frame)
                self._sent = frame
                self._last_send = now
            elif not frame.is_empty and now - self._last_send >= self.heartbeat_s:
                await self.backend.heartbeat()
                self._last_send = now
        except BackendError as exc:
            if not self._warned:
                log.warning("Conexión perdida con %s: %s", self.backend.name, exc)
                self._warned = True
            self._set_connected(False)
            self._schedule_retry(now)
        else:
            # Se olvida el fallo aquí y no al conectar: si GG acepta la conexión pero
            # rechaza los fotogramas, la espera tiene que seguir creciendo.
            self._warned = False
            self._retry_delay = RETRY_MIN_S

    def current_frame(self, now: float) -> Frame:
        """Lo que debería verse ahora, aunque no haya conexión con el teclado."""
        if self.override is not None:
            return self.override
        return EMPTY_FRAME if self.paused else self.compositor.compose(now)

    async def _try_connect(self, now: float) -> bool:
        if now < self._retry_at:
            return False
        try:
            if not self.backend.is_available():
                raise BackendError("no está en ejecución")
            await self.backend.connect()
        except BackendError as exc:
            if not self._warned:  # solo el primer fallo: los reintentos no llenan el log
                log.warning("%s no disponible (%s); se reintentará", self.backend.name, exc)
                self._warned = True
            self._schedule_retry(now)
            return False
        log.info("Conectado a %s", self.backend.name)
        self._sent = EMPTY_FRAME  # al reconectar el teclado está en su perfil
        self._set_connected(True)
        return True

    def _schedule_retry(self, now: float) -> None:
        self._retry_at = now + self._retry_delay
        self._retry_delay = min(RETRY_MAX_S, self._retry_delay * 2)

    def _set_connected(self, connected: bool) -> None:
        if connected != self.connected:
            self.connected = connected
            self._on_connection(connected)
