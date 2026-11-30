"""Orion Modular Mod SDK — Unified, Reusable Builder for Any No Man's Sky Mod.

Provides clean, declarative Python & JSON building blocks so ANY Orion mod can create:
  1. Inventory / Craftable Items (`ItemSpec` -> `NMS_REALITY_GCPRODUCTTABLE.MBIN`)
  2. Technologies (`TechSpec` -> `NMS_REALITY_GCTECHNOLOGYTABLE.MBIN`)
  3. Custom 3D Buildable Models (`BuildableModelSpec` -> `.GEOMETRY.MBIN.PC` + `.DATA` +
     `.SCENE.MBIN` + solid `COLLISION` + `*_PLACEMENT.SCENE/ENTITY` + 256x256 `.DDS` card +
     all 7 BaseBuilding tables + PT-BR/EN localization)
     Accepts: `ProceduralModel`, local `.glb/.gltf/.obj/.stl/.zip`, direct HTTP(S) URL, or vanilla `.SCENE.MBIN`.
  4. Automatic PT-BR & EN localization injection (`nms_loc10_*.mbin`)
  5. Automatic PNG/JPG/RGBA -> uncompressed BGRA8 `.DDS` icon conversion
  6. One-call `.build(out_dir)` and `.install()` (auto-copies to `GAMEDATA/MODS/<ModName>`)
  7. Declarative JSON manifest support (`OrionModBuilder.from_manifest("orion_mod.json")`)

Example:
    from toolchain.platform.mod_sdk import OrionModBuilder, ItemSpec, BuildableModelSpec

    mod = OrionModBuilder("MyAwesomeMod")
    mod.add_item(ItemSpec(
        id="MY_CRYSTAL",
        name_en="ORION CRYSTAL",
        desc_en="Rare energetic crystal.",
        base_value=50000,
    ))
    mod.add_buildable_model(BuildableModelSpec(
        id="MY_STATUE",
        source="assets/statue.fbx",
        textures_dir="assets/textures",
        name_en="CUSTOM STATUE",
        height=2.0,
        base_only=True,
    ))
    mod.build(validate_1to1=True)
    mod.install()
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, Union

from toolchain.ui_tokens.config import detect_nms_game_dir
from toolchain.platform.mbin_delta import LiveMBINDeltaManager
from toolchain.platform.model_converter import (
    _sanitize_name,
    load_any_model,
    normalize_model,
)
from toolchain.platform.procedural_3d import (
    ProceduralModel,
    compile_to_nms,
    render_build_icon_dds,
    save_image_as_dds,
)
from toolchain.mbin import SchemaRegistry, read_mbin, write_mbin
from toolchain.mbin.delta import MBINDelta


# ============================================================================
# Modular Specs (Dataclasses)
# ============================================================================
@dataclass
class RecipeIngredient:
    id: str = "CARBON"
    amount: int = 10
    inventory_type: str = "Substance"  # "Substance" | "Product"

    def to_nms(self) -> dict[str, Any]:
        return {
            "ID": self.id.upper(),
            "Type": {"InventoryType": self.inventory_type},
            "Amount": int(self.amount),
        }


@dataclass
class ItemSpec:
    """Declarative specification for an inventory/craftable NMS Product."""
    id: str
    name_pt: str = ""
    name_en: Optional[str] = None
    subtitle_pt: str = "Custom Orion Item"
    subtitle_en: Optional[str] = None
    desc_pt: str = "Item created with the Orion Modular Mod SDK."
    desc_en: Optional[str] = None
    clone_from: str = "HYPERFUEL1"
    base_value: int = 10000
    stack_multiplier: int = 10
    icon_source: Optional[Union[str, Path]] = None   # PNG/JPG/DDS or None (auto-generated sci-fi DDS)
    icon_preset: str = "auto"                        # "auto" | crystal | orion | chip | droid | weapon | fuel | shield | scanner | pet | cube
    icon_tier: str = "rare"                          # common | uncommon | rare | epic | legendary | exotic | tech
    icon_color_rgb: Optional[tuple[int, int, int]] = None
    recipe: list[RecipeIngredient] = field(default_factory=list)
    unlock_in_default_save: bool = True


@dataclass
class TechSpec:
    """Declarative specification for an installable NMS Technology."""
    id: str
    name_pt: str = ""
    name_en: Optional[str] = None
    subtitle_pt: str = "Custom Orion Technology"
    subtitle_en: Optional[str] = None
    desc_pt: str = "Technology created with the Orion Modular Mod SDK."
    desc_en: Optional[str] = None
    clone_from: str = "UT_SCAN"
    icon_source: Optional[Union[str, Path]] = None
    icon_preset: str = "auto"
    icon_tier: str = "tech"
    icon_color_rgb: Optional[tuple[int, int, int]] = None
    recipe: list[RecipeIngredient] = field(default_factory=list)
    unlock_in_default_save: bool = True


@dataclass
class ProjectileSpec:
    """Declarative specification for a custom NMS projectile (`PROJECTILETABLE.MBIN`)."""
    id: str
    clone_from: str = "TURRETINT"
    default_damage: int = 30
    default_speed: float = 140.0
    radius: float = 0.65
    projectile_class: str = "Player"  # "Player" | "Ship" | "Robot" | "CorruptSentinel"
    damage_type: str = "Gun"


@dataclass
class AntagonistPatchSpec:
    """Declarative delta patch that injects `cGcAntagonistComponentData` into vanilla entity MBINs."""
    entity_vpaths: list[str]
    group: str = "Sentinels"  # "Player" | "Fiends" | "Creatures" | "Sentinels" | "Turret" | "Walls"
    scariness: float = 1.0
    comprehension: float = 0.8


@dataclass
class TurretBehaviorSpec:
    """Declarative autonomous base-defense turret behavior (dual-collider Base Edit compatible)."""
    projectile_id: str = "TURRETINT"
    range_m: float = 80.0
    fov_x: float = 360.0
    fov_y: float = 180.0
    max_yaw_speed: float = 160.0
    max_pitch_speed: float = 120.0
    burst_count: int = 6
    burst_time: float = 0.12
    shoot_pause: float = 0.8
    target_groups: list[str] = field(default_factory=lambda: ["Fiends", "Creatures", "Sentinels"])
    ignore_player_damage: bool = True
    dual_base_edit_collider: bool = True


@dataclass
class BuildableModelSpec:
    """Declarative specification for a placeable 3D Build-Menu object."""
    id: str
    source: Union[ProceduralModel, str, Path]  # ProceduralModel | .glb/.gltf/.obj/.stl/.fbx/.zip | vanilla *.SCENE.MBIN
    name_pt: str = ""
    name_en: Optional[str] = None
    subtitle_pt: str = "Custom Orion Structure"
    subtitle_en: Optional[str] = None
    desc_pt: str = "Custom 3D model compiled with 1:1 PBR materials and collision via the Orion SDK."
    desc_en: Optional[str] = None
    height: float = 1.6
    rotate_x_deg: float = 0.0
    rotate_y_deg: float = 0.0
    material_mode: str = "lambert"
    group: str = "PLANET_TECH"
    subgroup: str = "PLANETPORTABLE"
    base_only: bool = False                          # If True: buildable ONLY in planetary bases (not wild planet or freighter)
    buildable_on_planet: bool = True
    buildable_on_planet_base: bool = True
    buildable_on_freighter: bool = True
    can_pick_up: bool = True
    clone_object_from: str = "BUILDSIGNAL"
    clone_part_from: str = "_BUILDSIGNAL"
    base_value: int = 1000
    recipe: list[RecipeIngredient] = field(default_factory=lambda: [RecipeIngredient("FUEL1", 1, "Substance")])
    icon_source: Optional[Union[str, Path]] = None  # Optional override; defaults to auto-rendered 3D DDS card!
    textures_dir: Optional[Union[str, Path]] = None  # Optional folder of PBR PNG/JPG textures (auto DXT1+ATI2!)
    pbr_textures: Optional[dict[str, Any]] = None    # Optional per-submesh PBR texture map overrides
    texture_size: int = 512                          # Power-of-two DDS size (256/512/1024)
    anim_clips: Optional[list[Any]] = None          # Optional list of AnimClip or declarative anim dicts
    auto_animate: Optional[str] = None              # "auto" (glTF anims) | "idle" | "turret" | "hover" | "spin" | "float" | "r2d2" | "b1" | "grogu"
    collision_mode: str = "box"                     # "box" | "compound" | "capsule" | "sphere" | "mesh"
    role: str = "prop"                              # "prop" | "turret" | "droid" | "static"
    bone_map: Optional[dict[str, str]] = None       # Optional submesh -> bone name overrides
    skeleton: Optional[list[dict[str, Any]]] = None # Optional custom bone hierarchy [{"name", "parent", "pos"}]
    turret: Optional[TurretBehaviorSpec] = None     # Optional turret behavior (auto-enabled when role=="turret")
    extra_entity_components: Optional[list[dict[str, Any]]] = None
    extra_scene_nodes: Optional[list[dict[str, Any]]] = None
    extra_bone_children: Optional[dict[str, list[dict[str, Any]]]] = None
    unlock_in_default_save: bool = True
    unlock_in_tree: bool = True


# ============================================================================
# Shared Helpers (Icons & Localization)
# ============================================================================
def _make_loc_entry(key: str, ptbr: str, en: str) -> dict[str, str]:
    return {
        "Id": key,
        "English": en,
        "French": en,
        "Italian": en,
        "German": en,
        "Spanish": en,
        "Russian": en,
        "Polish": en,
        "Dutch": en,
        "Portuguese": ptbr,
        "LatinAmericanSpanish": en,
        "BrazilianPortuguese": ptbr,
        "SimplifiedChinese": en,
        "TraditionalChinese": en,
        "TencentChinese": "",
        "Korean": en,
        "Japanese": en,
        "USEnglish": en,
    }


def _build_icon_dds(
    out_dds: Path,
    icon_source: Optional[Union[str, Path]] = None,
    label: str = "ORION",
    accent_rgb: Optional[tuple[int, int, int]] = None,
    preset: str = "auto",
    tier: str = "rare",
    size: int = 256,
) -> Path:
    """Create a 256x256 NMS-style uncompressed BGRA8 `.DDS` icon automatically."""
    from toolchain.platform.icon_generator import generate_nms_icon

    return generate_nms_icon(
        out_dds,
        preset=preset,
        tier=tier,
        hint_text=label,
        accent_rgb=accent_rgb,
        source_image=icon_source,
        size=size,
    )


def _prepare_turret_rig_and_nodes(
    pmodel: ProceduralModel,
) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    """Ensure NMS turret skeleton (`J_Root`->`JointBase`->`JointRotator`->`JointBarrel` + optional `JNT_radar`)
    and auto-compute `BARRELEND*`, `LASER`, `LASER0`, `TurretAlertLight`, `TURRETORIGIN` locators.
    """
    from toolchain.platform.procedural_3d import _compute_bone_world_positions, _nms_jenkins_hash

    all_v = [v for sm in pmodel.submeshes.values() for v in sm.vertices]
    mny = min((v[1] for v in all_v), default=0.0)
    mxy = max((v[1] for v in all_v), default=1.6)
    total_h = max(mxy - mny, 0.5)

    alias_map = {
        "JNT_ROOT": "J_Root",
        "ROOT_JNT": "J_Root",
        "JNT_TURRET": "JointBase",
        "BASE_JNT": "JointBase",
        "TURRET_JNT": "JointBase",
        "JNT_ROTATOR": "JointRotator",
        "JNT_GUN": "JointBarrel",
        "GUN_JNT": "JointBarrel",
        "BARREL_JNT": "JointBarrel",
        "CENTER_JNT": "JointBase",
    }
    old_world = _compute_bone_world_positions(pmodel.bones)
    remapped_world: dict[str, tuple[float, float, float]] = {}
    has_radar = False
    for b in pmodel.bones:
        canon = alias_map.get(b.name.upper(), b.name)
        remapped_world[canon] = old_world.get(b.name, b.pos)
        if "RADAR" in canon.upper():
            has_radar = True

    for sm in pmodel.submeshes.values():
        if sm.parent_bone:
            sm.parent_bone = alias_map.get(sm.parent_bone.upper(), sm.parent_bone)
        else:
            up = sm.name.upper()
            if "BASE" in up:
                sm.parent_bone = "J_Root"
            elif any(k in up for k in ("GUN", "BARREL", "CANNON", "MUZZLE")):
                sm.parent_bone = "JointBarrel"
            elif any(k in up for k in ("RADAR", "DISH", "SCAN")):
                sm.parent_bone = "JNT_radar"
                has_radar = True
            else:
                sm.parent_bone = "JointBase"
        if sm.parent_bone and "RADAR" in sm.parent_bone.upper():
            has_radar = True

    root_pos = remapped_world.get("J_Root", (0.0, 0.0, 0.0))
    base_world = remapped_world.get("JointBase", (root_pos[0], root_pos[1] + 0.35 * total_h, root_pos[2]))
    barrel_world = remapped_world.get("JointBarrel", (base_world[0], base_world[1] + 0.18 * total_h, base_world[2]))
    radar_world = remapped_world.get("JNT_radar", (base_world[0] - 0.18 * total_h, base_world[1] + 0.35 * total_h, base_world[2]))

    pmodel.bones.clear()
    pmodel.add_bone("J_Root", None, root_pos)
    pmodel.add_bone("JointBase", "J_Root", (base_world[0] - root_pos[0], base_world[1] - root_pos[1], base_world[2] - root_pos[2]))
    pmodel.add_bone("JointRotator", "JointBase", (0.0, 0.0, 0.0))
    pmodel.add_bone("JointBarrel", "JointRotator", (barrel_world[0] - base_world[0], barrel_world[1] - base_world[1], barrel_world[2] - base_world[2]))
    if has_radar:
        pmodel.add_bone("JNT_radar", "JointBase", (radar_world[0] - base_world[0], radar_world[1] - base_world[1], radar_world[2] - base_world[2]))

    barrel_bones = [(k, pos) for k, pos in old_world.items() if "BARREL" in k.upper() and k.upper() not in ("JOINTBARREL", "BARREL_JNT")]
    gun_verts = [v for sm in pmodel.submeshes.values() if sm.parent_bone == "JointBarrel" for v in sm.vertices]
    if gun_verts:
        g_mxx = max(v[0] for v in gun_verts)
        g_mny = min(v[1] for v in gun_verts)
        g_mxy = max(v[1] for v in gun_verts)
        g_mnz = min(v[2] for v in gun_verts)
        g_mxz = max(v[2] for v in gun_verts)
        fwd_x = max(0.35, g_mxx - barrel_world[0])
    else:
        g_mny, g_mxy = barrel_world[1] - 0.15 * total_h, barrel_world[1] + 0.15 * total_h
        g_mnz, g_mxz = barrel_world[2] - 0.25 * total_h, barrel_world[2] + 0.25 * total_h
        fwd_x = 0.55 * total_h

    barrel_children: list[dict[str, Any]] = []
    if barrel_bones:
        for idx, (_bname, bpos) in enumerate(sorted(barrel_bones)[:4]):
            loc_name = "BARRELEND" if idx == 0 else f"BARRELEND{idx}"
            barrel_children.append({
                "Name": loc_name,
                "NameHash": _nms_jenkins_hash(loc_name),
                "Type": "LOCATOR",
                "Transform": {
                    "TransX": max(fwd_x, bpos[0] - barrel_world[0]),
                    "TransY": bpos[1] - barrel_world[1],
                    "TransZ": bpos[2] - barrel_world[2],
                    "RotX": 0.0, "RotY": 0.0, "RotZ": 0.0, "ScaleX": 1.0, "ScaleY": 1.0, "ScaleZ": 1.0,
                },
                "PlatformExclusion": 0, "Attributes": [], "Children": [],
            })
    else:
        spread_z = max(0.12, (g_mxz - g_mnz) * 0.32)
        spread_y = max(0.08, (g_mxy - g_mny) * 0.28)
        for loc_name, tx, ty, tz in [
            ("BARRELEND", fwd_x, spread_y, -spread_z),
            ("BARRELEND1", fwd_x, spread_y, spread_z),
            ("BARRELEND2", fwd_x, -spread_y, -spread_z),
            ("BARRELEND3", fwd_x, -spread_y, spread_z),
        ]:
            barrel_children.append({
                "Name": loc_name,
                "NameHash": _nms_jenkins_hash(loc_name),
                "Type": "LOCATOR",
                "Transform": {
                    "TransX": tx, "TransY": ty, "TransZ": tz,
                    "RotX": 0.0, "RotY": 0.0, "RotZ": 0.0, "ScaleX": 1.0, "ScaleY": 1.0, "ScaleZ": 1.0,
                },
                "PlatformExclusion": 0, "Attributes": [], "Children": [],
            })

    barrel_children.extend([
        {
            "Name": "LASER",
            "NameHash": _nms_jenkins_hash("LASER"),
            "Type": "LOCATOR",
            "Transform": {"TransX": fwd_x * 0.6, "TransY": 0.0, "TransZ": 0.0, "RotX": 0.0, "RotY": 90.0, "RotZ": 0.0, "ScaleX": 1.0, "ScaleY": 1.0, "ScaleZ": 1.0},
            "PlatformExclusion": 0, "Attributes": [], "Children": [],
        },
        {
            "Name": "LASER0",
            "NameHash": _nms_jenkins_hash("LASER0"),
            "Type": "LOCATOR",
            "Transform": {"TransX": 0.2, "TransY": 0.2, "TransZ": 0.0, "RotX": 0.0, "RotY": 90.0, "RotZ": 0.0, "ScaleX": 1.0, "ScaleY": 1.0, "ScaleZ": 1.0},
            "PlatformExclusion": 0, "Attributes": [], "Children": [],
        },
        {
            "Name": "TurretAlertLight",
            "NameHash": _nms_jenkins_hash("TurretAlertLight"),
            "Type": "LIGHT",
            "Transform": {"TransX": fwd_x * 0.4, "TransY": 0.25, "TransZ": 0.0, "RotX": 0.0, "RotY": 0.0, "RotZ": 0.0, "ScaleX": 1.0, "ScaleY": 1.0, "ScaleZ": 1.0},
            "PlatformExclusion": 0,
            "Attributes": [
                {"Name": "FOV", "Value": "360.000000"}, {"Name": "FALLOFF", "Value": "2.000000"},
                {"Name": "INTENSITY", "Value": "3.000000"}, {"Name": "RADIUS", "Value": "6.000000"},
                {"Name": "COL_R", "Value": "1.000000"}, {"Name": "COL_G", "Value": "0.220000"},
                {"Name": "COL_B", "Value": "0.120000"}, {"Name": "COOKIE_IDX", "Value": "-1"},
                {"Name": "VOLUMETRIC", "Value": "0.000000"}, {"Name": "LIGHTLAYERS", "Value": "3"},
            ],
            "Children": [],
        },
    ])

    extra_scene_nodes = [
        {
            "Name": "TURRETORIGIN",
            "NameHash": _nms_jenkins_hash("TURRETORIGIN"),
            "Type": "LOCATOR",
            "Transform": {
                "TransX": barrel_world[0], "TransY": barrel_world[1], "TransZ": barrel_world[2],
                "RotX": 0.0, "RotY": 0.0, "RotZ": 0.0, "ScaleX": 1.0, "ScaleY": 1.0, "ScaleZ": 1.0,
            },
            "PlatformExclusion": 0, "Attributes": [], "Children": [],
        }
    ]
    return extra_scene_nodes, {"JointBarrel": barrel_children}


def _patch_turret_entity(
    physics_entity_path: Path,
    rel_dir: str,
    mid: str,
    turret_spec: TurretBehaviorSpec,
    anim_clips: list[Any],
    delta_mgr: LiveMBINDeltaManager,
    reg: SchemaRegistry,
) -> None:
    """Clone vanilla `spacebase/turret.entity.mbin` (without cTkSketchComponentData) and wire turret + anims."""
    v_turret_ent = delta_mgr.extract_vanilla_mbin(
        "models/planets/biomes/common/buildings/parts/buildableparts/spacebase/turret/entities/turret.entity.mbin"
    )
    turret_ent_doc = read_mbin(v_turret_ent, reg)
    turret_ent_doc.data["Components"] = [
        c for c in turret_ent_doc.data.get("Components", [])
        if not (isinstance(c, dict) and c.get("__template__") == "cTkSketchComponentData")
    ]

    idle_vpath = f"{rel_dir}/ANIMS/{mid}_IDLE.ANIM.MBIN"
    deploy_vpath = f"{rel_dir}/ANIMS/{mid}_DEPLOY.ANIM.MBIN"
    retract_vpath = f"{rel_dir}/ANIMS/{mid}_RETRACT.ANIM.MBIN"
    clip_frames = {c.name.upper(): c.frame_count for c in anim_clips} if anim_clips else {}
    idle_fc = clip_frames.get("IDLE", 120)
    deploy_fc = clip_frames.get("DEPLOY", idle_fc)
    retract_fc = clip_frames.get("RETRACT", idle_fc)
    if "DEPLOY" not in clip_frames:
        deploy_vpath = idle_vpath
    if "RETRACT" not in clip_frames:
        retract_vpath = idle_vpath

    target_set = {g.lower() for g in turret_spec.target_groups}
    for comp in turret_ent_doc.data.get("Components", []):
        tpl = comp.get("__template__") if isinstance(comp, dict) else None
        if tpl == "cGcAntagonistComponentData":
            comp["Group"] = {"AntagonistGroup": "Player"}
            comp["Enemies"][0] = {"GrudgeFactor": 0.0, "HatredFactor": 0.0, "Perceptions": []}
            comp["Enemies"][1] = {"GrudgeFactor": 1.0 if "fiends" in target_set else 0.0, "HatredFactor": 100.0 if "fiends" in target_set else 0.0, "Perceptions": ["LASER", "SCAN"] if "fiends" in target_set else []}
            comp["Enemies"][2] = {"GrudgeFactor": 1.0 if "creatures" in target_set else 0.0, "HatredFactor": 100.0 if "creatures" in target_set else 0.0, "Perceptions": ["LASER", "SCAN"] if "creatures" in target_set else []}
            comp["Enemies"][3] = {"GrudgeFactor": 1.0 if "sentinels" in target_set else 0.0, "HatredFactor": 100.0 if "sentinels" in target_set else 0.0, "Perceptions": ["LASER", "SCAN"] if "sentinels" in target_set else []}
            comp["Friends"][0] = {"ArticulationFactor": 0.8, "Perceptions": ["NETWORK"]}
            for perc in comp.get("Perceptions", []):
                if perc["Id"] in ("SCAN", "LASER"):
                    perc["Range"] = float(turret_spec.range_m)
                    perc["XFOV"] = float(turret_spec.fov_x)
                    perc["YFOV"] = float(turret_spec.fov_y)
                    perc["ViewShape"] = "Cone"
                    perc["Raycast"] = False
                    perc["SenseLocator"] = "LASER0" if perc["Id"] == "SCAN" else "LASER"
        elif tpl == "cGcBaseDefenceComponentData":
            comp["PrioritiseThreats"] = False
            comp["SearchTime"] = 15.0
            comp["LostUncertaintyThreshold"] = 12.0
            comp["Triggers"] = [
                {"PerceptionId": "LASER", "ActiveWhenIdle": True, "ActiveWhenSearching": True, "ActiveWhenTargetAcquired": True, "LaserEffectId": "TURRET_POINTER"},
                {"PerceptionId": "SCAN", "ActiveWhenIdle": True, "ActiveWhenSearching": True, "ActiveWhenTargetAcquired": True, "LaserEffectId": ""},
            ]
        elif tpl == "cGcTurretComponentData":
            comp["GunType"] = "Projectile"
            comp["ProjectileId"] = turret_spec.projectile_id
            comp["ProjectileMuzzleFlashId"] = "TURRETINT"
            comp["LaserEffectId"] = "BASE_TURRET_L"
            comp["LaserMuzzleFlashId"] = "BASE_TURRET"
            comp["TargetFilter"] = "Any"
            comp["TurretAimOffset"] = 0.0
            comp["TurretAngle"] = float(turret_spec.fov_x)
            comp["TurretRange"] = float(turret_spec.range_m)
            comp["TurretProjectileRange"] = float(turret_spec.range_m)
            comp["TurretMaxDownAngle"] = 55.0
            comp["TurretMaxYawTurnSpeedDegPerSec"] = float(turret_spec.max_yaw_speed)
            comp["TurretMaxPitchTurnSpeedDegPerSec"] = float(turret_spec.max_pitch_speed)
            comp["TurretBurstCount"] = int(turret_spec.burst_count)
            comp["TurretBurstTime"] = float(turret_spec.burst_time)
            comp["TurretShootPauseTime"] = float(turret_spec.shoot_pause)
            comp["CanMoveDuringBurst"] = True
            comp["FireInTurretFacing"] = False
        elif tpl == "cGcShootableComponentData":
            comp["Health"] = 9999999
            comp["IgnorePlayer"] = bool(turret_spec.ignore_player_damage)
            comp["AutoAimTarget"] = False
        elif tpl == "cTkAudioComponentData":
            comp["Ambient"] = "Obj_Base_Power_Generator"
            comp["MaxDistance"] = 90
        elif tpl == "cTkAnimationComponentData":
            if anim_clips:
                comp["Idle"]["Anim"] = "IDLE"
                comp["Idle"]["Filename"] = idle_vpath
                comp["Idle"]["FrameEnd"] = idle_fc
                comp["Idle"]["Active"] = True
                comp["Idle"]["Has30HzFrames"] = True
                for a in comp.get("Anims", []):
                    if a["Anim"] == "DEPLOY":
                        a["Filename"] = deploy_vpath
                        a["FrameEnd"] = deploy_fc
                        a["Has30HzFrames"] = True
                    elif a["Anim"] == "RETRACT":
                        a["Filename"] = retract_vpath
                        a["FrameEnd"] = retract_fc
                        a["Has30HzFrames"] = True
                    elif a["Anim"] == "INACTIVEIDLE":
                        a["Filename"] = idle_vpath
                        a["FrameEnd"] = idle_fc
                        a["Has30HzFrames"] = True

    write_mbin(turret_ent_doc, physics_entity_path, reg)


# ============================================================================
# OrionModBuilder — Main Modular Orchestrator
# ============================================================================
class OrionModBuilder:
    """Modular builder for ANY No Man's Sky mod (items, technologies, 3D models, localization)."""

    def __init__(
        self,
        mod_name: str,
        out_mod_dir: Optional[Union[str, Path]] = None,
        registry: Optional[SchemaRegistry] = None,
    ) -> None:
        self.mod_name = mod_name
        self.mod_slug = _sanitize_name(mod_name, "ORION_MOD")
        self.out_mod_dir = Path(out_mod_dir) if out_mod_dir else (Path("mods_projects") / mod_name / "output" / "MOD")
        self.registry = registry or SchemaRegistry.load_or_extract()
        self.items: list[ItemSpec] = []
        self.techs: list[TechSpec] = []
        self.models: list[BuildableModelSpec] = []
        self.projectiles: list[ProjectileSpec] = []
        self.antagonist_patches: list[AntagonistPatchSpec] = []
        self.custom_deltas: list[MBINDelta] = []
        self._last_report: dict[str, Any] = {}

    def add_item(self, spec: ItemSpec) -> "OrionModBuilder":
        self.items.append(spec)
        return self

    def add_technology(self, spec: TechSpec) -> "OrionModBuilder":
        self.techs.append(spec)
        return self

    def add_buildable_model(self, spec: BuildableModelSpec) -> "OrionModBuilder":
        self.models.append(spec)
        return self

    def add_projectile(self, spec: ProjectileSpec) -> "OrionModBuilder":
        self.projectiles.append(spec)
        return self

    def add_antagonist_patch(self, spec: AntagonistPatchSpec) -> "OrionModBuilder":
        self.antagonist_patches.append(spec)
        return self

    def add_delta(self, delta: MBINDelta) -> "OrionModBuilder":
        self.custom_deltas.append(delta)
        return self

    @classmethod
    def from_manifest(
        cls,
        manifest_path: Union[str, Path],
        out_mod_dir: Optional[Union[str, Path]] = None,
        registry: Optional[SchemaRegistry] = None,
    ) -> "OrionModBuilder":
        """Load a complete mod definition from a declarative JSON file (`orion_mod.json`)."""
        mpath = Path(manifest_path).resolve()
        raw = json.loads(mpath.read_text(encoding="utf-8"))
        builder = cls(
            mod_name=raw["mod_name"],
            out_mod_dir=out_mod_dir or (mpath.parent / "output" / "MOD"),
            registry=registry,
        )
        base_dir = mpath.parent

        def _resolve_opt(p: Optional[str]) -> Optional[str]:
            if not p:
                return None
            if p.upper().startswith("MODELS/"):
                return p
            cand = Path(p)
            return str(cand if cand.is_absolute() else (base_dir / cand))

        def _parse_recipe(lst: list[dict[str, Any]]) -> list[RecipeIngredient]:
            return [
                RecipeIngredient(
                    id=r["id"],
                    amount=int(r.get("amount", 10)),
                    inventory_type=r.get("type", "Substance"),
                )
                for r in lst
            ]

        for it in raw.get("items", []):
            builder.add_item(ItemSpec(
                id=it["id"],
                name_pt=it["name_pt"],
                name_en=it.get("name_en"),
                subtitle_pt=it.get("subtitle_pt", "Item Customizado Orion"),
                subtitle_en=it.get("subtitle_en"),
                desc_pt=it.get("desc_pt", "Item criado via Orion SDK."),
                desc_en=it.get("desc_en"),
                clone_from=it.get("clone_from", "HYPERFUEL1"),
                base_value=int(it.get("base_value", 10000)),
                stack_multiplier=int(it.get("stack_multiplier", 10)),
                icon_source=_resolve_opt(it.get("icon")),
                icon_preset=it.get("icon_preset", "auto"),
                icon_tier=it.get("icon_tier", "rare"),
                icon_color_rgb=tuple(it["icon_color_rgb"]) if "icon_color_rgb" in it else None,
                recipe=_parse_recipe(it.get("recipe", [])),
                unlock_in_default_save=bool(it.get("unlock_in_default_save", True)),
            ))

        for tc in raw.get("technologies", []):
            builder.add_technology(TechSpec(
                id=tc["id"],
                name_pt=tc.get("name_pt", ""),
                name_en=tc.get("name_en"),
                subtitle_pt=tc.get("subtitle_pt", "Custom Orion Technology"),
                subtitle_en=tc.get("subtitle_en"),
                desc_pt=tc.get("desc_pt", "Technology created via the Orion SDK."),
                desc_en=tc.get("desc_en"),
                clone_from=tc.get("clone_from", "UT_SCAN"),
                icon_source=_resolve_opt(tc.get("icon")),
                icon_preset=tc.get("icon_preset", "auto"),
                icon_tier=tc.get("icon_tier", "tech"),
                icon_color_rgb=tuple(tc["icon_color_rgb"]) if "icon_color_rgb" in tc else None,
                recipe=_parse_recipe(tc.get("recipe", [])),
                unlock_in_default_save=bool(tc.get("unlock_in_default_save", True)),
            ))

        for md in raw.get("models", []):
            builder.add_buildable_model(BuildableModelSpec(
                id=md["id"],
                source=_resolve_opt(md["source"]) or md["source"],
                name_pt=md.get("name_pt", ""),
                name_en=md.get("name_en"),
                subtitle_pt=md.get("subtitle_pt", "Custom Orion Structure"),
                subtitle_en=md.get("subtitle_en"),
                desc_pt=md.get("desc_pt", "Custom 3D model compiled via the Orion SDK."),
                desc_en=md.get("desc_en"),
                height=float(md.get("height", 1.6)),
                rotate_x_deg=float(md.get("rotate_x_deg", 0.0)),
                rotate_y_deg=float(md.get("rotate_y_deg", 0.0)),
                material_mode=md.get("material_mode", "lambert"),
                group=md.get("group", "PLANET_TECH"),
                subgroup=md.get("subgroup", "PLANETPORTABLE"),
                base_only=bool(md.get("base_only", False)),
                buildable_on_planet=bool(md.get("buildable_on_planet", True)),
                buildable_on_planet_base=bool(md.get("buildable_on_planet_base", True)),
                buildable_on_freighter=bool(md.get("buildable_on_freighter", True)),
                can_pick_up=bool(md.get("can_pick_up", True)),
                base_value=int(md.get("base_value", 1000)),
                recipe=_parse_recipe(md.get("recipe", [{"id": "CARBON", "amount": 10}])),
                icon_source=_resolve_opt(md.get("icon")),
                textures_dir=_resolve_opt(md.get("textures_dir")),
                pbr_textures=md.get("pbr_textures"),
                texture_size=int(md.get("texture_size", 512)),
                anim_clips=md.get("animations"),
                auto_animate=md.get("auto_animate"),
                collision_mode=md.get("collision_mode", "box"),
                role=md.get("role", "prop"),
                bone_map=md.get("bone_map"),
                turret=TurretBehaviorSpec(**md["turret"]) if isinstance(md.get("turret"), dict) else None,
                unlock_in_default_save=bool(md.get("unlock_in_default_save", True)),
                unlock_in_tree=bool(md.get("unlock_in_tree", True)),
            ))

        for pr in raw.get("projectiles", []):
            builder.add_projectile(ProjectileSpec(
                id=pr["id"],
                clone_from=pr.get("clone_from", "TURRETINT"),
                default_damage=int(pr.get("default_damage", 30)),
                default_speed=float(pr.get("default_speed", 140.0)),
                radius=float(pr.get("radius", 0.65)),
                projectile_class=pr.get("class", "Player"),
                damage_type=pr.get("damage_type", "Gun"),
            ))

        return builder

    def build(
        self,
        clean: bool = True,
        *,
        validate_1to1: bool = True,
        preview_dir: Optional[Union[str, Path]] = None,
    ) -> dict[str, Any]:
        """Compile all registered items, technologies, 3D models, icons, and deltas into `out_mod_dir`."""
        out = self.out_mod_dir
        if clean and out.exists():
            shutil.rmtree(out)
        out.mkdir(parents=True, exist_ok=True)

        reg = self.registry
        delta_mgr = LiveMBINDeltaManager(registry=reg)
        deltas: dict[str, MBINDelta] = {}

        def _delta(target: str) -> MBINDelta:
            if target not in deltas:
                deltas[target] = MBINDelta(target, mod_id=self.mod_name)
            return deltas[target]

        def _add_loc(prefix: str, name_pt: str, name_en: Optional[str], sub_pt: str, sub_en: Optional[str], desc_pt: str, desc_en: Optional[str]) -> tuple[str, str, str]:
            k_name, k_sub, k_desc = f"{prefix}_NAME", f"{prefix}_SUB", f"{prefix}_DESC"
            en_n = (name_en or name_pt or prefix).upper()
            en_s = sub_en or sub_pt
            en_d = desc_en or desc_pt
            pt_n = (name_pt or name_en or prefix).upper()
            pt_s = sub_pt or en_s
            pt_d = desc_pt or en_d
            for tbl in ("language/nms_loc10_brazilianportuguese.mbin", "language/nms_loc10_english.mbin"):
                dl = _delta(tbl)
                dl.append("Table", entry=_make_loc_entry(k_name, pt_n, en_n))
                dl.append("Table", entry=_make_loc_entry(k_sub, pt_s, en_s))
                dl.append("Table", entry=_make_loc_entry(k_desc, pt_d, en_d))
            return k_name, k_sub, k_desc

        built_items: list[str] = []
        built_techs: list[str] = []
        built_models: list[dict[str, Any]] = []

        # 1. Inventory / Craft Items
        for it in self.items:
            iid = _sanitize_name(it.id, "ORION_ITEM")[:15]
            k_name, k_sub, k_desc = _add_loc(iid, it.name_pt, it.name_en, it.subtitle_pt, it.subtitle_en, it.desc_pt, it.desc_en)
            icon_vpath = f"TEXTURES/UI/FRONTEND/ICONS/ORION/{self.mod_slug}_{iid}.DDS"
            _build_icon_dds(
                out / icon_vpath,
                it.icon_source,
                label=f"{iid} {it.name_pt} {it.desc_pt}",
                accent_rgb=it.icon_color_rgb,
                preset=it.icon_preset,
                tier=it.icon_tier,
            )

            overrides: dict[str, Any] = {
                "ID": iid,
                "Name": k_name,
                "NameLower": k_name,
                "Subtitle": k_sub,
                "Description": k_desc,
                "Icon": {"Filename": icon_vpath, "ResHandle": 0},
                "BaseValue": int(it.base_value),
                "StackMultiplier": int(it.stack_multiplier),
            }
            if it.recipe:
                overrides["Requirements"] = [r.to_nms() for r in it.recipe]
                overrides["IsCraftable"] = True

            _delta("metadata/reality/tables/nms_reality_gcproducttable.mbin").append(
                "Table", entry=overrides, template_where={"ID": it.clone_from}
            )
            if it.unlock_in_default_save:
                _delta("metadata/gamestate/defaultsavedata.mbin").append("State.KnownProducts", entry=iid)
            built_items.append(iid)

        # 2. Technologies
        for tc in self.techs:
            tid = _sanitize_name(tc.id, "ORION_TECH")[:15]
            k_name, k_sub, k_desc = _add_loc(tid, tc.name_pt, tc.name_en, tc.subtitle_pt, tc.subtitle_en, tc.desc_pt, tc.desc_en)
            icon_vpath = f"TEXTURES/UI/FRONTEND/ICONS/ORION/{self.mod_slug}_{tid}.DDS"
            _build_icon_dds(
                out / icon_vpath,
                tc.icon_source,
                label=f"{tid} {tc.name_pt} {tc.desc_pt}",
                accent_rgb=tc.icon_color_rgb,
                preset=tc.icon_preset,
                tier=tc.icon_tier,
            )

            overrides = {
                "ID": tid,
                "Name": k_name,
                "NameLower": k_name,
                "Subtitle": k_sub,
                "Description": k_desc,
                "Icon": {"Filename": icon_vpath, "ResHandle": 0},
            }
            if tc.recipe:
                overrides["Requirements"] = [r.to_nms() for r in tc.recipe]

            _delta("metadata/reality/tables/nms_reality_gctechnologytable.mbin").append(
                "Table", entry=overrides, template_where={"ID": tc.clone_from}
            )
            if tc.unlock_in_default_save:
                _delta("metadata/gamestate/defaultsavedata.mbin").append("State.KnownTech", entry=tid)
            built_techs.append(tid)

        # 3. 3D Buildable Models
        if self.models:
            vanilla_pl_scene = delta_mgr.extract_vanilla_mbin(
                "models/planets/biomes/common/buildings/parts/buildableparts/tech/signalscanner_placement.scene.mbin"
            )
            vanilla_pl_ent = delta_mgr.extract_vanilla_mbin(
                "models/planets/biomes/common/buildings/parts/buildableparts/tech/signalscanner_placement/entities/placementdata.entity.mbin"
            )
            vanilla_base_pl_scene = delta_mgr.extract_vanilla_mbin(
                "models/planets/biomes/common/buildings/parts/commonparts/teleporter_placement.scene.mbin"
            )
            vanilla_base_pl_ent = delta_mgr.extract_vanilla_mbin(
                "models/planets/biomes/common/buildings/parts/commonparts/teleporter_placement/entities/placementdata.entity.mbin"
            )
            vanilla_turret_pl_scene = None
            vanilla_turret_pl_ent = None

            for md in self.models:
                mid = _sanitize_name(md.id, "ORION_MODEL")[:15]
                part_id = f"_{mid}"
                rel_dir = f"MODELS/ORION/{self.mod_slug}/{mid}"
                icon_vpath = f"TEXTURES/UI/FRONTEND/ICONS/ORION/{self.mod_slug}_{mid}.DDS"
                k_name, k_sub, k_desc = _add_loc(mid, md.name_pt, md.name_en, md.subtitle_pt, md.subtitle_en, md.desc_pt, md.desc_en)

                is_turret = (md.role or "prop").strip().lower() == "turret" or md.turret is not None
                turret_spec = md.turret or (TurretBehaviorSpec() if is_turret else None)

                is_vanilla_scene = isinstance(md.source, str) and md.source.upper().endswith(".SCENE.MBIN")
                verts_count = 0
                tris_count = 0

                if is_vanilla_scene:
                    scene_vpath = str(md.source).replace("\\", "/")
                    _build_icon_dds(out / icon_vpath, md.icon_source, label=mid)
                else:
                    if isinstance(md.source, ProceduralModel):
                        pmodel = md.source
                        pmodel.name = mid
                    else:
                        pmodel = load_any_model(md.source, model_name=mid)
                        normalize_model(pmodel, target_height=md.height, rotate_x_deg=md.rotate_x_deg, rotate_y_deg=md.rotate_y_deg)

                    if md.bone_map or md.skeleton:
                        from toolchain.platform.model_converter import apply_bone_map
                        apply_bone_map(pmodel, md.bone_map, skeleton=md.skeleton)

                    extra_scene_nodes = list(md.extra_scene_nodes or [])
                    extra_bone_children = dict(md.extra_bone_children or {})
                    if is_turret:
                        t_scene_nodes, t_bone_children = _prepare_turret_rig_and_nodes(pmodel)
                        extra_scene_nodes.extend(t_scene_nodes)
                        for bk, bnodes in t_bone_children.items():
                            extra_bone_children.setdefault(bk, []).extend(bnodes)

                    bpos = {b.name: b.pos for b in pmodel.bones}
                    clips: list[Any] = []
                    if md.anim_clips:
                        from toolchain.platform.anim_compiler import AnimBuilder
                        for ac in md.anim_clips:
                            clips.append(AnimBuilder.from_dict(ac, bones_pos=bpos) if isinstance(ac, dict) else ac)

                    if not clips and md.auto_animate == "auto" and isinstance(md.source, (str, Path)) and str(md.source).lower().endswith((".glb", ".gltf")):
                        from toolchain.platform.model_converter import extract_gltf_animations
                        clips = extract_gltf_animations(Path(md.source))

                    if not clips and is_turret and (md.auto_animate or "turret").lower() != "none":
                        from toolchain.platform.anim_compiler import make_turret_clips
                        clips = make_turret_clips(bpos)

                    if not clips and md.auto_animate in ("idle", "turret", "droid", "float", "hover", "spin", "r2d2", "b1", "grogu"):
                        from toolchain.platform.anim_compiler import (
                            AnimBuilder,
                            make_b1_droid_idle_clip,
                            make_grogu_idle_clip,
                            make_hover_preset_clip,
                            make_r2d2_idle_clip,
                            make_turret_clips,
                        )
                        if md.auto_animate == "r2d2":
                            clips = [make_r2d2_idle_clip(bpos)]
                        elif md.auto_animate == "b1":
                            clips = [make_b1_droid_idle_clip(bpos)]
                        elif md.auto_animate == "grogu":
                            clips = [make_grogu_idle_clip(bpos)]
                        elif md.auto_animate == "turret":
                            clips = make_turret_clips(bpos)
                        elif md.auto_animate == "spin":
                            target_bone = pmodel.bones[-1].name if pmodel.bones else "ROOT_JNT"
                            clips = [AnimBuilder("IDLE", frames=120, bones_pos=bpos).spin(target_bone, axis="Y").build()]
                        elif md.auto_animate in ("idle", "droid"):
                            target_bone = pmodel.bones[-1].name if pmodel.bones else "ROOT_JNT"
                            clips = [AnimBuilder("IDLE", frames=90, bones_pos=bpos).oscillate_rot(target_bone, yaw_deg=18.0, pitch_deg=3.0).build()]
                        else:
                            target_bone = pmodel.bones[-1].name if pmodel.bones else "CENTER_JNT"
                            clips = [make_hover_preset_clip(target_bone, bpos.get(target_bone, (0.0, md.height * 0.5, 0.0)))]

                    from toolchain.platform.procedural_3d import compile_pbr_textures_for_nms

                    submesh_textures = compile_pbr_textures_for_nms(
                        pmodel,
                        out,
                        f"TEXTURES/ORION/{self.mod_slug}/{mid}",
                        textures_dir=md.textures_dir,
                        pbr_textures=md.pbr_textures,
                        size=md.texture_size,
                    )
                    files = compile_to_nms(
                        pmodel,
                        out,
                        rel_dir,
                        registry=reg,
                        material_mode=md.material_mode,
                        anim_clips=clips or None,
                        submesh_textures=submesh_textures or None,
                        extra_entity_components=md.extra_entity_components,
                        extra_scene_nodes=extra_scene_nodes or None,
                        extra_bone_children=extra_bone_children or None,
                        collision_mode=md.collision_mode,
                    )
                    if is_turret and turret_spec is not None and "physics_entity" in files:
                        _patch_turret_entity(
                            files["physics_entity"],
                            rel_dir,
                            mid,
                            turret_spec,
                            clips,
                            delta_mgr,
                            reg,
                        )
                    scene_vpath = f"{rel_dir}/{mid}.SCENE.MBIN"
                    verts_count = sum(len(s.vertices) for s in pmodel.submeshes.values())
                    tris_count = sum(len(s.indices) // 3 for s in pmodel.submeshes.values())

                    # 1:1 NMS Engine Preflight Audit (hashes, diff==0 streams, JOINT N+1, DXT1/ATI2 DDS, UBERSHADER flags)
                    insp = None
                    if validate_1to1 or preview_dir is not None or (not md.icon_source and submesh_textures):
                        from toolchain.platform.nms_previewer import (
                            inspect_nms_scene,
                            render_nms_icon_dds,
                            render_nms_inspection_sheet,
                        )

                        insp = inspect_nms_scene(files["scene"], out, registry=reg)
                        if validate_1to1 and not insp.passed:
                            errs = [f"{i.code}: {i.message}" for i in insp.issues if i.severity == "ERROR"]
                            raise RuntimeError(f"1:1 NMS Preflight FAILED for {mid}: {errs}")
                        if preview_dir is not None:
                            render_nms_inspection_sheet(insp, Path(preview_dir) / f"{mid}_1to1_preview.png")

                    if md.icon_source:
                        _build_icon_dds(out / icon_vpath, md.icon_source, label=mid)
                    elif insp is not None and submesh_textures:
                        render_nms_icon_dds(insp, out / icon_vpath, size=256)
                    else:
                        render_build_icon_dds(pmodel, out / icon_vpath, size=256)

                # Placement Scene + Placement Entity
                pl_scene_vpath = f"{rel_dir}/{mid}_PLACEMENT.SCENE.MBIN"
                pl_ent_vpath = f"{rel_dir}/ENTITIES/{mid}_PLACEMENT.ENTITY.MBIN"

                if is_turret:
                    if vanilla_turret_pl_scene is None:
                        vanilla_turret_pl_scene = delta_mgr.extract_vanilla_mbin(
                            "models/planets/biomes/common/buildings/parts/buildableparts/spacebase/turret_placement.scene.mbin"
                        )
                        vanilla_turret_pl_ent = delta_mgr.extract_vanilla_mbin(
                            "models/planets/biomes/common/buildings/parts/buildableparts/spacebase/turret_placement/entities/placementdata.entity.mbin"
                        )
                    src_pl_ent = vanilla_turret_pl_ent
                    src_pl_scene = vanilla_turret_pl_scene
                else:
                    src_pl_ent = vanilla_base_pl_ent if md.base_only else vanilla_pl_ent
                    src_pl_scene = vanilla_base_pl_scene if md.base_only else vanilla_pl_scene

                pl_ent_doc = read_mbin(src_pl_ent, reg)
                for comp in pl_ent_doc.data.get("Components", []):
                    tpl = comp.get("Template") if isinstance(comp, dict) and "Template" in comp else comp
                    if isinstance(tpl, dict) and tpl.get("__template__") == "cGcBasePlacementComponentData":
                        for rule in tpl.get("Rules", []):
                            rule["PartID"] = part_id
                write_mbin(pl_ent_doc, out / pl_ent_vpath, reg)

                pl_scene_doc = read_mbin(src_pl_scene, reg)
                if md.base_only and not is_turret:
                    pl_scene_doc.data["Children"] = [
                        ch for ch in pl_scene_doc.data.get("Children", [])
                        if ch.get("Name") not in ("LINKSOCKET_", "RefSnapScene6")
                    ]
                for ch in pl_scene_doc.data.get("Children", []):
                    for attr in ch.get("Attributes", []):
                        if attr.get("Name") == "ATTACHMENT":
                            attr["Value"] = pl_ent_vpath.replace("/", "\\")
                write_mbin(pl_scene_doc, out / pl_scene_vpath, reg)

                effective_base_only = bool(md.base_only or is_turret)
                on_planet = False if effective_base_only else bool(md.buildable_on_planet)
                on_base = True if effective_base_only else bool(md.buildable_on_planet_base)
                on_freighter = False if effective_base_only else bool(md.buildable_on_freighter)
                can_pickup = False if effective_base_only else bool(md.can_pick_up)

                clone_obj = "TURRET_ABAND" if is_turret else md.clone_object_from
                clone_prt = "_TURRET_ABAND" if is_turret else md.clone_part_from
                group_name = "BASE_TECH" if is_turret else md.group
                subgroup_name = "TECHTECH" if is_turret else md.subgroup

                obj_entry: dict[str, Any] = {
                    "ID": mid,
                    "IsFromModFolder": False,
                    "SinglePartID": "",
                    "PlacementScene": {"Filename": pl_scene_vpath, "ResHandle": 0, "Seed": 0},
                    "IsPlaceable": True,
                    "IsDecoration": False,
                    "ShowInBuildMenu": True,
                    "CloseMenuAfterBuild": not effective_base_only,
                    "BuildableOnPlanet": on_planet,
                    "BuildableOnPlanetWithProduct": False,
                    "BuildableOnPlanetBase": on_base,
                    "BuildableOnSpaceBase": False,
                    "BuildableOnFreighter": on_freighter,
                    "BuildableInShip": False,
                    "CanPickUp": can_pickup,
                    "CanScale": True,
                    "CheckPlaceholderCollision": False,
                    "PlanetLimit": 0,
                    "RegionLimit": 0,
                    "PlanetBaseLimit": 0,
                    "Groups": [{"Group": group_name, "SubGroupName": subgroup_name, "SubGroup": 0}],
                    "UseProductIDOverride": False,
                    "OverrideProductID": "",
                }
                if is_turret:
                    # Self-powered micro-reactor so QueryLinkNodeStatus reports HasPower=True 24/7
                    obj_entry["LinkGridData"] = {
                        "Connection": {
                            "Network": {"LinkNetworkType": "Power"},
                            "NetworkSubGroup": 0,
                            "NetworkMask": 12,
                            "ConnectionDistance": 0.1,
                            "UseMinDistance": False,
                            "LinkSocketPositions": [],
                            "LinkSocketSubGroups": [],
                        },
                        "Rate": 10,
                        "Storage": 0,
                        "DependsOnEnvironment": "None",
                        "DependsOnHotspots": "None",
                        "DependentConnections": [],
                    }

                # BaseBuilding 7 tables (exact in-game verified schema!)
                _delta("metadata/reality/tables/basebuildingobjectstable.mbin").append(
                    "Objects",
                    entry=obj_entry,
                    template_where={"ID": clone_obj},
                )
                _delta("metadata/reality/tables/basebuildingpartstable.mbin").append(
                    "Parts",
                    entry={
                        "ID": part_id,
                        "StyleModels": [
                            {
                                "Style": {"Style": "None"},
                                "Model": {"Filename": scene_vpath, "ResHandle": 0, "Seed": 0},
                                "Inactive": {"Filename": "" if is_turret else scene_vpath, "ResHandle": 0, "Seed": 0},
                            }
                        ],
                    },
                    template_where={"ID": clone_prt},
                )
                _delta("metadata/reality/tables/basebuildingautogeneratedpartsdata.mbin").append(
                    "PartsData", entry={"PartID": part_id}, template_where={"PartID": clone_prt}
                )
                _delta("metadata/reality/tables/nms_basepartproducts.mbin").append(
                    "Table",
                    entry={
                        "ID": mid,
                        "Name": k_name,
                        "NameLower": k_name,
                        "Subtitle": k_sub,
                        "Description": k_desc,
                        "Icon": {"Filename": icon_vpath, "ResHandle": 0},
                        "IsCraftable": True,
                        "RecipeCost": 0,
                        "Requirements": [r.to_nms() for r in md.recipe],
                        "BaseValue": int(md.base_value),
                    },
                    template_where={"ID": clone_obj},
                )
                _delta("metadata/reality/tables/basebuildingcoststable.mbin").append(
                    "ObjectCosts", entry={"ID": mid}, template_where={"ID": clone_obj}
                )
                if md.unlock_in_default_save:
                    _delta("metadata/gamestate/defaultsavedata.mbin").append("State.KnownProducts", entry=mid)
                if md.unlock_in_tree:
                    _delta("metadata/reality/tables/unlockableitemtrees.mbin").append(
                        "Trees.2.Trees.0.Root.Children",
                        entry={"Unlockable": mid, "Children": []},
                    )

                built_models.append({
                    "id": mid,
                    "part_id": part_id,
                    "scene": scene_vpath,
                    "vertices": verts_count,
                    "triangles": tris_count,
                })

        # 3b. Custom Projectiles
        built_projectiles: list[str] = []
        for pr in self.projectiles:
            pid = _sanitize_name(pr.id, "ORION_PROJ")[:15]
            _delta("metadata/projectiles/projectiletable.mbin").append(
                "Table",
                entry={
                    "Id": pid,
                    "DefaultDamage": int(pr.default_damage),
                    "DefaultSpeed": float(pr.default_speed),
                    "Radius": float(pr.radius),
                    "Class": pr.projectile_class,
                    "DamageType": {"DamageType": pr.damage_type},
                },
                template_where={"Id": pr.clone_from},
            )
            built_projectiles.append(pid)

        # 3c. Antagonist Faction Patches (inject cGcAntagonistComponentData into target vanilla entities)
        for ap in self.antagonist_patches:
            comp = {
                "__template__": "cGcAntagonistComponentData",
                "Group": {"AntagonistGroup": ap.group},
                "ScarinessFactor": float(ap.scariness),
                "ShockedFactor": 1.0,
                "ComprehensionFactor": float(ap.comprehension),
                "CommunicationDelay": 0.5,
                "Friends": [{"ArticulationFactor": 0.8, "Perceptions": []} for _ in range(6)],
                "Enemies": [{"GrudgeFactor": 0.0, "HatredFactor": 0.0, "Perceptions": []} for _ in range(6)],
                "Perceptions": [],
            }
            for ent_vpath in ap.entity_vpaths:
                _delta(ent_vpath).append("Components", entry=comp)

        # 4. Register & apply all deltas (auto-generated + custom)
        for d in deltas.values():
            delta_mgr.register(d)
        for cd in self.custom_deltas:
            delta_mgr.register(cd)
        delta_reports = delta_mgr.build_coupled_mods(out) if (deltas or self.custom_deltas) else []

        self._last_report = {
            "mod_name": self.mod_name,
            "out_mod_dir": str(out),
            "items": built_items,
            "technologies": built_techs,
            "models": built_models,
            "projectiles": built_projectiles,
            "tables_patched": [r.target_vpath for r in delta_reports],
        }
        return self._last_report

    def install(self, game_dir: Optional[Path] = None) -> Path:
        """Install the compiled mod folder directly into `<NMS>/GAMEDATA/MODS/<mod_name>`."""
        nms_dir = game_dir or detect_nms_game_dir()
        if not nms_dir:
            raise RuntimeError("No Man's Sky installation directory not detected.")
        dst = nms_dir / "GAMEDATA" / "MODS" / self.mod_name
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(self.out_mod_dir, dst)
        return dst

    def pack_to_pak(
        self,
        out_pak: Optional[Union[str, Path]] = None,
        *,
        compress: bool = True,
        platform: str = "windows",
    ) -> dict[str, Any]:
        """Package the compiled mod directory into a distributable HGPAK `.pak` archive."""
        from toolchain.platform.pak_packer import pack_mod_to_pak

        target = Path(out_pak) if out_pak is not None else (self.out_mod_dir.parent / f"{self.mod_name}.pak")
        return pack_mod_to_pak(self.out_mod_dir, target, compress=compress, platform=platform)

