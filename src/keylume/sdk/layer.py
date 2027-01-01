"""Capa de pintura: cada módulo tiene una y solo pinta en ella."""

import math
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Annotated, Any

from pydantic import BeforeValidator, PlainSerializer, WithJsonSchema

from keylume.sdk.keys import KeyId

Color = tuple[int, int, int]

_HEX = re.compile(r"#[0-9a-fA-F]{6}")


def parse_color(value: Any) -> Any:
    """Convierte `#rrggbb` en un `Color`; el resto de formatos los valida pydantic."""
    if isinstance(value, str):
        if not _HEX.fullmatch(value):
            raise ValueError("el color debe tener el formato #rrggbb")
        return tuple(bytes.fromhex(value[1:]))
    if isinstance(value, (list, tuple)) and not all(
        isinstance(c, int) and 0 <= c <= 255 for c in value
    ):
        raise ValueError("cada componente del color debe estar entre 0 y 255")
    return value


def to_hex(color: Color) -> str:
    return "#{:02x}{:02x}{:02x}".format(*color)


def scale(color: Color, factor: float) -> Color:
    """Oscurece un color (0 = negro, 1 = igual)."""
    f = min(1.0, max(0.0, factor))
    return (round(color[0] * f), round(color[1] * f), round(color[2] * f))


HexColor = Annotated[
    Color,
    BeforeValidator(parse_color),
    PlainSerializer(to_hex),
    WithJsonSchema({"type": "string", "format": "color"}),
]


class Layer:
    """Colores por tecla con transparencia. Lo que no se pinta es transparente."""

    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._cells: dict[KeyId, tuple[Color, float]] = {}
        self._flash: tuple[Color, float] | None = None

    def set(self, key: KeyId, color: Color, alpha: float = 1.0) -> None:
        a = min(1.0, max(0.0, alpha))
        if a == 0.0:
            self._cells.pop(key, None)
        else:
            self._cells[key] = (color, a)

    def fill(self, keys: Iterable[KeyId], color: Color) -> None:
        for key in keys:
            self.set(key, color)

    def bar(
        self, keys: Sequence[KeyId], fraction: float, on: Color, off: Color | None = None
    ) -> None:
        """Barra sobre `keys`. Sin `off`, la parte apagada queda transparente.

        Se redondea a la tecla más cercana, pero nunca parece vacía con algo de
        progreso ni llena antes de llegar al 100 %.
        """
        total = len(keys)
        if total == 0 or not math.isfinite(fraction):
            return
        f = min(1.0, max(0.0, fraction))
        lit = math.floor(f * total + 0.5)
        if f > 0:
            lit = max(1, lit)
        if f < 1:
            lit = min(max(total - 1, 0), lit)
        for i, key in enumerate(keys):
            if i < lit:
                self.set(key, on)
            elif off is not None:
                self.set(key, off)
            else:
                self._cells.pop(key, None)

    def flash(self, color: Color, duration_s: float = 0.4) -> None:
        """Destello de todo el teclado por encima de lo pintado en la capa."""
        self._flash = (color, self._clock() + duration_s)

    def clear(self) -> None:
        """Deja la capa transparente. No corta un destello en curso."""
        self._cells.clear()

    def cells(self) -> Mapping[KeyId, tuple[Color, float]]:
        return self._cells

    def active_flash(self, now: float) -> Color | None:
        if self._flash is not None and now >= self._flash[1]:
            self._flash = None
        return self._flash[0] if self._flash else None
