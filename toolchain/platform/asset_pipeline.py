"""Phase 4: 3D Scene, Entity, and Native Model Asset Pipeline (OrionAssetPipeline).

Generates `.SCENE.MBIN` (`cTkSceneNodeData`) and `.ENTITY.MBIN`
(`cTkAttachmentData` with polymorphic `ClassPointer` components) directly via OrionMBIN,
paired with Orion's pure-Python 3D model converter (`model_converter`).
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from toolchain.mbin import MBINDocument, MBINHeader, SchemaRegistry, write_mbin


def _default_transform(
    pos: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rot: tuple[float, float, float] = (0.0, 0.0, 0.0),
    scale: tuple[float, float, float] = (1.0, 1.0, 1.0),
) -> dict[str, Any]:
    return {
        "TransX": float(pos[0]),
        "TransY": float(pos[1]),
        "TransZ": float(pos[2]),
        "RotX": float(rot[0]),
        "RotY": float(rot[1]),
        "RotZ": float(rot[2]),
        "ScaleX": float(scale[0]),
        "ScaleY": float(scale[1]),
        "ScaleZ": float(scale[2]),
    }


def _make_scene_node(
    name: str,
    node_type: str = "LOCATOR",
    pos: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rot: tuple[float, float, float] = (0.0, 0.0, 0.0),
    scale: tuple[float, float, float] = (1.0, 1.0, 1.0),
    attributes: Optional[list[tuple[str, str]]] = None,
    children: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    return {
        "Name": name,
        "NameHash": 0,
        "Type": node_type,
        "Transform": _default_transform(pos, rot, scale),
        "PlatformExclusion": 0,
        "Attributes": [{"Name": k, "Value": v} for k, v in (attributes or [])],
        "Children": list(children or []),
    }


class SceneBuilder:
    """Declarative `.SCENE.MBIN` (`cTkSceneNodeData`) builder powered by OrionMBIN."""

    def __init__(self, root_name: str, geometry_vpath: str = "", registry: Optional[SchemaRegistry] = None) -> None:
        self.registry = registry or SchemaRegistry.load_or_extract()
        schema = self.registry.get_by_name("cTkSceneNodeData")
        if schema is None:
            raise KeyError("cTkSceneNodeData schema not found")
        attrs = [("GEOMETRY", geometry_vpath)] if geometry_vpath else []
        self.root_node = _make_scene_node(root_name, node_type="MODEL", attributes=attrs)
        self._schema = schema

    def attach_entity(self, entity_vpath: str) -> "SceneBuilder":
        self.root_node["Attributes"].append({"Name": "ATTACHMENT", "Value": entity_vpath})
        return self

    def add_locator(
        self,
        name: str,
        pos: tuple[float, float, float] = (0.0, 0.0, 0.0),
        rot: tuple[float, float, float] = (0.0, 0.0, 0.0),
        attributes: Optional[list[tuple[str, str]]] = None,
    ) -> "SceneBuilder":
        self.root_node["Children"].append(_make_scene_node(name, "LOCATOR", pos=pos, rot=rot, attributes=attributes))
        return self

    def add_joint(
        self,
        name: str,
        joint_index: int,
        pos: tuple[float, float, float] = (0.0, 0.0, 0.0),
        rot: tuple[float, float, float] = (0.0, 0.0, 0.0),
    ) -> "SceneBuilder":
        self.root_node["Children"].append(
            _make_scene_node(name, "JOINT", pos=pos, rot=rot, attributes=[("JOINTINDEX", str(joint_index))])
        )
        return self

    def add_reference(
        self,
        name: str,
        scene_vpath: str,
        pos: tuple[float, float, float] = (0.0, 0.0, 0.0),
        scale: tuple[float, float, float] = (1.0, 1.0, 1.0),
    ) -> "SceneBuilder":
        self.root_node["Children"].append(
            _make_scene_node(name, "REFERENCE", pos=pos, scale=scale, attributes=[("SCENEGRAPH", scene_vpath)])
        )
        return self

    def to_document(self) -> MBINDocument:
        return MBINDocument(
            template_name="cTkSceneNodeData",
            header=MBINHeader(name_hash=self._schema.name_hash, guid=self._schema.guid),
            data=self.root_node,
        )

    def compile(self, out_path: Path | str) -> Path:
        return write_mbin(self.to_document(), out_path, self.registry)


class EntityBuilder:
    """Declarative `.ENTITY.MBIN` (`cTkAttachmentData`) builder with composable NMS components."""

    def __init__(self, registry: Optional[SchemaRegistry] = None) -> None:
        self.registry = registry or SchemaRegistry.load_or_extract()
        schema = self.registry.get_by_name("cTkAttachmentData")
        if schema is None:
            raise KeyError("cTkAttachmentData schema not found")
        self._schema = schema
        self.components: list[dict[str, Any]] = []
        self.lod_distances: list[float] = [0.0, 50.0, 80.0, 150.0, 500.0]

    def add_component(self, template_name: str, fields: dict[str, Any], linked: str = "") -> "EntityBuilder":
        cls = self.registry.get_by_name(template_name)
        if cls is None:
            raise KeyError(f"Unknown component template: {template_name}")
        comp = {"__template__": cls.name, **fields}
        # In cTkAttachmentData, Components is DynamicArray of LinkableNMSTemplate or ClassPointer
        comp_member = next((m for m in self._schema.members if m.name == "Components"), None)
        if comp_member and comp_member.class_name == "cLinkableNMSTemplate":
            self.components.append({"Template": comp, "Linked": linked})
        else:
            self.components.append(comp)
        return self

    def add_physics(self, mass: float = 10.0, friction: float = 0.5, gravity: float = 20.0) -> "EntityBuilder":
        return self.add_component(
            "cTkPhysicsComponentData",
            {
                "Data": {
                    "Mass": float(mass),
                    "Friction": float(friction),
                    "RollingFriction": 0.2,
                    "AngularDamping": 0.2,
                    "LinearDamping": 0.1,
                    "Gravity": float(gravity),
                },
                "VolumeTriggerType": {"VolumeTriggerType": "Open"},
                "SurfaceProperties": "None",
                "TriggerVolume": False,
                "Climbable": False,
                "IgnoreModelOwner": False,
                "NoVehicleCollide": False,
                "NoPlayerCollide": False,
                "CameraInvisible": False,
                "InvisibleForInteraction": False,
                "AllowTeleporter": False,
                "BlockTeleporter": False,
                "DisableGravity": False,
                "SpinOnCreate": 0.0,
                "UseBasePartOptimisation": False,
                "IsTransporter": False,
            },
        )

    def add_animation(self, idle_anim: str = "", idle_filename: str = "", anims: Optional[list[dict[str, Any]]] = None) -> "EntityBuilder":
        return self.add_component(
            "cTkAnimationComponentData",
            {
                "Idle": {
                    "Anim": idle_anim,
                    "AdditiveBaseAnim": "",
                    "Filename": idle_filename,
                    "StartNode": "",
                    "ExtraStartNodes": [],
                    "AdditiveBaseFrame": 0.0,
                    "GameData": {
                        "RootMotion": "None",
                        "BlockPlayerMovement": False,
                        "BlockPlayerWeapon": "Unblocked",
                    },
                    "FrameStart": 0,
                    "FrameEnd": 0,
                    "Priority": 0,
                    "OffsetMin": 0.0,
                    "OffsetMax": 0.0,
                    "Delay": 0.0,
                    "Speed": 1.0,
                    "ActionStartFrame": 0.0,
                    "ActionFrame": -1.0,
                    "Actions": [],
                    "CreatureSize": "AllSizes",
                    "NotValidForCreatureSize": "AllSizes",
                    "Additive": False,
                    "Mirrored": False,
                    "Active": True,
                    "Has30HzFrames": False,
                },
                "Anims": list(anims or []),
                "Trees": [],
                "NetSyncAnimation": False,
                "NoIK": False,
                "JointLODOverrides": [],
            },
        )

    def add_shootable(self, health: int = 200, min_damage: int = 1, auto_aim_target: bool = True) -> "EntityBuilder":
        return self.add_component(
            "cGcShootableComponentData",
            {
                "Health": int(health),
                "LevelledExtraHealth": 0,
                "UseSpaceLevel": False,
                "AutoAimTarget": bool(auto_aim_target),
                "PlayerOnly": False,
                "IgnorePlayer": False,
                "ImpactShake": True,
                "ImpactShakeEffect": "SHOOTABLESHAKE",
                "ForceImpactType": {"CreatureImpactType": "Default"},
                "IncreaseWanted": 0,
                "IncreaseWantedThresholdTime": 0.5,
                "FiendCrimeType": {"FiendCrime": "None"},
                "FiendCrimeModifier": 1.0,
                "RepairTime": 8.0,
                "MinDamage": int(min_damage),
                "StaticUntilShot": False,
                "IgnoreHitPush": False,
                "HitEffectEnabled": True,
                "HitEffectEntireModel": False,
                "IsArmoured": False,
                "CouldCountAsArmourForParent": False,
                "IgnoreTerrainEditKills": False,
                "NameOverride": "",
                "RequiredTech": "",
                "DamageMultiplier": "",
                "IsPiercable": False,
                "IsAffectedByPiercing": False,
            },
        )

    def to_document(self) -> MBINDocument:
        return MBINDocument(
            template_name="cTkAttachmentData",
            header=MBINHeader(name_hash=self._schema.name_hash, guid=self._schema.guid),
            data={
                "AdditionalData": [],
                "Components": self.components,
                "LodDistances": self.lod_distances,
            },
        )

    def compile(self, out_path: Path | str) -> Path:
        return write_mbin(self.to_document(), out_path, self.registry)


@dataclass
class ModelConversionResult:
    ok: bool
    model_id: str
    message: str
    output_dir: Path


class OrionAssetPipeline:
    """High-level 3D asset pipeline combining SceneBuilder, EntityBuilder, and Orion's native 3D converter."""

    def __init__(self, registry: Optional[SchemaRegistry] = None) -> None:
        self.registry = registry or SchemaRegistry.load_or_extract()

    def scene(self, root_name: str, geometry_vpath: str = "") -> SceneBuilder:
        return SceneBuilder(root_name=root_name, geometry_vpath=geometry_vpath, registry=self.registry)

    def entity(self) -> EntityBuilder:
        return EntityBuilder(registry=self.registry)

    def convert_model(self, model_path: Path | str, model_id: str, out_dir: Path | str, **kwargs: Any) -> ModelConversionResult:
        """Convert `.glb`/`.gltf`/`.obj`/`.stl`/`.fbx` to NMS `.GEOMETRY.MBIN.PC` using Orion's native pipeline."""
        from toolchain.platform.model_converter import convert_to_nms_mod

        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        try:
            convert_to_nms_mod(source=model_path, model_id=model_id, out_mod_dir=out, registry=self.registry, **kwargs)
            return ModelConversionResult(ok=True, model_id=model_id, message="Converted via Orion native 3D pipeline.", output_dir=out)
        except Exception as exc:
            return ModelConversionResult(ok=False, model_id=model_id, message=str(exc), output_dir=out)

