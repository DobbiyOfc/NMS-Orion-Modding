"""Phase 4: Advanced 3D Actor Archetypes (EnemyActor, DroidActor, PetActor) & ActorsManager.

Connects OrionEntities (persistent FSM + SQLite), AnimController, MaterialBuilder,
and OrionAssetPipeline to let modders build custom enemies, sci-fi autonomous droids,
and bespoke companions/pets with full 3D assets, animations, combat, and persistence.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from toolchain.platform.anim_controller import AnimController
from toolchain.platform.asset_pipeline import OrionAssetPipeline
from toolchain.platform.entities import OrionEntities, ConstructSpec, ConstructState
from toolchain.platform.persist import OrionPersist
from toolchain.platform.shader_lab import MaterialBuilder


def _dist3(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


@dataclass
class ActorBase:
    spec: ConstructSpec
    anim: AnimController
    archetype: str = "Actor"
    hp: float = 100.0
    max_hp: float = 100.0
    shield: float = 0.0
    max_shield: float = 0.0
    scene_vpath: str = ""
    entity_vpath: str = ""
    sound_cues: dict[str, str] = field(default_factory=dict)
    _on_event: Optional[Callable[[str, dict[str, Any]], None]] = None

    @property
    def alive(self) -> bool:
        return self.hp > 0.0

    def take_damage(self, amount: float) -> float:
        dmg = max(0.0, float(amount))
        if self.shield > 0.0:
            absorbed = min(self.shield, dmg)
            self.shield -= absorbed
            dmg -= absorbed
        self.hp = max(0.0, self.hp - dmg)
        if self.hp <= 0.0:
            self.spec.state = ConstructState.INACTIVE
            self.anim.play("DEATH", loop=False)
            self._emit("DEATH", {"entity_uuid": self.spec.entity_uuid})
        else:
            self.anim.play("HIT_REACT", blend=0.05, loop=False)
            self._emit("DAMAGED", {"entity_uuid": self.spec.entity_uuid, "hp": self.hp, "shield": self.shield})
        return self.hp

    def _emit(self, event_name: str, payload: dict[str, Any]) -> None:
        if self._on_event:
            self._on_event(event_name, payload)

    def tick(self, dt: float, player_pos: tuple[float, float, float]) -> None:
        self.anim.sync_from_state(self.spec.state.value)
        self.anim.tick(dt)


@dataclass
class EnemyActor(ActorBase):
    archetype: str = "Enemy"
    aggro_radius: float = 45.0
    attack_range: float = 25.0
    attack_damage: float = 15.0
    attack_cooldown: float = 1.8
    projectile_id: str = "LASER_RED"
    reward_id: str = "R_SENTINEL_LOOT"
    _cooldown_timer: float = 0.0

    def tick(self, dt: float, player_pos: tuple[float, float, float]) -> None:
        if not self.alive:
            self.anim.tick(dt)
            return
        self._cooldown_timer = max(0.0, self._cooldown_timer - dt)
        dist = _dist3(self.spec.pos, player_pos)
        if dist <= self.aggro_radius:
            self.anim.look_at(self.spec.pos, player_pos)
            if dist <= self.attack_range:
                self.spec.state = ConstructState.DEFENDING
                if self._cooldown_timer <= 0.0:
                    self._cooldown_timer = self.attack_cooldown
                    self.anim.play("ATTACK_FIRE", blend=0.1, loop=False)
                    self._emit(
                        "FIRE_PROJECTILE",
                        {
                            "entity_uuid": self.spec.entity_uuid,
                            "projectile_id": self.projectile_id,
                            "damage": self.attack_damage,
                            "origin": self.spec.pos,
                            "target": player_pos,
                        },
                    )
            else:
                self.spec.state = ConstructState.FOLLOWING
                self.anim.sync_from_state(self.spec.state.value)
        else:
            self.spec.state = ConstructState.ROAMING
            self.anim.sync_from_state(self.spec.state.value)
        self.anim.tick(dt)


@dataclass
class DroidActor(ActorBase):
    """Sci-fi autonomous droid (astromech, sentinel, hover-drone, probe)."""

    archetype: str = "Droid"
    droid_model: str = "R2_ASTROMECH"
    locomotion_mode: str = "hover"  # "hover" | "biped" | "roll"
    mode: str = "Follow"  # "Follow" | "Scout" | "Mine" | "Defend" | "Combat"
    has_blaster: bool = True
    has_scanner: bool = True
    visor_rgba: tuple[float, float, float, float] = (0.1, 0.7, 1.0, 1.0)

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        mapping = {
            "Follow": ConstructState.FOLLOWING,
            "Scout": ConstructState.ROAMING,
            "Mine": ConstructState.WORKING,
            "Defend": ConstructState.DEFENDING,
            "Combat": ConstructState.DEFENDING,
        }
        self.spec.state = mapping.get(mode, ConstructState.IDLE)
        self.anim.sync_from_state(self.spec.state.value)

    def beep(self, cue_name: str = "HAPPY_BEEP") -> str:
        cue = self.sound_cues.get(cue_name, f"AUDIO/DROIDS/{self.droid_model}_{cue_name}.WAV")
        self._emit("PLAY_SOUND", {"entity_uuid": self.spec.entity_uuid, "cue": cue})
        return cue

    def tick(self, dt: float, player_pos: tuple[float, float, float]) -> None:
        if not self.alive:
            self.anim.tick(dt)
            return
        self.anim.look_at(self.spec.pos, player_pos)
        if self.locomotion_mode == "hover" and self.spec.state in (ConstructState.FOLLOWING, ConstructState.ROAMING):
            if self.anim.current.clip_name != "HOVER_MOVE":
                self.anim.play("HOVER_MOVE")
        else:
            self.anim.sync_from_state(self.spec.state.value)
        self.anim.tick(dt)


@dataclass
class PetActor(ActorBase):
    archetype: str = "Pet"
    pet_name: str = "OrionCompanion"
    species_id: str = "CUSTOM_PET"
    trust: float = 50.0
    mood: str = "Happy"
    mountable: bool = True
    command: str = "Follow"  # "Follow" | "Stay" | "Fetch" | "Play" | "Guard"

    def issue_command(self, command: str) -> None:
        self.command = command
        if command == "Follow":
            self.spec.state = ConstructState.FOLLOWING
        elif command == "Stay":
            self.spec.state = ConstructState.IDLE
        elif command == "Fetch":
            self.spec.state = ConstructState.WORKING
        elif command == "Guard":
            self.spec.state = ConstructState.DEFENDING
        elif command == "Play":
            self.spec.state = ConstructState.ROAMING
            self.anim.play("EMOTE_PLAY", loop=False)
            self.trust = min(100.0, self.trust + 2.5)
        self._emit("PET_COMMAND", {"entity_uuid": self.spec.entity_uuid, "command": command})

    def feed(self, nutrition: float = 25.0) -> None:
        self.spec.energy = min(self.spec.max_energy, self.spec.energy + nutrition)
        self.trust = min(100.0, self.trust + 5.0)
        self.mood = "Excited"
        self.anim.play("EMOTE_EAT", loop=False)


class ActorsManager:
    """High-level `game.actors` manager for spawning, ticking, and compiling 3D actor bundles."""

    def __init__(self, rtti_api: Any = None, persist: Optional[OrionPersist] = None) -> None:
        self._rtti = rtti_api
        self.persist = persist or OrionPersist()
        self.entities = OrionEntities(self.persist)
        self.pipeline = OrionAssetPipeline()
        self._actors: dict[str, ActorBase] = {}
        self.event_log: list[tuple[str, dict[str, Any]]] = []

    def _record_event(self, name: str, payload: dict[str, Any]) -> None:
        self.event_log.append((name, payload))
        if len(self.event_log) > 256:
            self.event_log.pop(0)

    def spawn_enemy(
        self,
        mod_id: str,
        name: str,
        planet_id: str,
        pos: tuple[float, float, float],
        hp: float = 250.0,
        shield: float = 100.0,
        projectile_id: str = "LASER_RED",
    ) -> EnemyActor:
        spec = self.entities.create_construct(mod_id, "Enemy", name, planet_id, pos)
        actor = EnemyActor(
            spec=spec,
            anim=AnimController(self._rtti),
            hp=hp,
            max_hp=hp,
            shield=shield,
            max_shield=shield,
            projectile_id=projectile_id,
            _on_event=self._record_event,
        )
        self._actors[spec.entity_uuid] = actor
        return actor

    def spawn_droid(
        self,
        mod_id: str,
        droid_model: str,
        planet_id: str,
        pos: tuple[float, float, float],
        locomotion_mode: str = "hover",
    ) -> DroidActor:
        spec = self.entities.create_construct(mod_id, "Droid", droid_model, planet_id, pos)
        actor = DroidActor(
            spec=spec,
            anim=AnimController(self._rtti),
            droid_model=droid_model,
            locomotion_mode=locomotion_mode,
            hp=180.0,
            max_hp=180.0,
            shield=80.0,
            max_shield=80.0,
            _on_event=self._record_event,
        )
        self._actors[spec.entity_uuid] = actor
        return actor

    def spawn_pet(
        self,
        mod_id: str,
        pet_name: str,
        species_id: str,
        planet_id: str,
        pos: tuple[float, float, float],
        mountable: bool = True,
    ) -> PetActor:
        spec = self.entities.create_construct(mod_id, "Pet", species_id, planet_id, pos)
        actor = PetActor(
            spec=spec,
            anim=AnimController(self._rtti),
            pet_name=pet_name,
            species_id=species_id,
            mountable=mountable,
            _on_event=self._record_event,
        )
        self._actors[spec.entity_uuid] = actor
        return actor

    def tick_all(self, dt: float, player_pos: tuple[float, float, float]) -> None:
        for euuid, actor in self._actors.items():
            self.entities.tick_entity(euuid, dt, player_pos)
            actor.tick(dt, player_pos)

    def close(self) -> None:
        self.persist.close()

    def build_actor_asset_bundle(
        self,
        out_dir: Path | str,
        actor_name: str,
        health: int = 250,
        visor_rgba: tuple[float, float, float, float] = (0.1, 0.7, 1.0, 1.0),
    ) -> dict[str, Path]:
        """Compile a complete `.SCENE.MBIN` + `.ENTITY.MBIN` + `.MATERIAL.MBIN` bundle via OrionMBIN."""
        root = Path(out_dir)
        slug = actor_name.upper()
        entity_vpath = f"MODELS/ORION/ACTORS/{slug}/{slug}.ENTITY.MBIN"
        geom_vpath = f"MODELS/ORION/ACTORS/{slug}/{slug}.GEOMETRY.MBIN.PC"

        mat_path = (
            MaterialBuilder(f"{slug}_VISOR_MAT")
            .preset_hologram(visor_rgba)
            .compile(root / f"{slug}_VISOR.MATERIAL.MBIN")
        )
        ent_path = (
            self.pipeline.entity()
            .add_physics(mass=45.0)
            .add_animation(idle_anim="IDLE")
            .add_shootable(health=health)
            .compile(root / f"{slug}.ENTITY.MBIN")
        )
        scene_path = (
            self.pipeline.scene(slug, geometry_vpath=geom_vpath)
            .attach_entity(entity_vpath)
            .add_joint("ROOT_JOINT", 0)
            .add_joint("HEAD_JOINT", 1, pos=(0.0, 1.4, 0.0))
            .add_locator("BLASTER_MUZZLE", pos=(0.35, 1.1, 0.5))
            .compile(root / f"{slug}.SCENE.MBIN")
        )
        return {"scene": scene_path, "entity": ent_path, "material": mat_path}


class NativeActorBridge:
    """Connects `ActorsManager` to `SpatialAudioEngine` and native event/hook callbacks.

    Automatically plays 3D positional sound cues on actor events (`FIRE_PROJECTILE`,
    `DAMAGED`, `DEATH`), syncs moving emitters every tick, and forwards combat/spawn
    dispatches to any registered native engine callback (e.g. microkernel invoker).
    """

    def __init__(
        self,
        manager: ActorsManager,
        spatial_audio: Optional[Any] = None,
        native_dispatcher: Optional[Callable[[str, dict[str, Any]], None]] = None,
    ) -> None:
        self.manager = manager
        self.spatial_audio = spatial_audio
        self.native_dispatcher = native_dispatcher
        self._last_event_idx: int = 0
        self.dispatched_events: list[tuple[str, dict[str, Any]]] = []

    def tick(
        self,
        dt: float,
        player_pos: tuple[float, float, float],
        player_forward: tuple[float, float, float] = (0.0, 0.0, -1.0),
    ) -> int:
        if self.spatial_audio is not None:
            self.spatial_audio.sync_listener(player_pos, forward=player_forward)

        self.manager.tick_all(dt, player_pos)

        # Sync moving actor positions to 3D audio emitters
        if self.spatial_audio is not None:
            pos_map = {euuid: a.spec.pos for euuid, a in self.manager._actors.items()}
            self.spatial_audio.update_entity_positions(pos_map)

        # Forward newly emitted actor events to 3D audio cues & native dispatcher
        events = getattr(self.manager, "event_log", [])
        dispatched = 0
        while self._last_event_idx < len(events):
            ev_name, payload = events[self._last_event_idx]
            self._last_event_idx += 1
            euuid = payload.get("entity_uuid")
            actor = self.manager._actors.get(euuid) if euuid else None

            if actor is not None and self.spatial_audio is not None:
                cue_path = actor.sound_cues.get(ev_name)
                if cue_path:
                    self.spatial_audio.play_at(cue_path, actor.spec.pos, entity_uuid=euuid)

            if self.native_dispatcher is not None:
                self.native_dispatcher(ev_name, payload)
            self.dispatched_events.append((ev_name, payload))
            dispatched += 1
        return dispatched

