"""Pilar 6: Planet Environment Telemetry & Runtime Override API (OrionEnvironment).

Unlocks Planetary Engineering and environmental mods:
- Reads live planet environment telemetry from cGcEnvironment (mPlayerEnvironment +0x8C0)
  and cGcPlanet (mpEnvProperties +0xD9158) when bound in-game
- Transparently labels values as 'live' vs 'simulated'
- Persists per-planet environmental modifiers in OrionPersist and reapplies them on
  every planet_enter and tick so terraforming changes survive reloads and travel.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Optional

from .persist import OrionPersist


@dataclass
class PlanetEnvironmentSnapshot:
    temperature_c: float = 20.0
    toxicity: float = 0.0
    radiation: float = 0.0
    atmosphere_density: float = 1.0
    weather_stability: float = 1.0
    storm_active: bool = False
    source: str = "simulated"


@dataclass
class EnvironmentModifiers:
    temp_offset_c: float = 0.0
    toxicity_reduction: float = 0.0     # 0.0 .. 1.0 (1.0 = 100% purified)
    radiation_reduction: float = 0.0    # 0.0 .. 1.0
    atmosphere_delta: float = 0.0       # -0.5 .. +1.0
    storm_suppression: float = 0.0      # 0.0 .. 1.0 (1.0 = storms fully stabilized)

    def clamped(self) -> "EnvironmentModifiers":
        return EnvironmentModifiers(
            temp_offset_c=max(-150.0, min(150.0, self.temp_offset_c)),
            toxicity_reduction=max(0.0, min(1.0, self.toxicity_reduction)),
            radiation_reduction=max(0.0, min(1.0, self.radiation_reduction)),
            atmosphere_delta=max(-0.8, min(2.0, self.atmosphere_delta)),
            storm_suppression=max(0.0, min(1.0, self.storm_suppression)),
        )


class OrionEnvironment:
    """Reads and modifies planet environmental parameters with per-planet persistence."""

    MOD_STATE_KEY = "orion_env_modifiers"

    def __init__(self, persist: OrionPersist, live_env: Any = None, live_planet: Any = None) -> None:
        self.persist = persist
        self._live_env = live_env
        self._live_planet = live_planet
        self._baseline_cache: dict[str, PlanetEnvironmentSnapshot] = {}

    def bind_live_pointers(self, live_env: Any = None, live_planet: Any = None) -> None:
        self._live_env = live_env
        self._live_planet = live_planet

    def set_simulated_baseline(self, planet_id: str, baseline: PlanetEnvironmentSnapshot) -> None:
        self._baseline_cache[planet_id] = baseline

    def get_modifiers(self, mod_id: str, planet_id: str) -> EnvironmentModifiers:
        data, _ = self.persist.get_planet_state(mod_id, planet_id)
        raw = data.get(self.MOD_STATE_KEY)
        if not raw:
            return EnvironmentModifiers()
        return EnvironmentModifiers(**raw).clamped()

    def set_modifiers(self, mod_id: str, planet_id: str, mods: EnvironmentModifiers) -> EnvironmentModifiers:
        clean = mods.clamped()
        data, _ = self.persist.get_planet_state(mod_id, planet_id)
        data[self.MOD_STATE_KEY] = asdict(clean)
        self.persist.set_planet_state(mod_id, planet_id, data)
        return clean

    def read_raw_environment(self, planet_id: str) -> PlanetEnvironmentSnapshot:
        """Read live cGcEnvironment / cGcPlanet telemetry when available, else return simulated baseline."""
        if self._live_env is not None:
            try:
                pe = getattr(self._live_env, "mPlayerEnvironment", None)
                if pe is not None:
                    temp = float(getattr(pe, "mfTemperature", 20.0))
                    tox = float(getattr(pe, "mfToxicity", 0.0))
                    rad = float(getattr(pe, "mfRadiation", 0.0))
                    storm = bool(getattr(pe, "mbInStorm", False))
                    return PlanetEnvironmentSnapshot(
                        temperature_c=temp,
                        toxicity=tox,
                        radiation=rad,
                        atmosphere_density=1.0,
                        weather_stability=0.2 if storm else 0.9,
                        storm_active=storm,
                        source="live",
                    )
            except Exception:
                pass
        return self._baseline_cache.get(planet_id, PlanetEnvironmentSnapshot(source="simulated"))

    def compute_effective_environment(self, mod_id: str, planet_id: str) -> PlanetEnvironmentSnapshot:
        raw = self.read_raw_environment(planet_id)
        mods = self.get_modifiers(mod_id, planet_id)
        eff_temp = raw.temperature_c + mods.temp_offset_c
        eff_tox = max(0.0, raw.toxicity * (1.0 - mods.toxicity_reduction))
        eff_rad = max(0.0, raw.radiation * (1.0 - mods.radiation_reduction))
        eff_atm = max(0.1, raw.atmosphere_density + mods.atmosphere_delta)
        eff_stab = min(1.0, raw.weather_stability + (1.0 - raw.weather_stability) * mods.storm_suppression)
        eff_storm = raw.storm_active and (mods.storm_suppression < 0.85)
        return PlanetEnvironmentSnapshot(
            temperature_c=round(eff_temp, 2),
            toxicity=round(eff_tox, 2),
            radiation=round(eff_rad, 2),
            atmosphere_density=round(eff_atm, 3),
            weather_stability=round(eff_stab, 3),
            storm_active=eff_storm,
            source=raw.source,
        )

    def apply_live_overrides(self, mod_id: str, planet_id: str) -> PlanetEnvironmentSnapshot:
        """Apply persisted environmental overrides onto live cGcEnvironment memory if bound."""
        eff = self.compute_effective_environment(mod_id, planet_id)
        if self._live_env is not None:
            try:
                pe = getattr(self._live_env, "mPlayerEnvironment", None)
                if pe is not None:
                    if hasattr(pe, "mfTemperature"):
                        setattr(pe, "mfTemperature", eff.temperature_c)
                    if hasattr(pe, "mfToxicity"):
                        setattr(pe, "mfToxicity", eff.toxicity)
                    if hasattr(pe, "mfRadiation"):
                        setattr(pe, "mfRadiation", eff.radiation)
                    if hasattr(pe, "mbInStorm") and not eff.storm_active:
                        setattr(pe, "mbInStorm", False)
            except Exception:
                pass
        return eff
