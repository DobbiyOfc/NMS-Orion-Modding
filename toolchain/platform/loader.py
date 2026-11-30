"""Pilar 1: Multi-Mod Runtime Loader & Standardized Event Bus (OrionLoader).

Reads mods_manifest.json, dynamically loads enabled mod plugins from mods_projects/,
and dispatches clean lifecycle events:
- on_boot(ctx)
- on_save_loaded(ctx, slot_id)
- on_save_written(ctx, slot_id)
- on_planet_enter(ctx, planet_addr)
- on_planet_exit(ctx, planet_addr)
- on_tick(ctx, dt)
- on_machine_interact(ctx, machine_type, machine_uuid, world_pos)
"""

from __future__ import annotations

import importlib.util
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from toolchain.ui_tokens.config import ORION_ROOT
from .inventory import OrionInventory
from .persist import OrionPersist
from .universe import PlanetAddress

ROOT = ORION_ROOT
DEFAULT_MANIFEST = ROOT / "mods_projects" / "mods_manifest.json"


class OrionEventBus:
    def __init__(self) -> None:
        self._listeners: dict[str, list[Callable[..., Any]]] = {}

    def on(self, event_name: str, handler: Callable[..., Any]) -> None:
        self._listeners.setdefault(event_name, []).append(handler)

    def emit(self, event_name: str, *args: Any, **kwargs: Any) -> int:
        handlers = self._listeners.get(event_name, [])
        called = 0
        for h in handlers:
            h(*args, **kwargs)
            called += 1
        return called


@dataclass
class OrionContext:
    bus: OrionEventBus
    persist: OrionPersist
    inventory: OrionInventory
    current_planet: Optional[PlanetAddress] = None
    services: dict[str, Any] = field(default_factory=dict)


class OrionModPlugin:
    """Base class for any mod built on Orion Platform v3."""

    mod_id: str = "unnamed_mod"
    version: str = "0.1.0"

    def on_boot(self, ctx: OrionContext) -> None:
        pass

    def on_save_loaded(self, ctx: OrionContext, slot_id: int) -> None:
        pass

    def on_planet_enter(self, ctx: OrionContext, planet: PlanetAddress) -> None:
        pass

    def on_planet_exit(self, ctx: OrionContext, planet: PlanetAddress) -> None:
        pass

    def on_tick(self, ctx: OrionContext, dt: float) -> None:
        pass

    def on_machine_interact(self, ctx: OrionContext, machine_type: str, machine_uuid: str, world_pos: tuple[float, float, float]) -> None:
        pass


class OrionLoader:
    def __init__(self, manifest_path: Path = DEFAULT_MANIFEST, persist: Optional[OrionPersist] = None, inventory: Optional[OrionInventory] = None) -> None:
        self.manifest_path = manifest_path
        self.bus = OrionEventBus()
        self.ctx = OrionContext(
            bus=self.bus,
            persist=persist or OrionPersist(save_slot=0),
            inventory=inventory or OrionInventory(),
        )
        self.plugins: list[OrionModPlugin] = []
        self._last_tick_ts = time.monotonic()

    def register_plugin(self, plugin: OrionModPlugin) -> None:
        self.plugins.append(plugin)
        self.bus.on("on_boot", plugin.on_boot)
        self.bus.on("on_save_loaded", plugin.on_save_loaded)
        self.bus.on("on_planet_enter", plugin.on_planet_enter)
        self.bus.on("on_planet_exit", plugin.on_planet_exit)
        self.bus.on("on_tick", plugin.on_tick)
        self.bus.on("on_machine_interact", plugin.on_machine_interact)

    def load_from_manifest(self) -> list[str]:
        if not self.manifest_path.exists():
            return []
        data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        loaded: list[str] = []
        for entry in data.get("mods", []):
            if not entry.get("enabled", True):
                continue
            mod_file = ROOT / entry["entry"]
            if not mod_file.exists():
                continue
            spec = importlib.util.spec_from_file_location(entry["id"], str(mod_file))
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                factory = getattr(mod, "create_plugin", None)
                if callable(factory):
                    plugin = factory()
                    self.register_plugin(plugin)
                    loaded.append(entry["id"])
        return loaded

    def boot(self) -> None:
        self.bus.emit("on_boot", self.ctx)

    def set_planet(self, planet: Optional[PlanetAddress]) -> None:
        prev = self.ctx.current_planet
        if prev == planet:
            return
        if prev is not None:
            self.bus.emit("on_planet_exit", self.ctx, prev)
        self.ctx.current_planet = planet
        if planet is not None:
            self.bus.emit("on_planet_enter", self.ctx, planet)

    def tick(self, dt: Optional[float] = None) -> None:
        now = time.monotonic()
        if dt is None:
            dt = max(0.0, min(1.0, now - self._last_tick_ts))
        self._last_tick_ts = now
        self.bus.emit("on_tick", self.ctx, dt)

    def dispatch_machine_interact(self, machine_type: str, machine_uuid: str, world_pos: tuple[float, float, float]) -> None:
        self.bus.emit("on_machine_interact", self.ctx, machine_type, machine_uuid, world_pos)

