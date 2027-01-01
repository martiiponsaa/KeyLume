from collections.abc import Iterator

import pytest

from helpers import FakeClock, FakeGameSense


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def gamesense() -> Iterator[FakeGameSense]:
    server = FakeGameSense()
    yield server
    server.close()
