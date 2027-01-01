"""Contrato de los backends."""

from typing import Protocol

from keylume.core.frame import Frame


class BackendError(Exception):
    """El backend no responde; el renderer reconectará más tarde."""


class Backend(Protocol):
    name: str
    grid: tuple[int, int]

    async def connect(self) -> None: ...

    async def push(self, frame: Frame) -> None:
        """Muestra el fotograma. Uno vacío devuelve el teclado a su perfil."""

    async def heartbeat(self) -> None: ...

    async def close(self) -> None:
        """Devuelve el teclado a su perfil. No debe lanzar `BackendError`."""

    def is_available(self) -> bool: ...
