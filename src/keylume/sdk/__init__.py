"""API pública para módulos: es lo único de KeyLume que un módulo puede importar."""

from keylume.sdk.events import Event, EventHandler
from keylume.sdk.keys import FUNCTION_ROW, NUMBER_ROW, NUMPAD_DIGITS, KeyId
from keylume.sdk.layer import Color, HexColor, Layer, parse_color, scale, to_hex
from keylume.sdk.module import (
    Action,
    BatteryStatus,
    EventBus,
    HotkeyError,
    HotkeyService,
    KeyMapView,
    LockKey,
    Module,
    ModuleConfig,
    ModuleContext,
    Storage,
    SystemInfo,
    priority_field,
)

__all__ = [
    "FUNCTION_ROW",
    "NUMBER_ROW",
    "NUMPAD_DIGITS",
    "Action",
    "BatteryStatus",
    "Color",
    "Event",
    "EventBus",
    "EventHandler",
    "HexColor",
    "HotkeyError",
    "HotkeyService",
    "KeyId",
    "KeyMapView",
    "Layer",
    "LockKey",
    "Module",
    "ModuleConfig",
    "ModuleContext",
    "Storage",
    "SystemInfo",
    "parse_color",
    "priority_field",
    "scale",
    "to_hex",
]
