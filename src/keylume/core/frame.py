"""Fotograma: lo que el núcleo entrega a un backend."""

from dataclasses import dataclass

from keylume.sdk.layer import Color

GRID: tuple[int, int] = (22, 6)

Cell = tuple[int, int]


@dataclass(frozen=True, slots=True)
class Frame:
    """Cuadrícula de colores, fila a fila desde arriba a la izquierda.

    `None` en `pixels` significa "nadie pinta nada": el backend debe devolver el
    teclado al perfil del usuario.
    """

    pixels: tuple[Color, ...] | None

    @property
    def is_empty(self) -> bool:
        return self.pixels is None


EMPTY_FRAME = Frame(None)
