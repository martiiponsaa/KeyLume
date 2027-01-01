import pytest

from helpers import FakeClock
from keylume.core.compositor import Compositor
from keylume.core.keymap import KeyMap
from keylume.sdk import FUNCTION_ROW, KeyId, Layer, parse_color, to_hex

RED, GREEN, OFF = (255, 0, 0), (0, 255, 0), (1, 1, 1)


@pytest.mark.parametrize(
    ("percent", "lit"), [(0, 0), (1, 1), (40, 5), (50, 6), (99, 11), (100, 12), (150, 12)]
)
def test_bar_rounds_without_looking_empty_or_full(clock: FakeClock, percent: int, lit: int) -> None:
    layer = Layer(clock)
    layer.bar(FUNCTION_ROW, percent / 100, RED, OFF)
    assert [c for c, _ in layer.cells().values()] == [RED] * lit + [OFF] * (12 - lit)


def test_bar_without_background_clears_the_rest(clock: FakeClock) -> None:
    layer = Layer(clock)
    layer.bar(FUNCTION_ROW, 1, RED)
    layer.bar(FUNCTION_ROW, 0.5, RED)
    assert set(layer.cells()) == set(FUNCTION_ROW[:6])


def test_priority_and_alpha(clock: FakeClock) -> None:
    keymap = KeyMap({KeyId.A: ((0, 0),), KeyId.B: ((1, 0), (2, 0))})
    low, high = Layer(clock), Layer(clock)
    compositor = Compositor(keymap)
    compositor.add("high", high, 90)
    compositor.add("low", low, 10)
    low.fill([KeyId.A, KeyId.B], RED)
    high.set(KeyId.A, GREEN, alpha=0.5)
    pixels = compositor.compose(clock()).pixels
    assert pixels is not None
    assert pixels[:4] == ((128, 128, 0), RED, RED, (0, 0, 0))

    compositor.set_priority("high", 0)
    pixels = compositor.compose(clock()).pixels
    assert pixels is not None and pixels[0] == RED


def test_nothing_painted_is_an_empty_frame(clock: FakeClock) -> None:
    compositor = Compositor(KeyMap({KeyId.A: ((0, 0),)}))
    layer = Layer(clock)
    compositor.add("x", layer, 1)
    assert compositor.compose(clock()).is_empty
    layer.set(KeyId.Z, RED)  # tecla que este teclado no tiene
    assert compositor.compose(clock()).is_empty


def test_flash_covers_everything_and_expires(clock: FakeClock) -> None:
    compositor = Compositor(KeyMap.default())
    layer = Layer(clock)
    compositor.add("x", layer, 1)
    layer.flash(GREEN, 0.4)
    pixels = compositor.compose(clock()).pixels
    assert pixels is not None and set(pixels) == {GREEN}
    clock.advance(0.5)
    assert compositor.compose(clock()).is_empty


def test_flash_goes_over_every_layer_and_priority_decides(clock: FakeClock) -> None:
    compositor = Compositor(KeyMap.default())
    low, high = Layer(clock), Layer(clock)
    compositor.add("low", low, 10)
    compositor.add("high", high, 90)
    high.set(KeyId.A, RED)
    low.flash(GREEN)
    assert set(compositor.compose(clock()).pixels or ()) == {GREEN}
    high.flash((0, 0, 0))
    assert set(compositor.compose(clock()).pixels or ()) == {(0, 0, 0)}


def test_colors() -> None:
    assert parse_color("#0a0B0c") == (10, 11, 12)
    assert to_hex((10, 11, 12)) == "#0a0b0c"
    for bad in ("red", "#12345", (256, 0, 0), (-1, 0, 0)):
        with pytest.raises(ValueError):
            parse_color(bad)
