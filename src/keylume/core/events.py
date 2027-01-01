"""Bus de eventos interno. Todo ocurre en el bucle asyncio, sin hilos."""

import logging
from collections import defaultdict

from keylume.sdk.events import Event, EventHandler

log = logging.getLogger(__name__)


class Bus:
    def __init__(self) -> None:
        self._handlers: defaultdict[str, list[EventHandler]] = defaultdict(list)

    def subscribe(self, topic: str, handler: EventHandler) -> None:
        self._handlers[topic].append(handler)

    def unsubscribe(self, topic: str, handler: EventHandler) -> None:
        if handler in self._handlers[topic]:
            self._handlers[topic].remove(handler)

    def publish(self, event: Event) -> None:
        for handler in tuple(self._handlers[event.topic]):
            try:
                handler(event)
            except Exception:
                log.exception("Error en un receptor de %s", event.topic)
