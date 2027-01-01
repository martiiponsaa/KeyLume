"""Ciclo de vida de los módulos: alta, arranque, parada, fallos y configuración."""

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from keylume.core.compositor import Compositor
from keylume.core.events import Bus
from keylume.core.storage import JsonStorage
from keylume.sdk.events import Event, EventHandler
from keylume.sdk.layer import Layer
from keylume.sdk.module import HotkeyService, Module, ModuleConfig, ModuleContext, SystemInfo

log = logging.getLogger(__name__)

AnyModule = Module[Any]


class ModuleState(StrEnum):
    STOPPED = "stopped"
    RUNNING = "running"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class ModuleInfo:
    id: str
    name: str
    version: str
    state: ModuleState
    summary: str = ""
    notice: str = ""


class _ModuleEvents:
    """Vista del bus para un módulo: aísla sus fallos y recuerda qué liberar."""

    def __init__(self, bus: Bus, on_error: Callable[[], None]) -> None:
        self._bus = bus
        self._on_error = on_error
        self._subscriptions: list[tuple[str, EventHandler]] = []

    def subscribe(self, topic: str, handler: EventHandler) -> None:
        def guarded(event: Event) -> None:
            try:
                handler(event)
            except Exception:
                self._on_error()

        self._bus.subscribe(topic, guarded)
        self._subscriptions.append((topic, guarded))

    def publish(self, event: Event) -> None:
        self._bus.publish(event)

    def release(self) -> None:
        for topic, handler in self._subscriptions:
            self._bus.unsubscribe(topic, handler)
        self._subscriptions.clear()


class _ModuleHotkeys:
    """Vista de los atajos para un módulo, con los nombres en su propio espacio."""

    def __init__(self, service: HotkeyService, owner: str, on_error: Callable[[], None]) -> None:
        self._service = service
        self._owner = owner
        self._on_error = on_error
        self._names: set[str] = set()

    def register(self, name: str, combo: str, callback: Callable[[], None]) -> None:
        def guarded() -> None:
            # Una pulsación puede llegar cuando el módulo ya se ha parado.
            if name not in self._names:
                return
            try:
                callback()
            except Exception:
                self._on_error()

        self._service.register(f"{self._owner}.{name}", combo, guarded)
        self._names.add(name)

    def unregister(self, name: str) -> None:
        if name in self._names:
            self._names.discard(name)
            self._service.unregister(f"{self._owner}.{name}")

    def release(self) -> None:
        for name in tuple(self._names):
            self.unregister(name)


@dataclass(slots=True)
class _Slot:
    cls: type[AnyModule]
    config: ModuleConfig
    state: ModuleState = ModuleState.STOPPED
    instance: AnyModule | None = None
    events: _ModuleEvents | None = None
    hotkeys: _ModuleHotkeys | None = None


class Registry:
    def __init__(
        self,
        modules: Sequence[type[AnyModule]],
        compositor: Compositor,
        bus: Bus,
        hotkeys: HotkeyService,
        system: SystemInfo,
        clock: Callable[[], float],
        on_change: Callable[[], None] | None = None,
        state_dir: Path | None = None,
    ) -> None:
        self._compositor = compositor
        self._bus = bus
        self._hotkeys = hotkeys
        self._system = system
        self._clock = clock
        self._on_change = on_change or (lambda: None)
        self._storages = {
            cls.id: JsonStorage(state_dir / f"{cls.id}.json" if state_dir else None)
            for cls in modules
        }
        self._slots = {cls.id: _Slot(cls, cls.Config()) for cls in modules}

    def infos(self) -> list[ModuleInfo]:
        return [self._info(slot) for slot in self._slots.values()]

    def _info(self, slot: _Slot) -> ModuleInfo:
        summary = notice = ""
        if slot.instance is not None and slot.state is ModuleState.RUNNING:
            try:
                summary, notice = slot.instance.summary(), slot.instance.notice
            except Exception:
                self._fail(slot)
        return ModuleInfo(slot.cls.id, slot.cls.name, slot.cls.version, slot.state, summary, notice)

    def module_class(self, module_id: str) -> type[AnyModule]:
        return self._slots[module_id].cls

    def config(self, module_id: str) -> ModuleConfig:
        return self._slots[module_id].config

    async def set_config(self, module_id: str, config: ModuleConfig) -> None:
        await self._reconfigure(self._slots[module_id], config)

    def is_running(self, module_id: str) -> bool:
        return self._slots[module_id].state is ModuleState.RUNNING

    def __contains__(self, module_id: object) -> bool:
        return module_id in self._slots

    async def apply_config(self, raw: Mapping[str, Mapping[str, Any]]) -> list[str]:
        """Valida y aplica la configuración de todos los módulos.

        Devuelve los problemas encontrados. Una sección no válida no se aplica: el
        módulo conserva la configuración que tenía (la de por defecto al arrancar).
        """
        problems = [f"módulo desconocido: {name}" for name in raw if name not in self._slots]
        for module_id, slot in self._slots.items():
            try:
                config = slot.cls.Config.model_validate(dict(raw.get(module_id, {})))
            except ValidationError as exc:
                first = exc.errors()[0]
                where = ".".join(str(p) for p in (module_id, *first["loc"]))
                problems.append(f"{where}: {first['msg']}")
                config = slot.config
            await self._reconfigure(slot, config)
        return problems

    async def set_enabled(self, module_id: str, enabled: bool) -> None:
        slot = self._slots[module_id]
        await self._reconfigure(slot, slot.config.model_copy(update={"enabled": enabled}))

    async def stop_all(self) -> None:
        for slot in self._slots.values():
            await self._stop(slot)

    def tick(self, now: float) -> None:
        for slot in self._slots.values():
            if slot.instance is not None and slot.state is ModuleState.RUNNING:
                try:
                    slot.instance.tick(now)
                except Exception:
                    self._fail(slot)

    async def _reconfigure(self, slot: _Slot, config: ModuleConfig) -> None:
        changed = config != slot.config
        slot.config = config
        if not config.enabled:
            await self._stop(slot)
        elif slot.state is not ModuleState.RUNNING:
            await self._stop(slot)  # limpia los restos de un fallo anterior
            await self._start(slot)
        elif changed and slot.instance is not None:
            self._compositor.set_priority(slot.cls.id, config.priority)
            try:
                slot.instance.on_config_changed(config)
            except Exception:
                self._fail(slot)

    async def _start(self, slot: _Slot) -> None:
        module_id = slot.cls.id

        def fail() -> None:
            self._fail(slot)

        layer = Layer(self._clock)
        slot.events = _ModuleEvents(self._bus, fail)
        slot.hotkeys = _ModuleHotkeys(self._hotkeys, module_id, fail)
        ctx = ModuleContext(
            layer=layer,
            keys=self._compositor.keymap,
            events=slot.events,
            hotkeys=slot.hotkeys,
            system=self._system,
            storage=self._storages[module_id],
            clock=self._clock,
            log=logging.getLogger(f"keylume.modules.{module_id}"),
        )
        self._compositor.add(module_id, layer, slot.config.priority)
        slot.state = ModuleState.RUNNING
        try:
            instance = slot.cls(ctx, slot.config)
            await instance.start()
        except Exception:
            self._fail(slot)
            return
        slot.instance = instance  # desde aquí recibe ticks
        log.info("Módulo %s activado", module_id)
        self._on_change()

    async def _stop(self, slot: _Slot) -> None:
        if slot.state is ModuleState.STOPPED:
            return
        instance, slot.instance = slot.instance, None
        slot.state = ModuleState.STOPPED
        self._release(slot)
        if instance is not None:
            try:
                await instance.stop()
            except Exception:
                log.exception("Error al parar el módulo %s", slot.cls.id)
        log.info("Módulo %s desactivado", slot.cls.id)
        self._on_change()

    def _fail(self, slot: _Slot) -> None:
        """Aparta un módulo que ha lanzado una excepción; el resto sigue.

        Su `stop()` se ejecuta después, al reactivarlo o al cerrar la app.
        """
        if slot.state is not ModuleState.RUNNING:
            return
        log.exception("El módulo %s ha fallado y se desactiva", slot.cls.id)
        slot.state = ModuleState.FAILED
        self._release(slot)
        self._on_change()

    def _release(self, slot: _Slot) -> None:
        self._compositor.remove(slot.cls.id)
        if slot.events is not None:
            slot.events.release()
        if slot.hotkeys is not None:
            slot.hotkeys.release()
