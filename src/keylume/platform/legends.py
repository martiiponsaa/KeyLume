"""Letras que el idioma de teclado de Windows pone en cada posición física."""

import ctypes

from keylume.sdk import KeyId

_SCANCODE_TO_VIRTUAL_KEY = 1
_VIRTUAL_KEY_TO_CHAR = 2
# Solo las teclas cuya letra cambia con el idioma.
_SCANCODES: dict[KeyId, int] = {
    KeyId.GRAVE: 41,
    KeyId.MINUS: 12,
    KeyId.EQUALS: 13,
    **{KeyId(c): 16 + i for i, c in enumerate("QWERTYUIOP")},
    KeyId.LBRACKET: 26,
    KeyId.RBRACKET: 27,
    **{KeyId(c): 30 + i for i, c in enumerate("ASDFGHJKL")},
    KeyId.SEMICOLON: 39,
    KeyId.QUOTE: 40,
    KeyId.BACKSLASH: 43,
    KeyId.ISO_LT: 86,
    **{KeyId(c): 44 + i for i, c in enumerate("ZXCVBNM")},
    KeyId.COMMA: 51,
    KeyId.PERIOD: 52,
    KeyId.SLASH: 53,
}


def local_legends() -> dict[KeyId, str]:
    user32 = ctypes.windll.user32
    legends: dict[KeyId, str] = {}
    for key, scancode in _SCANCODES.items():
        virtual_key = user32.MapVirtualKeyW(scancode, _SCANCODE_TO_VIRTUAL_KEY)
        char = user32.MapVirtualKeyW(virtual_key, _VIRTUAL_KEY_TO_CHAR) & 0xFFFF
        if char > 32:
            legends[key] = chr(char).upper()
    return legends
