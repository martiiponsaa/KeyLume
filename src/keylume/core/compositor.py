"""Mezcla las capas de los módulos en un fotograma."""

from dataclasses import dataclass

from keylume.core.frame import EMPTY_FRAME, GRID, Frame
from keylume.core.keymap import KeyMap
from keylume.sdk.layer import Color, Layer


def blend(below: Color, above: Color, alpha: float) -> Color:
    r, g, b = (round(a * alpha + u * (1 - alpha)) for a, u in zip(above, below, strict=True))
    return (r, g, b)


@dataclass(slots=True)
class _Entry:
    layer: Layer
    priority: int


class Compositor:
    def __init__(self, keymap: KeyMap, base_color: Color = (0, 0, 0)) -> None:
        self.keymap = keymap
        self.base_color = base_color
        self._entries: dict[str, _Entry] = {}

    def add(self, owner: str, layer: Layer, priority: int) -> None:
        self._entries[owner] = _Entry(layer, priority)

    def remove(self, owner: str) -> None:
        self._entries.pop(owner, None)

    def set_priority(self, owner: str, priority: int) -> None:
        if owner in self._entries:
            self._entries[owner].priority = priority

    def compose(self, now: float) -> Frame:
        """Mezcla de menor a mayor prioridad; a igualdad, gana la última añadida.

        Los destellos van por encima de todas las teclas; entre ellos, manda la prioridad.
        """
        width, height = GRID
        pixels = [self.base_color] * (width * height)
        painted = False
        flash: Color | None = None
        for entry in sorted(self._entries.values(), key=lambda e: e.priority):
            flash = entry.layer.active_flash(now) or flash
            for key, (color, alpha) in entry.layer.cells().items():
                for x, y in self.keymap.cells(key):
                    i = y * width + x
                    pixels[i] = blend(pixels[i], color, alpha)
                    painted = True
        if flash is not None:
            return Frame((flash,) * len(pixels))
        return Frame(tuple(pixels)) if painted else EMPTY_FRAME
