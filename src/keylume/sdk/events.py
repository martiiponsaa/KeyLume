"""Eventos que circulan por el bus interno."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class Event:
    """Mensaje con un tema (`progress.update`) y datos simples."""

    topic: str
    data: Mapping[str, Any] = field(default_factory=dict)


EventHandler = Callable[[Event], None]
