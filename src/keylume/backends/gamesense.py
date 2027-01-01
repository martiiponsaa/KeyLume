"""Backend de SteelSeries GG. Toda la comunicación con GG vive en este archivo.

Documentación: https://github.com/SteelSeries/gamesense-sdk (doc/api).
"""

import json
import logging
import os
from pathlib import Path
from typing import Any

import httpx

from keylume.backends.base import BackendError
from keylume.core.frame import EMPTY_FRAME, GRID, Frame

log = logging.getLogger(__name__)

GAME = "KEYLUME"
EVENT = "FRAME"
DEINITIALIZE_MS = 60_000  # máximo que admite la API


def default_core_props() -> Path:
    program_data = os.environ.get("PROGRAMDATA", r"C:\ProgramData")
    return Path(program_data) / "SteelSeries" / "SteelSeries Engine 3" / "coreProps.json"


class GameSenseBackend:
    name = "SteelSeries GG"
    grid = GRID

    def __init__(self, core_props: Path | None = None) -> None:
        self._core_props = core_props or default_core_props()
        self._client: httpx.AsyncClient | None = None
        self._shown: Frame = EMPTY_FRAME

    def is_available(self) -> bool:
        # GG deja el archivo al cerrarse: que exista no garantiza que responda.
        return self._core_props.is_file()

    async def connect(self) -> None:
        await self._disconnect()
        self._shown = EMPTY_FRAME
        # El puerto cambia entre arranques de GG, por eso se relee en cada conexión.
        self._client = httpx.AsyncClient(
            base_url=f"http://{self._read_address()}",
            timeout=httpx.Timeout(2.0, connect=1.0),
            trust_env=False,  # nunca a través de un proxy
        )
        await self._post(
            "/game_metadata",
            game=GAME,
            game_display_name="KeyLume",
            developer="KeyLume",
            deinitialize_timer_length_ms=DEINITIALIZE_MS,
        )
        await self._post(
            "/bind_game_event",
            game=GAME,
            event=EVENT,
            value_optional=True,
            handlers=[{"device-type": "rgb-per-key-zones", "mode": "bitmap"}],
        )

    async def push(self, frame: Frame) -> None:
        self._shown = frame
        if frame.pixels is None:
            await self._post("/stop_game", game=GAME)
            return
        await self._post(
            "/game_event", game=GAME, event=EVENT, data={"frame": {"bitmap": frame.pixels}}
        )

    async def heartbeat(self) -> None:
        # Repite el fotograma en vez de usar /game_heartbeat: también mantiene viva la
        # sesión y recupera la imagen si GG la aceptó antes de tener listas las luces.
        if not self._shown.is_empty:
            await self.push(self._shown)

    async def close(self) -> None:
        if self._client is None:
            return
        try:
            await self._post("/stop_game", game=GAME)
        except BackendError as exc:
            log.debug("GG no ha confirmado el cierre: %s", exc)  # la sesión caducará sola
        await self._disconnect()

    async def _disconnect(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            await client.aclose()

    def _read_address(self) -> str:
        try:
            address = json.loads(self._core_props.read_text(encoding="utf-8"))["address"]
            host, port = str(address).rsplit(":", 1)
            valid = host in ("127.0.0.1", "localhost") and 0 < int(port) < 65536
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise BackendError(f"coreProps.json no se puede leer: {exc}") from exc
        if not valid:
            raise BackendError("coreProps.json no apunta a este equipo")
        return f"{host}:{int(port)}"

    async def _post(self, path: str, **payload: Any) -> None:
        if self._client is None:
            raise BackendError("sin conexión")
        try:
            response = await self._client.post(path, json=payload)
        except httpx.HTTPError as exc:
            raise BackendError(f"{path}: {type(exc).__name__}") from exc
        if response.is_error:
            raise BackendError(f"{path}: HTTP {response.status_code} {response.text[:200]}")
