"""Carga, migración y guardado de `config.toml`."""

import tomllib
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import tomli_w
from pydantic import ValidationError

from keylume.config.schema import SCHEMA_VERSION, AppConfig

Document = dict[str, Any]


def _battery_on_numpad(document: Document) -> Document:
    """v1 → v2: la batería pasa al teclado numérico, con otros umbrales y amarillo."""
    modules = document.get("modules")
    battery = modules.get("battery") if isinstance(modules, dict) else None
    if isinstance(battery, dict):
        for name in ("medium_below", "low_below", "full_from"):
            battery.pop(name, None)
        if battery.get("medium_color") == "#ffa000":  # el naranja de fábrica anterior
            del battery["medium_color"]
    return document


# Versión de origen → función que sube el documento a la versión siguiente.
MIGRATIONS: dict[int, Callable[[Document], Document]] = {1: _battery_on_numpad}


class ConfigError(Exception):
    """El archivo no se puede leer o tiene valores no válidos."""


class ConfigStore:
    def __init__(self, path: Path, module_defaults: Mapping[str, Mapping[str, Any]]) -> None:
        self.path = path
        self._module_defaults = module_defaults

    def ensure_exists(self) -> None:
        """Primera ejecución: deja un archivo con todas las opciones a la vista."""
        if not self.path.exists():
            document = AppConfig().model_dump(mode="json")
            document["modules"] = {k: dict(v) for k, v in self._module_defaults.items()}
            self._write(document)

    def load(self) -> AppConfig:
        try:
            return AppConfig.model_validate(self._read())
        except ValidationError as exc:
            first = exc.errors()[0]
            where = ".".join(str(p) for p in first["loc"])
            raise ConfigError(f"{where}: {first['msg']}") from exc

    def update(self, section: Sequence[str], values: Mapping[str, Any]) -> None:
        """Cambia solo `values`, respetando el resto de lo que haya en el archivo.

        `section` es la ruta de la sección: `("core",)` o `("modules", "battery")`.
        """
        document = self._read()
        table = document
        for name in section:
            table = table.setdefault(name, {})
            if not isinstance(table, dict):
                raise ConfigError(f"{'.'.join(section)} no es una sección")
        if any(key not in table or table[key] != value for key, value in values.items()):
            table.update(values)
            self._write(document)

    def _read(self) -> Document:
        try:
            document = tomllib.loads(self.path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
            raise ConfigError(f"no se puede leer {self.path.name}: {exc}") from exc
        version = document.get("schema_version", SCHEMA_VERSION)
        if not isinstance(version, int) or version > SCHEMA_VERSION:
            raise ConfigError(f"schema_version {version!r} no soportada")
        while version < SCHEMA_VERSION:
            if version not in MIGRATIONS:
                raise ConfigError(f"schema_version {version} no soportada")
            document = MIGRATIONS[version](document)
            version += 1
            document["schema_version"] = version
        return document

    def _write(self, document: Document) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(tomli_w.dumps(document), encoding="utf-8", newline="\n")
            tmp.replace(self.path)
        except OSError as exc:
            raise ConfigError(f"no se puede guardar {self.path.name}: {exc}") from exc
