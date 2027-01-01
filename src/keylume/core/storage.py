"""Datos que un módulo conserva entre arranques: un JSON pequeño por módulo."""

import json
import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)


class JsonStorage:
    """Sin ruta, solo recuerda en memoria. Un fallo de disco nunca para al módulo."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._data: dict[str, Any] = {}

    def load(self) -> dict[str, Any]:
        if self._path is not None and self._path.exists():
            try:
                data = json.loads(self._path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                log.warning("No se puede leer %s: %s", self._path.name, exc)
            else:
                self._data = data if isinstance(data, dict) else {}
        return dict(self._data)

    def save(self, data: Mapping[str, Any]) -> None:
        self._data = dict(data)
        if self._path is None:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._data), encoding="utf-8")
            tmp.replace(self._path)
        except OSError as exc:
            log.warning("No se puede guardar %s: %s", self._path.name, exc)
