"""Dibujo del icono: un teclado pequeño con una barra encendida."""

from PIL import Image, ImageDraw

from keylume.sdk import Color

_ON: tuple[Color, ...] = ((0, 200, 255), (0, 220, 160), (255, 160, 0))
_OFF: Color = (110, 110, 110)


def draw_icon(active: bool, size: int = 64) -> Image.Image:
    """En color cuando hay conexión con el teclado y en gris cuando no."""
    image = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((8, 40, 248, 216), radius=32, fill=(32, 34, 40, 255))
    for row in range(3):
        for column in range(4):
            x, y = 28 + column * 52, 60 + row * 48
            lit = row == 0 or column < 3 - row
            color = (_ON[row] if active else _OFF) if lit else (62, 66, 76)
            draw.rounded_rectangle((x, y, x + 42, y + 38), radius=9, fill=(*color, 255))
    return image.resize((size, size), Image.Resampling.LANCZOS)
