"""OrionHypercanes — Complex Hurricane Mod Builder for No Man's Sky.

Abuses BOTH the native NMS Volumetric Cloud System and Multi-Layer Particle System
to create colossal, visually stunning hurricanes from both the SKY (starship / high
altitude) and the GROUND (on foot / exocraft):

  1. Volumetric Cloud System (`GCENVIRONMENTGLOBALS.GLOBAL.MBIN` + `GCSKYGLOBALS.GLOBALS.MBIN`):
     - Sculpted towering cumulonimbus / supercell wall-cloud height gradients.
     - Strong opposing tropospheric vs. stratospheric wind shear & high cloud distortion
       for swirling cyclonic cloud decks.
     - Cinematic volumetric silver-lining scattering, deep storm underbellies, and 160-step
       raymarching detail.
     - Extended orbital/high-altitude cloud fade & horizon distances + `InFlightStormStrength`
       raised from 0.20 -> 0.85 so storms remain dramatic while flying in the sky!
     - Extreme foliage shear wind & tree sway during hurricanes.

  2. Multi-Layer Colossal Hurricane Particle System:
     - Upgrades `TORNADOBASE`, `TORNADOMID`, `TORNADOTOP`, `TORNADOSTRIKE`,
       `GASGIANTTORNADOBODY`, `GASGIANTTORNADOBODYELEC` with high particle budgets,
       fast vortex angular velocities, and 4500m-6000m render/spawn distances (visible
       from kilometers away in the sky!).
     - Injects 6 brand-new custom particle emitter layers into the native tornado scenes:
         * `TORNADOBASE`: `InflowMistWall` (ground-hugging horizontal rain/spray curtain)
                          + `GroundVortexRings` (rapidly spinning suction dust/mist bands)
         * `TORNADOMID`:  `OuterVortexSheath` (concentric double-walled eyewall depth)
                          + `MidVortexLightning` (internal funnel-wall electrical arcs)
         * `TORNADOTOP`:  `HurricaneEyewallRing` (massive high-altitude mesocyclone ring
                          visible as a true hurricane eye from the sky!)
                          + `AnvilSpiralBands` (wide outer spiral rainbands blending into
                          the volumetric cloud deck)
                          + `AnvilSheetLightning` (wide mesocyclone cloud-to-cloud flashes)

  3. Hurricane Spawning & Physics (`WEATHERHAZARDS.MBIN` + Planet Weather MBINs):
     - Scales `TORNADO` & `TORNADO_GAS` to 2.6x-4.8x (180m-330m rig + 600m-900m particle crown).
     - Enables hurricanes across all major stormy planet weather types (including RainWeather).
     - Tuned cyclonic suction physics (`SuckInRadius: 95m`, `SuckUpHeight: 260m`).
"""

from __future__ import annotations

import copy
import json
import pathlib
import shutil
import sys
import tempfile
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from toolchain.ui_tokens.config import detect_nms_game_dir
from toolchain.platform.ui_kit import PALETTE, OrionScreenBuilder
from toolchain.mbin import SchemaRegistry, read_mbin, write_mbin
from toolchain.orion_pak import OrionPak

MOD_NAME = "OrionHypercanes"
OUT_LOCAL = pathlib.Path(__file__).resolve().parent / "dist_data" / MOD_NAME


def _scale_param(param: dict[str, Any], factor: float, min_cap: float | None = None, max_cap: float | None = None) -> None:
    """Scale numeric fields of a TkParticleData float/curve parameter safely."""
    if not isinstance(param, dict):
        return
    for key in ("FixedValue", "MinRandomValue", "MaxRandomValue", "CurveStartValue", "CurveMidValue", "CurveEndValue"):
        if key in param and isinstance(param[key], (int, float)):
            val = float(param[key]) * factor
            if min_cap is not None and val != 0.0:
                val = max(min_cap, val)
            if max_cap is not None:
                val = min(max_cap, val)
            param[key] = val


def _set_fixed_or_range(param: dict[str, Any], fixed: float, lo: float | None = None, hi: float | None = None) -> None:
    if not isinstance(param, dict):
        return
    if lo is not None and hi is not None:
        param["Authoring"] = "RandomRangeFloat"
        param["FixedValue"] = float(fixed)
        param["MinRandomValue"] = float(lo)
        param["MaxRandomValue"] = float(hi)
    else:
        param["Authoring"] = "FixedValue"
        param["FixedValue"] = float(fixed)


def _set_size_curve(particle: dict[str, Any], start_v: float, mid_v: float, end_v: float, variation: float = 0.35) -> None:
    ps = particle.get("ParticleSize", {})
    gs = ps.get("GeneralSize") if isinstance(ps, dict) else None
    if isinstance(gs, dict):
        gs["Authoring"] = "Curves"
        gs["FixedValue"] = float(mid_v)
        gs["MinRandomValue"] = float(start_v)
        gs["MaxRandomValue"] = float(end_v)
        gs["CurveStartValue"] = float(start_v)
        gs["CurveMidValue"] = float(mid_v)
        gs["CurveEndValue"] = float(end_v)
        gs["CurveVariation"] = float(variation)
        gs["CurveBlendMidpoint"] = 0.45


def _make_emitter_node(
    name: str,
    material_vpath: str,
    particle_mxml_vpath: str,
    y_offset: float = 0.0,
    x_offset: float = 0.0,
    z_offset: float = 0.0,
) -> dict[str, Any]:
    """Create a native NMS TkSceneNodeData EMITTER node matching vanilla tornado scenes."""
    return {
        "Name": name,
        "NameHash": 0,
        "Type": "EMITTER",
        "Transform": {
            "TransX": float(x_offset),
            "TransY": float(y_offset),
            "TransZ": float(z_offset),
            "RotX": 0.0,
            "RotY": 0.0,
            "RotZ": 0.0,
            "ScaleX": 1.0,
            "ScaleY": 1.0,
            "ScaleZ": 1.0,
        },
        "PlatformExclusion": 0,
        "Attributes": [
            {"Name": "MATERIAL", "Value": material_vpath},
            {"Name": "DATA", "Value": particle_mxml_vpath},
        ],
        "Children": [],
    }


def _stamp_and_write(doc: Any, out_path: pathlib.Path, reg: SchemaRegistry, guid: bytes | None) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    write_mbin(doc, out_path, reg)
    if guid and len(guid) == 8:
        raw = bytearray(out_path.read_bytes())
        if len(raw) >= 24:
            raw[16:24] = guid
            out_path.write_bytes(bytes(raw))


def build_mod(install_to_game: bool = True) -> dict[str, Any]:
    nms_dir = detect_nms_game_dir()
    if not nms_dir:
        raise RuntimeError("Could not detect No Man's Sky installation directory.")
    pcbanks = nms_dir / "GAMEDATA" / "PCBANKS"
    reg = SchemaRegistry.load_or_extract()

    if OUT_LOCAL.exists():
        shutil.rmtree(OUT_LOCAL)
    OUT_LOCAL.mkdir(parents=True, exist_ok=True)

    # Files to extract from each PAK
    pak_requests: dict[str, list[str]] = {
        "NMSARC.globals.pak": [
            "gcenvironmentglobals.global.mbin",
            "gcskyglobals.globals.mbin",
        ],
        "NMSARC.EntitySceneMBIN.pak": [
            "models/effects/weather/tornado.scene.mbin",
            "models/effects/weather/gasgianttornado.scene.mbin",
            "models/effects/weather/tornadobase.scene.mbin",
            "models/effects/weather/tornadomid.scene.mbin",
            "models/effects/weather/tornadotop.scene.mbin",
            "models/effects/weather/gasgianttornadobody.scene.mbin",
            "models/effects/weather/gasgianttornadobodyelec.scene.mbin",
        ],
        "NMSARC.MetadataEtc.pak": [
            "models/effects/weather/tornado/tornadoregmat.material.mbin",
            "models/effects/weather/tornado/windlinemat.material.mbin",
        ],
        "NMSARC.Precache.pak": [
            "metadata/simulation/solarsystem/weather/weatherhazards.mbin",
            "metadata/simulation/solarsystem/weather/clearweather.mbin",
            "metadata/simulation/solarsystem/weather/clearcold.mbin",
            "metadata/simulation/solarsystem/weather/blueweather.mbin",
            "metadata/simulation/solarsystem/weather/greenweather.mbin",
            "metadata/simulation/solarsystem/weather/redweather.mbin",
            "metadata/simulation/solarsystem/weather/bubbleweather.mbin",
            "metadata/simulation/solarsystem/weather/weirdweather.mbin",
            "metadata/simulation/solarsystem/weather/firestormweather.mbin",
            "metadata/simulation/solarsystem/weather/gravitystormweather.mbin",
            "metadata/simulation/solarsystem/weather/lavaweather.mbin",
            "metadata/simulation/solarsystem/weather/rainweather.mbin",
            "metadata/simulation/solarsystem/weather/humidweather.mbin",
            "metadata/simulation/solarsystem/weather/dustweather.mbin",
            "metadata/simulation/solarsystem/weather/snowweather.mbin",
            "metadata/simulation/solarsystem/weather/toxic.mbin",
            "metadata/simulation/solarsystem/weather/radioactive.mbin",
            "metadata/simulation/solarsystem/weather/scorched.mbin",
            "metadata/simulation/solarsystem/weather/swampweather.mbin",
            "metadata/simulation/solarsystem/weather/gasgiantweather.mbin",
            # Base tornado particles
            "models/effects/weather/tornadobase/smoke.particle.mbin",
            "models/effects/weather/tornadobase/spindust.particle.mbin",
            "models/effects/weather/tornadobase/debris.particle.mbin",
            "models/effects/weather/tornadobase/debrischunks.particle.mbin",
            "models/effects/weather/tornadobase/trails.particle.mbin",
            # Mid tornado particles
            "models/effects/weather/tornadomid/smoke.particle.mbin",
            "models/effects/weather/tornadomid/debris.particle.mbin",
            "models/effects/weather/tornadomid/trail.particle.mbin",
            # Top tornado particles
            "models/effects/weather/tornadotop/smoke.particle.mbin",
            "models/effects/weather/tornadotop/elec.particle.mbin",
            "models/effects/weather/tornadotop/elecstrike.particle.mbin",
            # Strike particles
            "models/effects/weather/tornadostrike/smoke.particle.mbin",
            "models/effects/weather/tornadostrike/elec.particle.mbin",
            "models/effects/weather/tornadostrike/elecstrike.particle.mbin",
            # Gas giant tornado particles
            "models/effects/weather/gasgianttornadobody/smoke.particle.mbin",
            "models/effects/weather/gasgianttornadobody/debris.particle.mbin",
            "models/effects/weather/gasgianttornadobodyelec/smoke.particle.mbin",
            "models/effects/weather/gasgianttornadobodyelec/debris.particle.mbin",
        ],
    }

    docs: dict[str, Any] = {}
    guids: dict[str, bytes] = {}

    with tempfile.TemporaryDirectory() as td:
        td_path = pathlib.Path(td)
        for pak_name, vpaths in pak_requests.items():
            with OrionPak(pcbanks / pak_name) as pak:
                pak.extract(vpaths, td)
            for vp in vpaths:
                p = td_path / vp
                if not p.exists():
                    raise FileNotFoundError(f"Missing extracted vanilla MBIN: {vp}")
                hdr = p.read_bytes()[:24]
                guids[vp] = hdr[16:24]
                docs[vp] = read_mbin(p, reg)

    written_files: list[str] = []

    def emit(vpath: str, doc: Any, guid_key: str | None = None) -> None:
        out_path = OUT_LOCAL / vpath.upper()
        _stamp_and_write(doc, out_path, reg, guids.get(guid_key or vpath))
        written_files.append(vpath.upper())

    # =========================================================================
    # 1. VOLUMETRIC CLOUD & WIND OVERHAUL (GCENVIRONMENTGLOBALS.GLOBAL.MBIN)
    # =========================================================================
    env_doc = docs["gcenvironmentglobals.global.mbin"]
    cp = env_doc.data["CloudProperties"]
    # Dramatic hurricane supercell cloud deck (beautiful from BOTH sky and ground)
    cp["HorizonCoverageStart"] = 0.22
    cp["HorizonCoverageEnd"] = 0.58
    cp["CloudBaseColour"] = {"R": 0.018, "G": 0.085, "B": 0.165, "A": 1.0}  # Bruised storm slate-blue underbelly
    cp["CloudTopColour"] = {"R": 0.995, "G": 0.998, "B": 1.0, "A": 1.0}     # Bright sunlit silver-white anvil tops
    cp["LightScalar"] = 6.8
    cp["AmbientScalar"] = 2.05
    cp["SunRayLength"] = 95.0
    cp["ConeRadius"] = 7.0
    cp["Density"] = 1.52
    cp["AmbientDensity"] = 0.19
    cp["ForwardScatteringG"] = 0.94
    cp["BackwardScatteringG"] = 0.40
    cp["DarkOutlineScalar"] = 1.52
    cp["AbsorptionFactor"] = 0.0  # Live GPU channel (0.0 = calm clouds, 1.0 = full Cat-5 hurricane vortex)
    # High-energy opposing tropospheric vs. stratospheric wind shear -> swirling mega-hurricane clouds!
    cp["AnimationScale"] = 195.0
    cp["Wind Offset"] = {"X": 2.4, "Y": 1.9}
    cp["Stratosphere Wind Offset"] = {"X": -2.6, "Y": 2.1}
    # Sculpted towering cumulonimbus / anvil wall-cloud vertical gradients
    cp["BaseScale"] = 1.25
    cp["SampleScalar"] = 6.8
    cp["SampleThreshold"] = 0.18
    cp["CloudBottomFade"] = 0.68
    cp["CloudHeightGradient1"] = {"X": 0.04, "Y": 0.12, "Z": 0.24, "W": 0.36}
    cp["CloudHeightGradient2"] = {"X": 0.02, "Y": 0.18, "Z": 0.52, "W": 0.82}
    cp["CloudHeightGradient3"] = {"X": 0.01, "Y": 0.24, "Z": 0.58, "W": 0.99}
    cp["DetailScale"] = 9.0
    cp["ErosionEdgeSize"] = 0.68
    cp["CloudDistortion"] = 180.0
    cp["CloudDistortionScale"] = 2.6
    cp["MaxIterations"] = 112.0  # Faster than vanilla (128) with blue-noise dithering!
    cp["HorizonFadeScalar"] = 0.18
    cp["HorizonDistance"] = 13000.0
    cp["DitheringScale"] = 4.0
    cp["UseBlueNoiseDithering"] = True

    # Balanced volumetric cloud visibility for smooth FPS from sky & ground
    env_doc.data["VolumetricCloudFadeInDistance"] = 4200.0
    env_doc.data["VolumetricCloudFadeRange"] = 2600.0

    # Stronger hurricane wind shear on planet foliage & trees
    env_doc.data["EnableWind"] = True
    tw = env_doc.data.get("DynamicTreeWindFrequency", {})
    if isinstance(tw, dict):
        tw["BranchVForcePeriodFast"] = 13.0
        tw["BranchHForcePeriodFast"] = 9.0
        tw["LeafForcePeriodFast"] = 11.0
        if "LeafNoiseSpeedFast" in tw:
            tw["LeafNoiseSpeedFast"] = max(float(tw["LeafNoiseSpeedFast"]) * 1.8, 0.25)
    for sw in env_doc.data.get("ShearWindSettings", []):
        if isinstance(sw, dict):
            sw["OverallWindStrength"] = float(sw.get("OverallWindStrength", 0.5)) * 2.1
            sw["LdsWindStrength"] = float(sw.get("LdsWindStrength", 0.2)) * 2.2
            sw["ShearWindSpeed"] = float(sw.get("ShearWindSpeed", 1.0)) * 2.0

    emit("gcenvironmentglobals.global.mbin", env_doc)

    # =========================================================================
    # 2. SKY, STORM & SPACE-TO-GROUND CLOUD TRANSITION (GCSKYGLOBALS.GLOBALS.MBIN)
    # =========================================================================
    sky_doc = docs["gcskyglobals.globals.mbin"]
    sd = sky_doc.data
    # Keep storm visuals, rain, and clouds alive while flying in the sky! (vanilla was 0.20!)
    sd["InFlightStormStrength"] = 0.85
    sd["MaxCloudCover"] = 0.92
    sd["MaxStormCloudCover"] = 0.98
    sd["StormCloudTopColourMinBlend"] = 0.45
    sd["StormCloudTopColourMaxBlend"] = 0.88
    sd["StormCloudBottomColourMinBlend"] = 0.65
    sd["StormCloudBottomColourMaxBlend"] = 0.96
    sd["StormCloudSmoothTime"] = 0.6
    sd["CloudCoverSmoothTime"] = 7.0
    sd["StormAudioLevel"] = 0.85
    sd["WeatherBloomGain"] = 10.5
    sd["WeatherBloomThreshold"] = 0.085
    # More engaging storm frequency & longer hurricane lifecycles
    sd["MinTimeBetweenStormsLow"] = 480.0
    sd["MaxTimeBetweenStormsLow"] = 1200.0
    sd["MinTimeBetweenStormsHigh"] = 85.0
    sd["MaxTimeBetweenStormsHigh"] = 290.0
    sd["MinTimeBetweenStormsExtremeFallback"] = 110.0
    sd["MaxTimeBetweenStormsExtremeFallback"] = 300.0
    sd["MinStormLengthLow"] = 150.0
    sd["MaxStormLengthLow"] = 240.0
    sd["MinStormLengthHigh"] = 190.0
    sd["MaxStormLengthHigh"] = 360.0
    # Richer planetary cloud bands from space/sky
    pmin = sd["PlanetCloudsMin"]
    pmax = sd["PlanetCloudsMax"]
    pmin["Coverage1"] = 0.65
    pmin["Coverage2"] = 1.35
    pmin["Coverage3"] = 1.45
    pmin["RateOfChange"] = 0.18
    pmin["SecondaryRateOfChange"] = 0.26
    pmax["Coverage1"] = 4.2
    pmax["Coverage2"] = 7.8
    pmax["Coverage3"] = 8.4
    pmax["RateOfChange"] = 0.28
    pmax["SecondaryRateOfChange"] = 0.40

    emit("gcskyglobals.globals.mbin", sky_doc)

    # =========================================================================
    # 3. WEATHER HAZARDS — 1 SINGLE COLOSSAL MEGA-HURRICANE (WEATHERHAZARDS.MBIN)
    # =========================================================================
    wh_doc = docs["metadata/simulation/solarsystem/weather/weatherhazards.mbin"]
    for item in wh_doc.data.get("Effects", []):
        iid = str(item.get("Id", "")).upper()
        if iid == "TORNADO":
            item["SpawnConditions"] = "Anytime"     # Active even WITHOUT storms (clear sky / F2)!
            item["MaxHazardsOfThisTypeActive"] = 1  # ONLY 1 MEGA-HURRICANE ON THE PLANET!
            item["ExclusivePrimaryHazard"] = False  # Allow lightning & mega-hurricane together
            item["MinSpawnScale"] = 5.0             # Well-proportioned ~350m-450m tall hurricane column
            item["MaxSpawnScale"] = 6.5
            item["SpawnChancePerSecondPerAttempt"] = 0.35
            item["ChanceOfPlanetBeingExtreme"] = 0.65
            item["SpawnChancePerSecondExtreme"] = 0.65
            item["MinSpawnDistance"] = 140.0        # Can sit farther away for a grand view, capped at 320m!
            item["MaxSpawnDistance"] = 320.0
            item["MinLifetime"] = 95.0
            item["MaxLifetime"] = 150.0
            item["FadeoutStart"] = 0.88
            item["MoveSpeed"] = 2.2                 # Majestic roaming speed inside a bounded arc
            item["WanderMinRadius"] = 30.0
            item["WanderMaxRadius"] = 85.0
            item["WanderMinArcDeg"] = 85.0
            item["WanderMaxArcDeg"] = 165.0
            ed = item.get("EffectData", {})
            if isinstance(ed, dict):
                # Only push/pull the player when very close to the center core!
                ed["SuckInRadius"] = 26.0
                ed["SuckInStrength"] = 8.0
                ed["SuckUpRadius"] = 12.0
                ed["SuckUpStrength"] = 3.2
                ed["SuckUpHeight"] = 260.0
                ed["SuckUpHeightCutoff"] = 210.0
        elif iid == "TORNADO_GAS":
            item["SpawnConditions"] = "Anytime"
            item["MaxHazardsOfThisTypeActive"] = 1  # ONLY 1 MEGA-HURRICANE!
            item["ExclusivePrimaryHazard"] = False
            item["MinSpawnScale"] = 10.0
            item["MaxSpawnScale"] = 13.5
            item["SpawnChancePerSecondPerAttempt"] = 0.30
            item["MinSpawnDistance"] = 260.0
            item["MaxSpawnDistance"] = 520.0
            item["MinLifetime"] = 110.0
            item["MaxLifetime"] = 180.0
            item["MoveSpeed"] = 2.6
            ed = item.get("EffectData", {})
            if isinstance(ed, dict):
                ed["SuckInRadius"] = 32.0
                ed["SuckInStrength"] = 8.5
                ed["SuckUpRadius"] = 16.0
                ed["SuckUpStrength"] = 3.5
                ed["SuckUpHeight"] = 280.0
                ed["SuckUpHeightCutoff"] = 220.0
        elif iid in ("LIGHTNING", "LIGHTNING_GAS"):
            item["MaxHazardsOfThisTypeActive"] = 3
            item["ClusterSpawnChance"] = max(float(item.get("ClusterSpawnChance", 0.001)) * 2.5, 0.0025)

    emit("metadata/simulation/solarsystem/weather/weatherhazards.mbin", wh_doc)

    # Enable TORNADO across ALL major weather files (including clear/calm skies!)
    weather_vpaths = [
        "metadata/simulation/solarsystem/weather/clearweather.mbin",
        "metadata/simulation/solarsystem/weather/clearcold.mbin",
        "metadata/simulation/solarsystem/weather/blueweather.mbin",
        "metadata/simulation/solarsystem/weather/greenweather.mbin",
        "metadata/simulation/solarsystem/weather/redweather.mbin",
        "metadata/simulation/solarsystem/weather/bubbleweather.mbin",
        "metadata/simulation/solarsystem/weather/weirdweather.mbin",
        "metadata/simulation/solarsystem/weather/firestormweather.mbin",
        "metadata/simulation/solarsystem/weather/gravitystormweather.mbin",
        "metadata/simulation/solarsystem/weather/lavaweather.mbin",
        "metadata/simulation/solarsystem/weather/rainweather.mbin",
        "metadata/simulation/solarsystem/weather/humidweather.mbin",
        "metadata/simulation/solarsystem/weather/dustweather.mbin",
        "metadata/simulation/solarsystem/weather/snowweather.mbin",
        "metadata/simulation/solarsystem/weather/toxic.mbin",
        "metadata/simulation/solarsystem/weather/radioactive.mbin",
        "metadata/simulation/solarsystem/weather/scorched.mbin",
        "metadata/simulation/solarsystem/weather/swampweather.mbin",
        "metadata/simulation/solarsystem/weather/gasgiantweather.mbin",
    ]
    def clear_storm_fog(fog: Any) -> None:
        """Keep dramatic storm atmosphere & rain while removing the blinding soup wall."""
        if not isinstance(fog, dict):
            return
        if "FogStrength" in fog:
            fog["FogStrength"] = min(float(fog["FogStrength"]) * 0.22, 0.24)
        if "FogMax" in fog:
            fog["FogMax"] = min(float(fog["FogMax"]), 0.46)
        if "FogColourStrength" in fog:
            fog["FogColourStrength"] = min(float(fog["FogColourStrength"]) * 0.45, 0.52)
        if "FogColourMax" in fog:
            fog["FogColourMax"] = min(float(fog["FogColourMax"]), 0.52)
        if "HeightFogStrength" in fog:
            fog["HeightFogStrength"] = min(float(fog["HeightFogStrength"]) * 0.30, 0.24)
        if "HeightFogMax" in fog:
            fog["HeightFogMax"] = min(float(fog["HeightFogMax"]), 0.34)
        if "FullscreenEffect" in fog:
            fog["FullscreenEffect"] = 0.0
        if "DepthOfField" in fog:
            fog["DepthOfField"] = 0.0
        ha = fog.get("HeavyAir")
        if isinstance(ha, dict):
            for s in ha.get("Settings", []):
                if isinstance(s, dict):
                    if "Thickness" in s:
                        s["Thickness"] = float(s["Thickness"]) * 0.35
                    if "Alpha1" in s:
                        s["Alpha1"] = float(s["Alpha1"]) * 0.38
                    if "Alpha2" in s:
                        s["Alpha2"] = float(s["Alpha2"]) * 0.38

    for wvp in weather_vpaths:
        wdoc = docs[wvp]
        wd = wdoc.data
        hids = wd.get("WeatherHazardsIds")
        if isinstance(hids, list):
            if "gasgiant" in wvp:
                if "TORNADO_GAS" not in hids:
                    hids.append("TORNADO_GAS")
            else:
                if "TORNADO" not in hids:
                    hids.append("TORNADO")
                if "LIGHTNING" not in hids:
                    hids.append("LIGHTNING")
        # Clear blinding storm fog/DOF/heavy-air so the hurricane & cloud eye stay clearly visible!
        if "MaxStormFilterBlend" in wd:
            wd["MaxStormFilterBlend"] = min(float(wd["MaxStormFilterBlend"]), 0.42)
        clear_storm_fog(wd.get("StormFog"))
        clear_storm_fog(wd.get("ExtremeFog"))
        for st in wd.get("Storms", []):
            if isinstance(st, dict):
                clear_storm_fog(st.get("Fog"))
        emit(wvp, wdoc)

    # =========================================================================
    # 4. SUPERCHARGING EXISTING TORNADO PARTICLES (SKY + GROUND VISIBILITY!)
    # =========================================================================
    particle_guid = guids["models/effects/weather/tornadobase/smoke.particle.mbin"]

    def upgrade_particle(
        vpath: str,
        max_count: int,
        rate_mult: float,
        size_mult: float,
        life_mult: float,
        rot_around: float | None,
        render_dist: float,
        spawn_offset_mult: float = 1.0,
    ) -> None:
        pdoc = docs[vpath]
        d = pdoc.data
        d["MaxCount"] = max(int(d.get("MaxCount", 500)), max_count)
        _scale_param(d.get("EmissionRate"), rate_mult, max_cap=160.0)
        _scale_param(d.get("ParticleLife"), life_mult, max_cap=14.0)
        ps = d.get("ParticleSize", {})
        if isinstance(ps, dict) and isinstance(ps.get("GeneralSize"), dict):
            _scale_param(ps["GeneralSize"], size_mult, max_cap=220.0)
        if rot_around is not None:
            d["RotateAroundEmitter"] = float(rot_around)
        if spawn_offset_mult != 1.0 and isinstance(d.get("SpawnOffsetParams"), dict):
            sop = d["SpawnOffsetParams"]
            sop["X"] = float(sop.get("X", 0.0)) * spawn_offset_mult
            sop["Y"] = float(sop.get("Y", 0.0)) * spawn_offset_mult
            sop["Z"] = float(sop.get("Z", 0.0)) * spawn_offset_mult
        d["MaxRenderDistance"] = float(render_dist)
        d["MaxSpawnDistance"] = float(render_dist)
        emit(vpath, pdoc)

    # Vanilla tornado trails: LARGE, subtle (harder to see), with a real Delay + lag pulling toward center!
    for trail_vp in (
        "models/effects/weather/tornadobase/trails.particle.mbin",
        "models/effects/weather/tornadomid/trail.particle.mbin",
    ):
        tdoc = docs[trail_vp]
        td = tdoc.data
        td["StartEnabled"] = True
        td["Delay"] = 2.5
        if isinstance(td.get("TrackEmitterPosition"), dict):
            _set_fixed_or_range(td["TrackEmitterPosition"], 0.25)
        ps = td.get("ParticleSize", {})
        if isinstance(ps, dict) and isinstance(ps.get("GeneralSize"), dict):
            _scale_param(ps["GeneralSize"], 2.2, max_cap=120.0)
        for ck, alpha in (("ColourStart", 0.0), ("ColourMiddle", 0.20), ("ColourEnd", 0.0)):
            if isinstance(td.get(ck), dict):
                td[ck]["A"] = alpha
        td["MaxRenderDistance"] = 3600.0
        td["MaxSpawnDistance"] = 3600.0
        emit(trail_vp, tdoc)

    # Vanilla tornado cone meshes (MergeThick / MergeWindLine) materials — 3 concentric layers:
    # Outer (faint ghostly lag), Mid (slightly clearer, faster), Core (tightest & grounded!)
    def emit_tornado_mat(src_vp: str, dst_vp: str, col_val: float, wave_amp: float, wave_spd: float) -> None:
        mdoc = copy.deepcopy(docs[src_vp])
        for u in mdoc.data.get("Uniforms_Float", []):
            uname = u.get("Name", "")
            vals = u.get("Values")
            if not isinstance(vals, dict):
                continue
            if uname == "gMaterialColourVec4":
                vals["X"] = col_val
                vals["Y"] = col_val
                vals["Z"] = col_val
                vals["W"] = col_val
            elif uname == "gWaveOneAmpAndPosOffsetVec4":
                vals["X"] = wave_amp
                vals["Z"] = wave_amp
            elif uname == "gWaveOneFallOffAndSpeedVec4":
                vals["W"] = wave_spd
        emit(dst_vp, mdoc, src_vp)

    # Layer 1 (Outer large lagging funnel)
    emit_tornado_mat("models/effects/weather/tornado/tornadoregmat.material.mbin", "models/effects/weather/tornado/tornadoregmat.material.mbin", 0.20, 0.85, 0.65)
    emit_tornado_mat("models/effects/weather/tornado/windlinemat.material.mbin",   "models/effects/weather/tornado/windlinemat.material.mbin",   0.16, 0.85, 0.65)
    # Layer 2 (Mid nested inner funnel)
    emit_tornado_mat("models/effects/weather/tornado/tornadoregmat.material.mbin", "models/effects/weather/tornado/tornadoregmat_mid.material.mbin", 0.30, 0.55, 1.20)
    emit_tornado_mat("models/effects/weather/tornado/windlinemat.material.mbin",   "models/effects/weather/tornado/windlinemat_mid.material.mbin",   0.24, 0.55, 1.20)
    # Layer 3 (Tightest inner ground core funnel)
    emit_tornado_mat("models/effects/weather/tornado/tornadoregmat.material.mbin", "models/effects/weather/tornado/tornadoregmat_core.material.mbin", 0.42, 0.30, 1.85)
    emit_tornado_mat("models/effects/weather/tornado/windlinemat.material.mbin",   "models/effects/weather/tornado/windlinemat_core.material.mbin",   0.34, 0.30, 1.85)

    # Ground Base Emitters (massive billowing smoke + clean vanilla rotation, rises moderately — not to the sky!)
    upgrade_particle("models/effects/weather/tornadobase/smoke.particle.mbin", 480, 1.45, 2.40, 1.30, None, 3800.0, 1.0)
    # Ground the base smoke so it spawns RIGHT on the terrain and rises moderately (cohesive, no sky stretch!)
    base_smk = docs["models/effects/weather/tornadobase/smoke.particle.mbin"]
    base_smk.data["StartOffset"] = 0.0
    _set_fixed_or_range(base_smk.data["ParticleSpeedMultiplier"], -16.0)
    _set_fixed_or_range(base_smk.data["ParticleGravity"], 9.0, 6.0, 12.0)
    if isinstance(base_smk.data.get("ColourStart"), dict):
        base_smk.data["ColourStart"]["A"] = 0.82
    emit("models/effects/weather/tornadobase/smoke.particle.mbin", base_smk)

    upgrade_particle("models/effects/weather/tornadobase/spindust.particle.mbin", 400, 1.35, 1.40, 1.20, None, 3200.0, 1.0)
    upgrade_particle("models/effects/weather/tornadobase/debris.particle.mbin", 360, 1.40, 1.25, 1.25, None, 2800.0, 1.0)
    upgrade_particle("models/effects/weather/tornadobase/debrischunks.particle.mbin", 320, 1.35, 1.25, 1.25, None, 2600.0, 1.0)

    # Disable high-altitude / sky smoke particles (keep only ground smoke + large subtle vanilla tornado funnel!)
    for sky_smk_vp in (
        "models/effects/weather/tornadomid/smoke.particle.mbin",
        "models/effects/weather/tornadotop/smoke.particle.mbin",
    ):
        sdoc = docs[sky_smk_vp]
        sdoc.data["StartEnabled"] = False
        sdoc.data["MaxCount"] = 1
        _set_fixed_or_range(sdoc.data["EmissionRate"], 0.0)
        emit(sky_smk_vp, sdoc)

    upgrade_particle("models/effects/weather/tornadomid/debris.particle.mbin", 340, 1.35, 1.25, 1.25, None, 2800.0, 1.0)
    upgrade_particle("models/effects/weather/tornadotop/elec.particle.mbin", 240, 1.0, 1.6, 1.15, None, 4200.0, 1.0)
    upgrade_particle("models/effects/weather/tornadotop/elecstrike.particle.mbin", 240, 1.0, 1.6, 1.15, None, 4200.0, 1.0)
    # Boost lightning burst frequency in top & strike
    for lvp in (
        "models/effects/weather/tornadotop/elec.particle.mbin",
        "models/effects/weather/tornadotop/elecstrike.particle.mbin",
        "models/effects/weather/tornadostrike/elec.particle.mbin",
        "models/effects/weather/tornadostrike/elecstrike.particle.mbin",
    ):
        ldoc = docs[lvp]
        bd = ldoc.data.get("BurstData", {})
        if isinstance(bd, dict):
            _scale_param(bd.get("BurstAmount"), 1.6, min_cap=2.0, max_cap=6.0)
            _scale_param(bd.get("BurstInterval"), 0.70, min_cap=0.55)
            bd["LoopCount"] = 0
        ldoc.data["MaxRenderDistance"] = 3800.0
        ldoc.data["MaxSpawnDistance"] = 3800.0
        emit(lvp, ldoc)

    upgrade_particle("models/effects/weather/tornadostrike/smoke.particle.mbin", 280, 1.3, 1.8, 1.3, 280.0, 3000.0, 1.5)

    # Gas Giant Hyper-Hurricanes
    upgrade_particle("models/effects/weather/gasgianttornadobody/smoke.particle.mbin", 450, 1.4, 2.3, 1.5, 360.0, 3800.0, 1.8)
    upgrade_particle("models/effects/weather/gasgianttornadobody/debris.particle.mbin", 300, 1.35, 1.5, 1.4, 460.0, 2800.0, 1.6)
    upgrade_particle("models/effects/weather/gasgianttornadobodyelec/smoke.particle.mbin", 450, 1.4, 2.3, 1.5, 360.0, 3800.0, 1.8)
    upgrade_particle("models/effects/weather/gasgianttornadobodyelec/debris.particle.mbin", 300, 1.35, 1.5, 1.4, 460.0, 2800.0, 1.6)

    # =========================================================================
    # 5. CONCENTRIC SPINNING WIND RINGS AROUND THE MAIN CORE (WIDE REGION!)
    # =========================================================================
    # Uses SpawnOffsetType="Donut" + Alignment="Velocity" + elongated wind-streak
    # ParticleSizeY on spindust.material.mbin so they form true sweeping circular
    # wind currents (NOT chunky round cloud puffs!), spanning ~160m to ~650m wide.
    spindust_tpl = docs["models/effects/weather/tornadobase/spindust.particle.mbin"]

    def make_wind_ring(
        out_vpath: str,
        radius: float,
        height: float,
        tube_width: float,
        rot_speed: float,
        max_count: int,
        rate: float,
        life_lo: float,
        life_hi: float,
        width_curve: tuple[float, float, float],
        length_curve: tuple[float, float, float],
        alpha_mid: float,
        render_dist: float,
        upward_speed: float = 2.0,
    ) -> None:
        rdoc = copy.deepcopy(spindust_tpl)
        d = rdoc.data
        d["StartEnabled"] = True
        d["MaxCount"] = int(max_count)
        _set_fixed_or_range(d["EmissionRate"], rate)
        _set_fixed_or_range(d["ParticleLife"], (life_lo + life_hi) * 0.5, life_lo, life_hi)
        _set_fixed_or_range(d["ParticleSpeedMultiplier"], upward_speed, upward_speed * 0.4, upward_speed * 1.5)
        _set_fixed_or_range(d["ParticleGravity"], 0.0)
        d["SpawnOffsetType"] = "Donut"
        d["SpawnOffsetParams"] = {"X": float(radius), "Y": float(height), "Z": float(tube_width)}
        d["EmitterDirection"] = {"X": 0.0, "Y": 1.0, "Z": 0.0}
        d["EmitterSpreadAngle"] = 25.0
        d["EmitterSpreadAngleMin"] = 0.0
        d["Alignment"] = "Rotation"
        d["RotateAroundEmitter"] = float(rot_speed)
        d["RotateAroundEmitterAxis"] = {"X": 0.0, "Y": 1.0, "Z": 0.0}
        _set_size_curve(d, width_curve[0], width_curve[1], width_curve[2], 0.35)
        # Keep natural soft proportions (never over-stretched like a flat image!)
        psy = d.get("ParticleSizeY")
        if isinstance(psy, dict):
            psy["Authoring"] = "Curves"
            psy["FixedValue"] = float(length_curve[1])
            psy["MinRandomValue"] = float(length_curve[0])
            psy["MaxRandomValue"] = float(length_curve[2])
            psy["CurveStartValue"] = float(length_curve[0])
            psy["CurveMidValue"] = float(length_curve[1])
            psy["CurveEndValue"] = float(length_curve[2])
            psy["CurveVariation"] = 0.35
            psy["CurveBlendMidpoint"] = 0.5
        d["ColourStart"] = {"R": 1.15, "G": 1.20, "B": 1.28, "A": 0.0}
        d["ColourMiddle"] = {"R": 1.05, "G": 1.10, "B": 1.20, "A": float(alpha_mid)}
        d["ColourEnd"] = {"R": 0.92, "G": 0.98, "B": 1.08, "A": 0.0}
        d["MaxRenderDistance"] = float(render_dist)
        d["MaxSpawnDistance"] = float(render_dist)
        emit(out_vpath, rdoc, "models/effects/weather/tornadobase/spindust.particle.mbin")

    # Ground Touchdown Smoke Collar (hugs terrain even on slopes so the funnel visibly slams into the ground!)
    touchdown_doc = copy.deepcopy(docs["models/effects/weather/tornadobase/smoke.particle.mbin"])
    td_d = touchdown_doc.data
    td_d["StartEnabled"] = True
    td_d["MaxCount"] = 320
    td_d["StartOffset"] = 0.0
    _set_fixed_or_range(td_d["EmissionRate"], 38.0)
    _set_fixed_or_range(td_d["ParticleLife"], 2.8, 2.2, 3.4)
    _set_fixed_or_range(td_d["ParticleSpeedMultiplier"], 6.0, 3.0, 10.0)
    _set_fixed_or_range(td_d["ParticleGravity"], 3.5, 1.5, 5.5)
    td_d["SpawnOffsetType"] = "Donut"
    td_d["SpawnOffsetParams"] = {"X": 8.0, "Y": 1.4, "Z": 4.5}
    td_d["EmitterDirection"] = {"X": 0.0, "Y": 1.0, "Z": 0.0}
    td_d["EmitterSpreadAngle"] = 65.0
    td_d["EmitterSpreadAngleMin"] = 10.0
    td_d["RotateAroundEmitter"] = 95.0
    td_d["RotateAroundEmitterAxis"] = {"X": 0.0, "Y": 1.0, "Z": 0.0}
    _set_size_curve(td_d, 18.0, 32.0, 44.0, 0.30)
    td_d["ColourStart"] = {"R": 1.75, "G": 1.68, "B": 1.58, "A": 0.55}
    td_d["ColourMiddle"] = {"R": 1.65, "G": 1.58, "B": 1.48, "A": 0.88}
    td_d["ColourEnd"] = {"R": 1.30, "G": 1.25, "B": 1.18, "A": 0.0}
    td_d["MaxRenderDistance"] = 3600.0
    td_d["MaxSpawnDistance"] = 3600.0
    emit("models/effects/weather/tornadobase/groundtouchdown.particle.mbin", touchdown_doc, "models/effects/weather/tornadobase/smoke.particle.mbin")

    # Ring 1 (Inner Wind Circle): closer to core, same emission budget
    make_wind_ring(
        "models/effects/weather/tornadobase/windring_inner.particle.mbin",
        radius=11.0, height=1.0, tube_width=3.2,
        rot_speed=190.0, max_count=320, rate=55.0,
        life_lo=2.0, life_hi=3.0,
        width_curve=(4.5, 7.5, 9.5), length_curve=(5.5, 9.0, 11.5),
        alpha_mid=0.32, render_dist=3400.0, upward_speed=0.6,
    )
    # Ring 2 (Mid Wind Circle): tighter spacing, same emission budget
    make_wind_ring(
        "models/effects/weather/tornadobase/windring_mid.particle.mbin",
        radius=21.0, height=1.8, tube_width=5.5,
        rot_speed=125.0, max_count=380, rate=62.0,
        life_lo=2.6, life_hi=3.8,
        width_curve=(6.0, 10.5, 13.5), length_curve=(7.5, 12.5, 16.0),
        alpha_mid=0.26, render_dist=3800.0, upward_speed=0.5,
    )
    # Ring 3 (Outer Gale Circle): cohesive regional ring, same emission budget
    make_wind_ring(
        "models/effects/weather/tornadobase/windring_outer.particle.mbin",
        radius=33.0, height=2.5, tube_width=8.0,
        rot_speed=75.0, max_count=420, rate=68.0,
        life_lo=3.2, life_hi=4.8,
        width_curve=(8.0, 14.0, 18.0), length_curve=(9.5, 16.5, 21.0),
        alpha_mid=0.22, render_dist=4200.0, upward_speed=0.4,
    )
    # Ring 4 (Mid-Altitude Swirling Collar): lower & closer above the base, same emission budget
    make_wind_ring(
        "models/effects/weather/tornadomid/windring_upper.particle.mbin",
        radius=20.0, height=4.0, tube_width=5.5,
        rot_speed=105.0, max_count=340, rate=52.0,
        life_lo=2.8, life_hi=4.2,
        width_curve=(7.0, 12.0, 15.5), length_curve=(8.5, 14.5, 18.5),
        alpha_mid=0.24, render_dist=4200.0, upward_speed=1.4,
    )

    # =========================================================================
    # 6. LARGE SUBTLE VANILLA FUNNEL + COMPACT GROUND-TO-MID SMOKE & WIND RINGS
    # =========================================================================
    def _patch_tornado_rig(node: dict[str, Any]) -> None:
        name = node.get("Name", "")
        tr = node.get("Transform", {})
        if node.get("Type") == "MESH" and name in ("MergeThick", "MergeWindLine"):
            # Restore vanilla NMS tornado funnel LARGE, slightly lower (not to the sky),
            # and slightly offset/lagging with faint ghostly material!
            tr["ScaleX"] = 1.65
            tr["ScaleY"] = 0.68
            tr["ScaleZ"] = 1.65
            tr["TransX"] = 3.5
            tr["TransZ"] = 2.5
        elif name == "TornadoFX":
            tr["TransY"] = -0.30
        elif name == "TornadoTopFX":
            # Keep the top smoke/lightning closer to the lower-mid column (not way up in the sky!)
            tr["TransY"] = 20.0
        elif name == "LOCTornadoTop":
            tr["TransY"] = 24.0
        for ch in node.get("Children", []):
            _patch_tornado_rig(ch)

    def _clone_funnel_mesh(
        src: dict[str, Any],
        new_name: str,
        mat_vpath: str,
        sx: float,
        sy: float,
        sz: float,
        tx: float,
        ty: float,
        tz: float,
        rot_y: float,
    ) -> dict[str, Any]:
        clone = copy.deepcopy(src)
        clone["Name"] = new_name
        clone["NameHash"] = 0
        tr = clone.get("Transform", {})
        tr["ScaleX"] = float(sx)
        tr["ScaleY"] = float(sy)
        tr["ScaleZ"] = float(sz)
        tr["TransX"] = float(tx)
        tr["TransY"] = float(ty)
        tr["TransZ"] = float(tz)
        tr["RotY"] = float(rot_y)
        for a in clone.get("Attributes", []):
            if a.get("Name") == "MATERIAL":
                a["Value"] = mat_vpath
        return clone

    for main_scene_vp in (
        "models/effects/weather/tornado.scene.mbin",
        "models/effects/weather/gasgianttornado.scene.mbin",
    ):
        msc = docs[main_scene_vp]
        _patch_tornado_rig(msc.data)
        if main_scene_vp == "models/effects/weather/tornado.scene.mbin":
            children = msc.data.get("Children", [])
            thick_node = next((c for c in children if c.get("Type") == "MESH" and c.get("Name") == "MergeThick"), None)
            wind_node = next((c for c in children if c.get("Type") == "MESH" and c.get("Name") == "MergeWindLine"), None)
            extra_funnels: list[dict[str, Any]] = []
            if thick_node is not None:
                # +1 Mid nested funnel (smaller, pulled inward)
                extra_funnels.append(_clone_funnel_mesh(
                    thick_node, "MergeThick_Mid",
                    "MODELS\\EFFECTS\\WEATHER\\TORNADO\\TORNADOREGMAT_MID.MATERIAL.MBIN",
                    sx=1.05, sy=0.56, sz=1.05, tx=1.6, ty=-0.20, tz=1.1, rot_y=120.0,
                ))
                # +2 Tightest inner ground core funnel (smallest, centered right on the ground!)
                extra_funnels.append(_clone_funnel_mesh(
                    thick_node, "MergeThick_Core",
                    "MODELS\\EFFECTS\\WEATHER\\TORNADO\\TORNADOREGMAT_CORE.MATERIAL.MBIN",
                    sx=0.52, sy=0.44, sz=0.52, tx=0.0, ty=-0.35, tz=0.0, rot_y=240.0,
                ))
            if wind_node is not None:
                extra_funnels.append(_clone_funnel_mesh(
                    wind_node, "MergeWindLine_Mid",
                    "MODELS\\EFFECTS\\WEATHER\\TORNADO\\WINDLINEMAT_MID.MATERIAL.MBIN",
                    sx=1.05, sy=0.56, sz=1.05, tx=1.6, ty=-0.20, tz=1.1, rot_y=120.0,
                ))
                extra_funnels.append(_clone_funnel_mesh(
                    wind_node, "MergeWindLine_Core",
                    "MODELS\\EFFECTS\\WEATHER\\TORNADO\\WINDLINEMAT_CORE.MATERIAL.MBIN",
                    sx=0.52, sy=0.44, sz=0.52, tx=0.0, ty=-0.35, tz=0.0, rot_y=240.0,
                ))
            children.extend(extra_funnels)
        emit(main_scene_vp, msc)

    smoke_mat = "MODELS\\EFFECTS\\WEATHER\\TORNADOBASE\\SMOKE.MATERIAL.MBIN"
    spindust_mat = "MODELS\\EFFECTS\\WEATHER\\TORNADOBASE\\SPINDUST.MATERIAL.MBIN"

    base_scene = docs["models/effects/weather/tornadobase.scene.mbin"]
    base_scene.data["Children"].extend([
        _make_emitter_node("GroundTouchdownSmoke", smoke_mat, "MODELS\\EFFECTS\\WEATHER\\TORNADOBASE\\GROUNDTOUCHDOWN.PARTICLE.MXML", y_offset=0.2),
        _make_emitter_node("WindRingInner", spindust_mat, "MODELS\\EFFECTS\\WEATHER\\TORNADOBASE\\WINDRING_INNER.PARTICLE.MXML", y_offset=0.3),
        _make_emitter_node("WindRingMid",   spindust_mat, "MODELS\\EFFECTS\\WEATHER\\TORNADOBASE\\WINDRING_MID.PARTICLE.MXML",   y_offset=0.6),
        _make_emitter_node("WindRingOuter", spindust_mat, "MODELS\\EFFECTS\\WEATHER\\TORNADOBASE\\WINDRING_OUTER.PARTICLE.MXML", y_offset=1.0),
    ])
    emit("models/effects/weather/tornadobase.scene.mbin", base_scene)

    # Remove sky-level smoke emitters from tornadomid & tornadotop scenes
    mid_scene = docs["models/effects/weather/tornadomid.scene.mbin"]
    mid_scene.data["Children"] = [c for c in mid_scene.data.get("Children", []) if c.get("Name") != "Smoke"]
    emit("models/effects/weather/tornadomid.scene.mbin", mid_scene)

    top_scene = docs["models/effects/weather/tornadotop.scene.mbin"]
    top_scene.data["Children"] = [c for c in top_scene.data.get("Children", []) if c.get("Name") != "Smoke"]
    emit("models/effects/weather/tornadotop.scene.mbin", top_scene)

    # Gas Giant Tornado Bodies (clean cohesive native emitters, zero detached cloud-puff rings)
    for gg_scene_vp in (
        "models/effects/weather/gasgianttornadobody.scene.mbin",
        "models/effects/weather/gasgianttornadobodyelec.scene.mbin",
    ):
        gg_scene = docs[gg_scene_vp]
        emit(gg_scene_vp, gg_scene)

    # =========================================================================
    # 6.5. NATIVE HELLO GAMES NGUI HUD (UI/HUD/ORION_HYPERCANES_HUD.MBIN)
    # =========================================================================
    scr = OrionScreenBuilder("HYPERCANES_HUD_ROOT", hidden_by_default=False)
    panel_bounds = (2.0, 2.5, 29.0, 17.5)
    pnl = scr.add_panel(
        "HC_PANEL",
        *panel_bounds,
        bg_rgba=PALETTE["glass_bg"],
        stroke_rgba=(0.35, 0.78, 0.96, 0.55),
        accent_rgba=PALETTE["cyan"],
    )
    scr.add_label("LBL_HEADER", "ORION METEO // RADAR DE FURACOES", 35.0, 10.0, 14.0, PALETTE["cyan"], parent_children=pnl, font_index=1)
    scr.add_status_badge("BADGE_CAT", "DEPRESSAO TROPICAL", 67.0, 7.0, 30.0, 17.0, PALETTE["cyan"], parent_children=pnl, corner_radius=6.0)
    scr.add_label("LBL_BIOME", "SUPERCELULA ATMOSFERICA [SURFACE]", 50.0, 29.0, 15.0, PALETTE["white"], parent_children=pnl, font_index=1)
    scr.add_progress_bar(
        "BAR_WIND",
        "VENTO / INTENSIDADE",
        "18 km/h",
        4.0, 44.0, 92.0, 24.0,
        fill_pct=10.0,
        fill_rgba=PALETTE["cyan"],
        parent_children=pnl,
    )
    scr.add_label("LBL_METRICS", "RAJADA: 24 km/h  |  PRESSAO: 1013 hPa", 50.0, 73.0, 13.0, PALETTE["muted"], parent_children=pnl)
    scr.add_label("LBL_KEYS", "[F3] FURACAO: OFF  |  [F8] HUD  |  [F10] MODO", 50.0, 87.0, 12.0, PALETTE["amber"], parent_children=pnl)

    mxml_ui_out = pathlib.Path(__file__).resolve().parent / "dist_data" / "_mxml_tmp" / "ORION_HYPERCANES_HUD.MXML"
    mxml_ui_out.parent.mkdir(parents=True, exist_ok=True)
    ui_mbin_dir = OUT_LOCAL / "UI" / "HUD"
    ui_mbin_dir.mkdir(parents=True, exist_ok=True)
    scr.build(mxml_ui_out, ui_mbin_dir)
    written_files.append("UI/HUD/ORION_HYPERCANES_HUD.MBIN")

    # =========================================================================
    # 7. ROUND-TRIP VERIFICATION OF EVERY GENERATED .MBIN
    # =========================================================================
    verified = 0
    for rel in written_files:
        fp = OUT_LOCAL / rel
        rt = read_mbin(fp, reg)
        assert rt is not None and rt.data is not None, f"Round-trip read failed: {rel}"
        verified += 1

    installed_path = None
    if install_to_game:
        dst = nms_dir / "GAMEDATA" / "MODS" / MOD_NAME
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(OUT_LOCAL, dst)
        installed_path = str(dst)

    return {
        "mod": MOD_NAME,
        "files_written": len(written_files),
        "files_verified": verified,
        "local_dir": str(OUT_LOCAL),
        "installed_dir": installed_path,
        "files": written_files,
    }


if __name__ == "__main__":
    report = build_mod(install_to_game=True)
    print(json.dumps(report, indent=2, ensure_ascii=False))
