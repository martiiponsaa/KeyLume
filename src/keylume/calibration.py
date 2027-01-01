"""Calibración: recorre las celdas de la cuadrícula y apunta qué tecla enciende cada una.

Las teclas las lee la ventana mientras tiene el foco, sin hooks globales.
"""

from keylume.core.frame import GRID, Cell, Frame
from keylume.core.keymap import KeyMap
from keylume.sdk.keys import KeyId
from keylume.sdk.layer import Color

WHITE: Color = (255, 255, 255)
BLACK: Color = (0, 0, 0)

# `KeyboardEvent.code` de la ventana → posición física. No depende del idioma del teclado.
KEY_CODES: dict[str, KeyId] = {
    **{f"Key{c}": KeyId(c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"},
    **{f"Digit{n}": KeyId(str(n)) for n in range(10)},
    **{f"Numpad{n}": KeyId(f"NUM_{n}") for n in range(10)},
    **{f"F{n}": KeyId(f"F{n}") for n in range(1, 13)},
    "Escape": KeyId.ESC,
    "PrintScreen": KeyId.PRINT_SCREEN,
    "ScrollLock": KeyId.SCROLL_LOCK,
    "Pause": KeyId.PAUSE,
    "Insert": KeyId.INSERT,
    "Delete": KeyId.DELETE,
    "Home": KeyId.HOME,
    "End": KeyId.END,
    "PageUp": KeyId.PAGE_UP,
    "PageDown": KeyId.PAGE_DOWN,
    "Backquote": KeyId.GRAVE,
    "Minus": KeyId.MINUS,
    "Equal": KeyId.EQUALS,
    "Backspace": KeyId.BACKSPACE,
    "Tab": KeyId.TAB,
    "BracketLeft": KeyId.LBRACKET,
    "BracketRight": KeyId.RBRACKET,
    "Enter": KeyId.ENTER,
    "CapsLock": KeyId.CAPS_LOCK,
    "Semicolon": KeyId.SEMICOLON,
    "Quote": KeyId.QUOTE,
    "Backslash": KeyId.BACKSLASH,
    "ShiftLeft": KeyId.LSHIFT,
    "IntlBackslash": KeyId.ISO_LT,
    "Comma": KeyId.COMMA,
    "Period": KeyId.PERIOD,
    "Slash": KeyId.SLASH,
    "ShiftRight": KeyId.RSHIFT,
    "ControlLeft": KeyId.LCTRL,
    "MetaLeft": KeyId.LWIN,
    "AltLeft": KeyId.LALT,
    "Space": KeyId.SPACE,
    "AltRight": KeyId.RALT,
    "MetaRight": KeyId.RWIN,
    "ContextMenu": KeyId.MENU,
    "ControlRight": KeyId.RCTRL,
    "ArrowUp": KeyId.UP,
    "ArrowDown": KeyId.DOWN,
    "ArrowLeft": KeyId.LEFT,
    "ArrowRight": KeyId.RIGHT,
    "NumLock": KeyId.NUM_LOCK,
    "NumpadDivide": KeyId.NUM_DIVIDE,
    "NumpadMultiply": KeyId.NUM_MULTIPLY,
    "NumpadSubtract": KeyId.NUM_MINUS,
    "NumpadAdd": KeyId.NUM_PLUS,
    "NumpadEnter": KeyId.NUM_ENTER,
    "NumpadDecimal": KeyId.NUM_PERIOD,
}


class CalibrationSession:
    """Estado del recorrido por las celdas, sin interfaz."""

    def __init__(self) -> None:
        width, height = GRID
        self.cells: list[Cell] = [(x, y) for y in range(height) for x in range(width)]
        self._answers: list[KeyId | None] = []

    @property
    def position(self) -> int:
        return len(self._answers)

    @property
    def finished(self) -> bool:
        return self.position >= len(self.cells)

    @property
    def assigned(self) -> set[KeyId]:
        return {key for key in self._answers if key is not None}

    def answer(self, key: KeyId | None) -> None:
        """`None` = no se enciende ninguna tecla."""
        if not self.finished:
            self._answers.append(key)

    def back(self) -> None:
        if self._answers:
            self._answers.pop()

    def frame(self) -> Frame:
        pixels = [BLACK] * len(self.cells)
        pixels[self.position] = WHITE
        return Frame(tuple(pixels))

    def to_keymap(self) -> KeyMap:
        cells: dict[KeyId, tuple[Cell, ...]] = {}
        for cell, key in zip(self.cells, self._answers, strict=False):
            if key is not None:
                cells[key] = (*cells.get(key, ()), cell)
        return KeyMap(cells, calibrated=True)
