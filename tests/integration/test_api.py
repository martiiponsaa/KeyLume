import asyncio
from typing import Any

import httpx
import pytest

from keylume.api.security import RateLimiter
from keylume.api.server import create_app
from keylume.sdk import Event

TOKEN = "t" * 64
AUTH = {"Authorization": f"Bearer {TOKEN}"}


class FakeController:
    def __init__(self) -> None:
        self.running = {"progress", "pomodoro", "timer"}
        self.events: list[Event] = []
        self.paused = False

    def status(self) -> dict[str, Any]:
        return {"version": "x"}

    def has_module(self, module_id: str) -> bool:
        return module_id in {"progress", "pomodoro", "battery"}

    def is_running(self, module_id: str) -> bool:
        return module_id in self.running

    def publish(self, event: Event) -> None:
        self.events.append(event)

    async def set_module_enabled(self, module_id: str, enabled: bool) -> None:
        (self.running.add if enabled else self.running.discard)(module_id)

    def set_paused(self, paused: bool) -> None:
        self.paused = paused

    async def reload(self) -> list[str]:
        return ["aviso"]


@pytest.fixture
def controller() -> FakeController:
    return FakeController()


def call(controller: FakeController, method: str, path: str, **kwargs: Any) -> httpx.Response:
    kwargs.setdefault("headers", AUTH)

    async def send() -> httpx.Response:
        transport = httpx.ASGITransport(create_app(controller, 5555, TOKEN))
        async with httpx.AsyncClient(
            transport=transport, base_url="http://127.0.0.1:5555"
        ) as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(send())


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({}, 401),
        ({"Authorization": "Bearer nope"}, 401),
        ({"Authorization": "Bearer ñ".encode()}, 401),
        ({**AUTH, "Host": "evil.example:5555"}, 403),
        ({**AUTH, "Host": "127.0.0.1:80"}, 403),
        ({**AUTH, "Origin": "http://127.0.0.1:5555"}, 403),
        (AUTH, 200),
    ],
)
def test_security(controller: FakeController, headers: Any, status: int) -> None:
    assert call(controller, "GET", "/v1/status", headers=headers).status_code == status


def test_no_documentation_is_exposed(controller: FakeController) -> None:
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert call(controller, "GET", path).status_code == 404


def test_rate_limiter() -> None:
    now = [0.0]
    limiter = RateLimiter(lambda: now[0], per_second=10, burst=3)
    assert [limiter.allow() for _ in range(4)] == [True, True, True, False]
    now[0] = 0.1
    assert [limiter.allow() for _ in range(2)] == [True, False]


def test_progress(controller: FakeController) -> None:
    body = {"value": 40, "source": "blender"}
    assert call(controller, "POST", "/v1/progress", json=body).status_code == 204
    assert controller.events == [Event("progress.update", body)]
    assert call(controller, "DELETE", "/v1/progress?source=blender").status_code == 204
    assert controller.events[-1] == Event("progress.clear", {"source": "blender"})
    for bad in (
        {"value": 101},
        {"value": "x"},
        {"value": 1, "source": "a b"},
        {"value": 1, "z": 1},
    ):
        assert call(controller, "POST", "/v1/progress", json=bad).status_code == 422
    controller.running.clear()
    assert call(controller, "POST", "/v1/progress", json=body).status_code == 409


def test_timer(controller: FakeController) -> None:
    assert call(controller, "POST", "/v1/timer", json={"minutes": 2.5}).status_code == 204
    assert controller.events == [Event("timer.start", {"minutes": 2.5})]
    for action in ("toggle", "cancel"):
        assert call(controller, "POST", f"/v1/timer/{action}").status_code == 204
        assert controller.events[-1] == Event(f"timer.{action}")
    for bad in ({"minutes": 0}, {"minutes": 1441}, {}):
        assert call(controller, "POST", "/v1/timer", json=bad).status_code == 422
    controller.running.clear()
    assert call(controller, "POST", "/v1/timer/toggle").status_code == 409


def test_controls(controller: FakeController) -> None:
    assert call(controller, "POST", "/v1/pomodoro/toggle").status_code == 204
    assert call(controller, "POST", "/v1/pomodoro/explode").status_code == 422
    assert call(controller, "POST", "/v1/modules/battery/enable").status_code == 204
    assert "battery" in controller.running
    assert call(controller, "POST", "/v1/modules/ghost/enable").status_code == 404
    call(controller, "POST", "/v1/pause")
    assert controller.paused
    call(controller, "POST", "/v1/resume")
    assert not controller.paused
    assert call(controller, "POST", "/v1/reload").json() == {"problems": ["aviso"]}
