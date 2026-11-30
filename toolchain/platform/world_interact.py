"""Pilar 3: Interactive World Machines & Base Power Bridge (OrionWorldInteract).

Provides:
- Declarative registry of custom buildable interactive machines (Planetary Core,
  Atmospheric Processor, Bio-Assembly Chamber, etc.)
- Base power network snapshot & validation (online / unpowered / insufficient)
- Interaction routing (cGcInteractionComponent -> on_machine_interact -> native UI)
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from .persist import OrionPersist


@dataclass
class BasePowerState:
    available_kp: float = 0.0
    consumed_kp: float = 0.0

    @property
    def net_kp(self) -> float:
        return self.available_kp - self.consumed_kp

    @property
    def is_powered(self) -> bool:
        return self.available_kp > 0.0 and self.net_kp >= 0.0


@dataclass
class MachineDefinition:
    machine_type: str
    display_name: str
    interaction_id: str
    power_draw_kp: float = 50.0
    build_costs: dict[str, int] = field(default_factory=dict)
    scene_path: str = ""
    on_interact: Optional[Callable[[dict[str, Any]], None]] = None


class OrionWorldInteract:
    """Manages buildable custom machines, world coordinates, base power, and E-key interactions."""

    def __init__(self, persist: OrionPersist) -> None:
        self.persist = persist
        self._defs: dict[str, MachineDefinition] = {}
        self._by_interaction_id: dict[str, MachineDefinition] = {}
        self._power_overrides: dict[str, BasePowerState] = {}

    def register_machine_type(self, spec: MachineDefinition) -> None:
        self._defs[spec.machine_type] = spec
        self._by_interaction_id[spec.interaction_id] = spec

    def place_machine(
        self,
        mod_id: str,
        machine_type: str,
        planet_id: str,
        pos: tuple[float, float, float],
        level: int = 1,
        config: Optional[dict[str, Any]] = None,
    ) -> str:
        if machine_type not in self._defs:
            raise KeyError(f"Unregistered machine_type: {machine_type}")
        muuid = f"{machine_type.lower()}_{uuid.uuid4().hex[:10]}"
        pwr = self.get_planet_power_state(mod_id, planet_id)
        self.persist.upsert_machine(
            muuid, mod_id, machine_type, planet_id, pos,
            level=level, powered=pwr.is_powered, config=config,
        )
        return muuid

    def set_planet_power_supply(self, planet_id: str, available_kp: float) -> None:
        st = self._power_overrides.setdefault(planet_id, BasePowerState())
        st.available_kp = float(available_kp)

    def get_planet_power_state(self, mod_id: str, planet_id: str) -> BasePowerState:
        machines = self.persist.list_machines(mod_id, planet_id)
        consumed = 0.0
        for m in machines:
            spec = self._defs.get(m["machine_type"])
            if spec:
                consumed += spec.power_draw_kp * max(1, int(m.get("level", 1)))
        base = self._power_overrides.get(planet_id, BasePowerState(available_kp=0.0))
        return BasePowerState(available_kp=base.available_kp, consumed_kp=consumed)

    def handle_interaction(self, mod_id: str, interaction_id: str, planet_id: str, world_pos: tuple[float, float, float]) -> Optional[dict[str, Any]]:
        """Route an E-key interaction from cGcInteractionComponent to the nearest registered machine."""
        spec = self._by_interaction_id.get(interaction_id)
        if spec is None:
            return None
        machines = [
            m for m in self.persist.list_machines(mod_id, planet_id)
            if m["machine_type"] == spec.machine_type
        ]
        target = None
        best_d2 = float("inf")
        for m in machines:
            dx = m["pos_x"] - world_pos[0]
            dy = m["pos_y"] - world_pos[1]
            dz = m["pos_z"] - world_pos[2]
            d2 = dx * dx + dy * dy + dz * dz
            if d2 < best_d2:
                best_d2 = d2
                target = m
        if target is None:
            # Auto-register if built via native build menu before SDK tracked it
            muuid = self.place_machine(mod_id, spec.machine_type, planet_id, world_pos)
            target = next(m for m in self.persist.list_machines(mod_id, planet_id) if m["machine_uuid"] == muuid)
        if spec.on_interact:
            spec.on_interact(target)
        return target
