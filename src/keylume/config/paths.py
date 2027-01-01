"""Carpetas de datos del usuario, siempre fuera del directorio de instalación."""

import os
from dataclasses import dataclass
from pathlib import Path

import platformdirs

HOME_VARIABLE = "KEYLUME_HOME"  # para pruebas: aísla todos los datos en una carpeta


@dataclass(frozen=True, slots=True)
class AppPaths:
    roaming: Path
    local: Path

    @classmethod
    def resolve(cls) -> "AppPaths":
        if home := os.environ.get(HOME_VARIABLE):
            return cls(Path(home) / "roaming", Path(home) / "local")
        return cls(
            platformdirs.user_data_path("KeyLume", appauthor=False, roaming=True),
            platformdirs.user_data_path("KeyLume", appauthor=False),
        )

    @property
    def config(self) -> Path:
        return self.roaming / "config.toml"

    @property
    def keymap(self) -> Path:
        return self.roaming / "keymap.json"

    @property
    def log(self) -> Path:
        return self.local / "logs" / "keylume.log"

    @property
    def module_state(self) -> Path:
        return self.local / "state"

    @property
    def api_info(self) -> Path:
        return self.local / "api.json"
