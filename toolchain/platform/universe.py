"""Pilar 5a: Stable Planet & Universe Identity (UniverseAddress -> deterministic PlanetId).

Reads cGcUniverseAddressData (mLocation at cGcPlayerState + 0x860) and encodes a
session-stable PlanetId string so Planetary Engineering and Artificial Megafauna
can persist data per planet across saves, teleports, and restarts.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional


@dataclass(frozen=True)
class PlanetAddress:
    galaxy: int
    voxel_x: int
    voxel_y: int
    voxel_z: int
    solar_system: int
    planet_index: int

    @property
    def planet_id(self) -> str:
        return (
            f"G{self.galaxy}_X{self.voxel_x}_Y{self.voxel_y}_Z{self.voxel_z}"
            f"_S{self.solar_system:03X}_P{self.planet_index}"
        )

    @property
    def system_id(self) -> str:
        return f"G{self.galaxy}_X{self.voxel_x}_Y{self.voxel_y}_Z{self.voxel_z}_S{self.solar_system:03X}"

    def to_dict(self) -> dict[str, int | str]:
        return {
            "planet_id": self.planet_id,
            "system_id": self.system_id,
            "galaxy": self.galaxy,
            "voxel_x": self.voxel_x,
            "voxel_y": self.voxel_y,
            "voxel_z": self.voxel_z,
            "solar_system": self.solar_system,
            "planet_index": self.planet_index,
        }

    @classmethod
    def from_player_state(cls, player_state: Any) -> Optional["PlanetAddress"]:
        """Extract PlanetAddress from a live cGcPlayerState instance."""
        if player_state is None:
            return None
        try:
            loc = getattr(player_state, "mLocation", None)
            if loc is None:
                return None
            gal = int(getattr(loc, "RealityIndex", 0))
            ga = getattr(loc, "GalacticAddress", None)
            if ga is None:
                return None
            return cls(
                galaxy=gal,
                voxel_x=int(getattr(ga, "VoxelX", 0)),
                voxel_y=int(getattr(ga, "VoxelY", 0)),
                voxel_z=int(getattr(ga, "VoxelZ", 0)),
                solar_system=int(getattr(ga, "SolarSystemIndex", 0)),
                planet_index=int(getattr(ga, "PlanetIndex", 0)),
            )
        except Exception:
            return None
