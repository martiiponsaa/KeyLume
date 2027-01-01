"""Rutas de la API y servidor uvicorn dentro del bucle de la app."""

import contextlib
import json
import secrets
import socket
import time
from collections.abc import Awaitable, Callable, Generator
from pathlib import Path
from typing import Annotated, Any, Literal, Protocol

import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from keylume.api.security import LOOPBACK, RateLimiter, rejection
from keylume.platform.private_file import write_private
from keylume.sdk import Event


class Controller(Protocol):
    """Lo que la API y la bandeja pueden pedirle a la app."""

    def status(self) -> dict[str, Any]: ...
    def has_module(self, module_id: str) -> bool: ...
    def is_running(self, module_id: str) -> bool: ...
    def publish(self, event: Event) -> None: ...
    async def set_module_enabled(self, module_id: str, enabled: bool) -> None: ...
    def set_paused(self, paused: bool) -> None: ...
    async def reload(self) -> list[str]: ...


Source = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[\w.\-]+$")]


class ProgressBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: float = Field(ge=0, le=100, allow_inf_nan=False)
    source: Source = "default"


class TimerBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    minutes: float = Field(gt=0, le=1440, allow_inf_nan=False)


def create_app(
    controller: Controller, port: int, token: str, clock: Callable[[], float] = time.monotonic
) -> FastAPI:
    app = FastAPI(title="KeyLume", docs_url=None, redoc_url=None, openapi_url=None)
    limiter = RateLimiter(clock)

    @app.middleware("http")
    async def guard(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        rejected = rejection(request.headers, port, token, limiter)
        if rejected is not None:
            return JSONResponse({"detail": rejected[1]}, status_code=rejected[0])
        return await call_next(request)

    def require_running(module_id: str) -> None:
        if not controller.is_running(module_id):
            raise HTTPException(409, f"El módulo {module_id} no está activo")

    @app.get("/v1/status")
    async def status() -> dict[str, Any]:
        return controller.status()

    @app.post("/v1/progress", status_code=204)
    async def update_progress(body: ProgressBody) -> None:
        require_running("progress")
        controller.publish(Event("progress.update", body.model_dump()))

    @app.delete("/v1/progress", status_code=204)
    async def clear_progress(source: Source | None = None) -> None:
        require_running("progress")
        controller.publish(Event("progress.clear", {"source": source}))

    @app.post("/v1/pomodoro/{action}", status_code=204)
    async def pomodoro(action: Literal["toggle", "reset"]) -> None:
        require_running("pomodoro")
        controller.publish(Event(f"pomodoro.{action}"))

    @app.post("/v1/timer", status_code=204)
    async def start_timer(body: TimerBody) -> None:
        require_running("timer")
        controller.publish(Event("timer.start", body.model_dump()))

    @app.post("/v1/timer/{action}", status_code=204)
    async def timer(action: Literal["toggle", "cancel"]) -> None:
        require_running("timer")
        controller.publish(Event(f"timer.{action}"))

    @app.post("/v1/modules/{module_id}/{action}", status_code=204)
    async def switch_module(module_id: str, action: Literal["enable", "disable"]) -> None:
        if not controller.has_module(module_id):
            raise HTTPException(404, "No existe ese módulo")
        await controller.set_module_enabled(module_id, action == "enable")
        if action == "enable":
            require_running(module_id)

    @app.post("/v1/pause", status_code=204)
    async def pause() -> None:
        controller.set_paused(True)

    @app.post("/v1/resume", status_code=204)
    async def resume() -> None:
        controller.set_paused(False)

    @app.post("/v1/reload")
    async def reload() -> dict[str, list[str]]:
        return {"problems": await controller.reload()}

    return app


class _Server(uvicorn.Server):
    @contextlib.contextmanager
    def capture_signals(self) -> Generator[None, None, None]:
        yield  # Ctrl+C lo gestiona la app, no uvicorn


class ApiServer:
    """Abre el puerto, publica `api.json` y sirve hasta que se llama a `stop()`."""

    def __init__(self, controller: Controller, info_path: Path, port: int = 0) -> None:
        self._info_path = info_path
        self._token = secrets.token_hex(32)
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            self._socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            self._socket.bind((LOOPBACK, port))
            self.port: int = self._socket.getsockname()[1]
            write_private(info_path, json.dumps({"port": self.port, "token": self._token}))
        except OSError:
            self._socket.close()
            raise
        app = create_app(controller, self.port, self._token)
        self._server = _Server(
            uvicorn.Config(
                app,
                log_config=None,
                access_log=False,
                lifespan="off",
                server_header=False,
                timeout_graceful_shutdown=2,
            )
        )

    async def run(self) -> None:
        try:
            await self._server.serve(sockets=[self._socket])
        finally:
            self._socket.close()
            self._info_path.unlink(missing_ok=True)

    def stop(self) -> None:
        self._server.should_exit = True
