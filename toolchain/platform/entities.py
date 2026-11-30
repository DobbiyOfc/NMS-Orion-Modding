"""Pilar 7: Persistent Entity / Construct Registry & Finite State Machine (OrionEntities).

Unlocks Artificial Megafauna and autonomous entity mods:
- Anti-duplication UUID registry synced with OrionPersist SQLite
- Complete Finite State Machine (Idle, Following, Roaming, Working, Returning, Charging, Defending, Inactive)
- Energy drain, low-energy auto-return, recharge rate, locomotion interpolation, and entity inventory
- Pluggable live bridge for cGcCreatureManager / cGcPet / Exocraft AI
"""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Optional

from .persist import OrionPersist


class ConstructState(str, Enum):
    IDLE = "Idle"
    FOLLOWING = "Following"
    ROAMING = "Roaming"
    WORKING = "Working"
    RETURNING = "Returning"
    CHARGING = "Charging"
    DEFENDING = "Defending"
    INACTIVE = "Inactive"


@dataclass
class ConstructSpec:
    entity_uuid: str
    mod_id: str
    entity_class: str          # Colossus | Predator | Excavator | Sentinel | custom
    species_seed: str
    planet_id: str
    pos: tuple[float, float, float] = (0.0, 0.0, 0.0)
    home_pos: tuple[float, float, float] = (0.0, 0.0, 0.0)
    scale: float = 1.0
    energy: float = 100.0
    max_energy: float = 100.0
    move_speed: float = 6.0
    drain_move_per_sec: float = 0.5
    drain_work_per_sec: float = 1.2
    recharge_per_sec: float = 8.0
    low_energy_threshold: float = 15.0
    state: ConstructState = ConstructState.IDLE
    assigned_job: str = ""
    inventory: list[dict[str, Any]] = field(default_factory=list)
    components: list[str] = field(default_factory=list)

    def to_persist_dict(self) -> dict[str, Any]:
        return {
            "entity_uuid": self.entity_uuid,
            "mod_id": self.mod_id,
            "entity_class": self.entity_class,
            "species_seed": self.species_seed,
            "planet_id": self.planet_id,
            "pos": self.pos,
            "home_pos": self.home_pos,
            "scale": self.scale,
            "energy": self.energy,
            "max_energy": self.max_energy,
            "ai_state": self.state.value,
            "assigned_job": self.assigned_job,
            "inventory": self.inventory,
            "components": self.components,
        }


def _step_toward(cur: tuple[float, float, float], dst: tuple[float, float, float], max_step: float) -> tuple[tuple[float, float, float], float]:
    dx, dy, dz = dst[0] - cur[0], dst[1] - cur[1], dst[2] - cur[2]
    dist = math.sqrt(dx * dx + dy * dy + dz * dz)
    if dist <= max_step or dist < 1e-4:
        return dst, 0.0
    ratio = max_step / dist
    return (cur[0] + dx * ratio, cur[1] + dy * ratio, cur[2] + dz * ratio), dist - max_step


class OrionEntities:
    """Manages persistent autonomous entities/constructs with anti-duplication and FSM AI."""

    def __init__(self, persist: OrionPersist) -> None:
        self.persist = persist
        self._active: dict[str, ConstructSpec] = {}
        self._spawned_handles: dict[str, Any] = {}
        self._job_handlers: dict[str, Callable[[ConstructSpec, float], None]] = {}

    def register_job_handler(self, job_name: str, handler: Callable[[ConstructSpec, float], None]) -> None:
        self._job_handlers[job_name] = handler

    def create_construct(
        self,
        mod_id: str,
        entity_class: str,
        species_seed: str,
        planet_id: str,
        pos: tuple[float, float, float],
        scale: float = 1.0,
        max_energy: float = 100.0,
        components: Optional[list[str]] = None,
    ) -> ConstructSpec:
        euuid = f"cst_{entity_class.lower()}_{uuid.uuid4().hex[:10]}"
        spec = ConstructSpec(
            entity_uuid=euuid,
            mod_id=mod_id,
            entity_class=entity_class,
            species_seed=species_seed,
            planet_id=planet_id,
            pos=pos,
            home_pos=pos,
            scale=scale,
            energy=max_energy,
            max_energy=max_energy,
            components=list(components or []),
        )
        self._active[euuid] = spec
        self.persist.upsert_entity(spec.to_persist_dict())
        return spec

    def restore_planet_entities(self, mod_id: str, planet_id: str) -> list[ConstructSpec]:
        """Load persisted entities for planet_id without duplicating already-active UUIDs."""
        restored: list[ConstructSpec] = []
        for row in self.persist.list_entities(mod_id, planet_id):
            euuid = row["entity_uuid"]
            if euuid in self._active:
                restored.append(self._active[euuid])
                continue
            spec = ConstructSpec(
                entity_uuid=euuid,
                mod_id=row["mod_id"],
                entity_class=row["entity_class"],
                species_seed=row["species_seed"],
                planet_id=row["planet_id"],
                pos=row["pos"],
                home_pos=row["home_pos"],
                scale=row["scale"],
                energy=row["energy"],
                max_energy=row["max_energy"],
                state=ConstructState(row["ai_state"]),
                assigned_job=row["assigned_job"],
                inventory=row["inventory"],
                components=row["components"],
            )
            self._active[euuid] = spec
            restored.append(spec)
        return restored

    def command(self, entity_uuid: str, new_state: ConstructState, job: Optional[str] = None) -> ConstructSpec:
        spec = self._active[entity_uuid]
        spec.state = new_state
        if job is not None:
            spec.assigned_job = job
        self.persist.upsert_entity(spec.to_persist_dict())
        return spec

    def tick_entity(
        self,
        entity_uuid: str,
        dt: float,
        player_pos: tuple[float, float, float] = (0.0, 0.0, 0.0),
        threat_pos: Optional[tuple[float, float, float]] = None,
    ) -> ConstructSpec:
        spec = self._active[entity_uuid]
        if dt <= 0.0:
            return spec

        # Energy depleted -> Inactive
        if spec.energy <= 0.0 and spec.state != ConstructState.CHARGING:
            spec.energy = 0.0
            spec.state = ConstructState.INACTIVE
            self.persist.upsert_entity(spec.to_persist_dict())
            return spec

        # Low energy -> auto-return to home/charging station
        if spec.energy <= spec.low_energy_threshold and spec.state in (
            ConstructState.WORKING, ConstructState.ROAMING, ConstructState.FOLLOWING
        ):
            spec.state = ConstructState.RETURNING

        # Threat reaction for Defender / Predator when not charging/inactive
        if threat_pos is not None and spec.entity_class.lower() == "predator" and spec.state in (
            ConstructState.IDLE, ConstructState.FOLLOWING, ConstructState.ROAMING
        ):
            spec.state = ConstructState.DEFENDING

        if spec.state == ConstructState.FOLLOWING:
            spec.pos, _ = _step_toward(spec.pos, player_pos, spec.move_speed * dt)
            spec.energy = max(0.0, spec.energy - spec.drain_move_per_sec * dt)
        elif spec.state == ConstructState.RETURNING:
            spec.pos, rem = _step_toward(spec.pos, spec.home_pos, spec.move_speed * dt)
            spec.energy = max(0.0, spec.energy - spec.drain_move_per_sec * dt)
            if rem <= 0.5:
                spec.state = ConstructState.CHARGING
        elif spec.state == ConstructState.CHARGING:
            spec.energy = min(spec.max_energy, spec.energy + spec.recharge_per_sec * dt)
            if spec.energy >= spec.max_energy * 0.95:
                spec.state = ConstructState.WORKING if spec.assigned_job else ConstructState.IDLE
        elif spec.state == ConstructState.WORKING:
            spec.energy = max(0.0, spec.energy - spec.drain_work_per_sec * dt)
            handler = self._job_handlers.get(spec.assigned_job)
            if handler:
                handler(spec, dt)
        elif spec.state == ConstructState.DEFENDING:
            if threat_pos is not None:
                spec.pos, _ = _step_toward(spec.pos, threat_pos, spec.move_speed * 1.25 * dt)
                spec.energy = max(0.0, spec.energy - spec.drain_work_per_sec * dt)
            else:
                spec.state = ConstructState.IDLE
        elif spec.state == ConstructState.ROAMING:
            spec.energy = max(0.0, spec.energy - spec.drain_move_per_sec * 0.5 * dt)

        self.persist.upsert_entity(spec.to_persist_dict())
        return spec
