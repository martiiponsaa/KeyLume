import asyncio
import json
from pathlib import Path

import pytest

from helpers import FakeGameSense
from keylume.backends.base import BackendError
from keylume.backends.gamesense import GameSenseBackend
from keylume.core.frame import EMPTY_FRAME, Frame


def backend_for(tmp_path: Path, address: str) -> GameSenseBackend:
    path = tmp_path / "coreProps.json"
    path.write_text(json.dumps({"address": address}))
    return GameSenseBackend(path)


def test_full_session(tmp_path: Path, gamesense: FakeGameSense) -> None:
    backend = backend_for(tmp_path, gamesense.address)

    async def session() -> None:
        await backend.connect()
        await backend.push(Frame(tuple([(1, 2, 3)] * 132)))
        await backend.heartbeat()
        await backend.push(EMPTY_FRAME)
        await backend.close()

    assert backend.is_available()
    asyncio.run(session())
    assert gamesense.paths() == [
        "/game_metadata",
        "/bind_game_event",
        "/game_event",
        "/game_event",
        "/stop_game",
        "/stop_game",
    ]
    bodies = [body for _, body in gamesense.requests]
    assert {body["game"] for body in bodies} == {"KEYLUME"}
    assert bodies[0]["deinitialize_timer_length_ms"] == 60_000
    assert bodies[1]["value_optional"] is True
    assert bodies[1]["handlers"] == [{"device-type": "rgb-per-key-zones", "mode": "bitmap"}]
    assert bodies[3] == bodies[2]  # el latido repite el fotograma
    assert bodies[2]["event"] == bodies[1]["event"]
    assert bodies[2]["data"]["frame"]["bitmap"] == [[1, 2, 3]] * 132


def test_port_is_read_again_on_reconnect(tmp_path: Path, gamesense: FakeGameSense) -> None:
    backend = backend_for(tmp_path, "127.0.0.1:1")

    async def session() -> None:
        with pytest.raises(BackendError):
            await backend.connect()
        backend_for(tmp_path, gamesense.address)
        await backend.connect()
        await backend.close()

    asyncio.run(session())
    assert gamesense.paths()[0] == "/game_metadata"


@pytest.mark.parametrize(
    "text",
    [
        "",
        "[]",
        "{}",
        '{"address": "x"}',
        '{"address": "example.com:80"}',
        '{"address": "127.0.0.1:0"}',
    ],
)
def test_bad_core_props(tmp_path: Path, text: str) -> None:
    path = tmp_path / "coreProps.json"
    path.write_text(text)
    with pytest.raises(BackendError):
        asyncio.run(GameSenseBackend(path).connect())


def test_missing_core_props(tmp_path: Path) -> None:
    assert not GameSenseBackend(tmp_path / "nada.json").is_available()


def test_http_errors_become_backend_errors(tmp_path: Path, gamesense: FakeGameSense) -> None:
    gamesense.status = 400
    with pytest.raises(BackendError, match="HTTP 400"):
        asyncio.run(backend_for(tmp_path, gamesense.address).connect())
