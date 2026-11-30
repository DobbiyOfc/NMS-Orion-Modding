"""OrionCore 3D Spatial Audio Engine (`orion_core/platform/spatial_audio.py`).

Wraps `OrionCore.dll`'s miniaudio 3D spatialization exports (`Orion_PlaySound3D`,
`Orion_SetSoundPosition3D`, `Orion_SetAudioListener3D`) with:
  - Automatic listener synchronization to player/camera position & look vector.
  - Entity-attached 3D emitters that follow moving `ActorBase` / `ConstructSpec` instances.
  - Distance-based culling and headless-safe fallback for automated testing.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

Vec3 = tuple[float, float, float]


@dataclass
class SpatialEmitter:
    sound_id: int
    file_path: str
    pos: Vec3
    entity_uuid: Optional[str] = None
    volume: float = 1.0
    min_distance: float = 2.0
    max_distance: float = 120.0
    loop: bool = False


class SpatialAudioEngine:
    """High-level 3D positional audio manager backed by OrionCore.dll miniaudio."""

    def __init__(self, bridge: Any = None) -> None:
        self.bridge = bridge
        self.listener_pos: Vec3 = (0.0, 0.0, 0.0)
        self.listener_forward: Vec3 = (0.0, 0.0, -1.0)
        self.listener_up: Vec3 = (0.0, 1.0, 0.0)
        self._emitters: dict[int, SpatialEmitter] = {}
        self._next_virtual_id: int = 100000

    def sync_listener(
        self,
        pos: Vec3,
        forward: Vec3 = (0.0, 0.0, -1.0),
        up: Vec3 = (0.0, 1.0, 0.0),
    ) -> bool:
        self.listener_pos = (float(pos[0]), float(pos[1]), float(pos[2]))
        self.listener_forward = (float(forward[0]), float(forward[1]), float(forward[2]))
        self.listener_up = (float(up[0]), float(up[1]), float(up[2]))
        if self.bridge is not None and hasattr(self.bridge, "set_audio_listener_3d"):
            return bool(
                self.bridge.set_audio_listener_3d(
                    self.listener_pos, self.listener_forward, self.listener_up
                )
            )
        return True

    def play_at(
        self,
        file_path: str | Path,
        pos: Vec3,
        *,
        volume: float = 1.0,
        min_distance: float = 2.0,
        max_distance: float = 120.0,
        loop: bool = False,
        entity_uuid: Optional[str] = None,
    ) -> int:
        pos3 = (float(pos[0]), float(pos[1]), float(pos[2]))
        if self.bridge is not None and hasattr(self.bridge, "play_sound_3d"):
            sid = int(
                self.bridge.play_sound_3d(
                    str(file_path),
                    pos3,
                    volume=float(volume),
                    min_distance=float(min_distance),
                    max_distance=float(max_distance),
                    loop=bool(loop),
                )
            )
        else:
            sid = self._next_virtual_id
            self._next_virtual_id += 1

        if sid > 0:
            self._emitters[sid] = SpatialEmitter(
                sound_id=sid,
                file_path=str(file_path),
                pos=pos3,
                entity_uuid=entity_uuid,
                volume=float(volume),
                min_distance=float(min_distance),
                max_distance=float(max_distance),
                loop=bool(loop),
            )
        return sid

    def move_sound(self, sound_id: int, pos: Vec3) -> bool:
        em = self._emitters.get(int(sound_id))
        if em is None:
            return False
        em.pos = (float(pos[0]), float(pos[1]), float(pos[2]))
        if self.bridge is not None and hasattr(self.bridge, "set_sound_position_3d"):
            return bool(self.bridge.set_sound_position_3d(int(sound_id), em.pos))
        return True

    def stop_sound(self, sound_id: int) -> None:
        self._emitters.pop(int(sound_id), None)
        if self.bridge is not None and hasattr(self.bridge, "stop_sound"):
            self.bridge.stop_sound(int(sound_id))

    def update_entity_positions(self, positions_by_uuid: dict[str, Vec3]) -> int:
        """Sync all entity-attached 3D emitters to their current world positions."""
        updated = 0
        for sid, em in list(self._emitters.items()):
            if em.entity_uuid and em.entity_uuid in positions_by_uuid:
                if self.move_sound(sid, positions_by_uuid[em.entity_uuid]):
                    updated += 1
        return updated

    def compute_attenuation(self, sound_id: int) -> float:
        """Compute inverse-distance attenuation factor [0..1] for diagnostics/testing."""
        em = self._emitters.get(int(sound_id))
        if em is None:
            return 0.0
        dx = em.pos[0] - self.listener_pos[0]
        dy = em.pos[1] - self.listener_pos[1]
        dz = em.pos[2] - self.listener_pos[2]
        dist = math.sqrt(dx * dx + dy * dy + dz * dz)
        if dist <= em.min_distance:
            return 1.0
        if dist >= em.max_distance:
            return 0.0
        return max(0.0, min(1.0, 1.0 - (dist - em.min_distance) / (em.max_distance - em.min_distance)))

    @property
    def active_emitters(self) -> dict[int, SpatialEmitter]:
        return dict(self._emitters)
