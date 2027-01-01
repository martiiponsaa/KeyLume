"""Mapa de teclas: KeyId → celdas (x, y) de la cuadrícula 22×6."""

import json
from collections.abc import Mapping
from importlib.resources import files
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from keylume.core.frame import GRID, Cell
from keylume.sdk.keys import KeyId

DEFAULT_MODEL = "msi-stealth-16-a13v"


class KeyMapError(Exception):
    """El archivo del mapa no existe o no es válido."""


class _KeyMapFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: str
    calibrated: bool = False
    grid: tuple[int, int] = GRID
    keys: dict[
        KeyId,
        list[
            tuple[
                Annotated[int, Field(ge=0, lt=GRID[0])],
                Annotated[int, Field(ge=0, lt=GRID[1])],
            ]
        ],
    ]


class KeyMap:
    """Una tecla ancha puede ocupar varias celdas; se pintan todas."""

    def __init__(
        self,
        cells: Mapping[KeyId, tuple[Cell, ...]],
        model: str = DEFAULT_MODEL,
        calibrated: bool = False,
    ) -> None:
        self._cells = dict(cells)
        self.model = model
        self.calibrated = calibrated

    def __contains__(self, key: object) -> bool:
        return key in self._cells

    def keys(self) -> tuple[KeyId, ...]:
        return tuple(self._cells)

    def cells(self, key: KeyId) -> tuple[Cell, ...]:
        return self._cells.get(key, ())

    @classmethod
    def from_json(cls, text: str) -> "KeyMap":
        try:
            data = _KeyMapFile.model_validate_json(text)
        except ValidationError as exc:
            raise KeyMapError(f"mapa de teclas no válido: {exc}") from exc
        if data.grid != GRID:
            raise KeyMapError(f"cuadrícula no soportada: {data.grid}")
        return cls({k: tuple(v) for k, v in data.keys.items()}, data.model, data.calibrated)

    @classmethod
    def load(cls, path: Path) -> "KeyMap":
        try:
            return cls.from_json(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError) as exc:
            raise KeyMapError(f"no se puede leer {path}: {exc}") from exc

    @classmethod
    def default(cls) -> "KeyMap":
        resource = files("keylume") / "assets" / "keymaps" / f"{DEFAULT_MODEL}.json"
        return cls.from_json(resource.read_text(encoding="utf-8"))

    def to_json(self) -> str:
        rows = ",\n".join(
            f"    {json.dumps(key.value)}: {json.dumps([list(c) for c in cells])}"
            for key, cells in self._cells.items()
        )
        return (
            f'{{\n  "model": {json.dumps(self.model)},\n'
            f'  "calibrated": {json.dumps(self.calibrated)},\n'
            f'  "grid": {json.dumps(list(GRID))},\n'
            f'  "keys": {{\n{rows}\n  }}\n}}\n'
        )

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(self.to_json(), encoding="utf-8", newline="\n")
        tmp.replace(path)
