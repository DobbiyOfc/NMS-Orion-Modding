"""Advanced Post-Conversion NMS Scene & Animation Editor (Game-Engine Style).

Allows inspecting and editing ALREADY-COMPILED No Man's Sky `.SCENE.MBIN` + `.ENTITY.MBIN` + `.ANIM.MBIN`
assets without re-converting geometry from scratch:
  - Inspect full scene hierarchy (JOINTs, MESHes, LOCATORs, LIGHTs, COLLISIONs, Entity components, Animations)
  - Update node transforms (position, rotation, scale)
  - Add/update LOCATORs and LIGHTs under any bone or scene node
  - Attach/edit real `.ANIM.MBIN` clips (from `.FBX`/`.GLB`/`.GLTF`, `.ANIM.MBIN`, keyframes, or AnimBuilder specs)
  - Generate ready-to-use `@orion/v1` Luau integration snippets referencing exact scene vpath, animations, and locators
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Optional

from toolchain.mbin import MBINDocument, MBINHeader, SchemaRegistry, read_mbin, write_mbin
from toolchain.mbin.types import MBIN_MAGIC_V3300
from toolchain.platform.anim_compiler import (
    AnimBuilder,
    AnimClip,
    build_animation_component_dict,
    compile_anim_mbin,
)
from toolchain.platform.procedural_3d import _nms_jenkins_hash

Vec3 = tuple[float, float, float]


def _infer_mod_root(scene_path: Path) -> Path:
    cur = scene_path.resolve().parent
    # Walk up looking for a directory containing a "MODELS" folder.
    # Note: on case-insensitive Windows, a project folder like "raw/models" has name.upper() == "MODELS",
    # yet still contains a real "MODELS/" subfolder ("raw/models/MODELS")! Distinguish by checking
    # that (parent / "MODELS") is a distinct directory from parent itself and contains scene_path.
    for parent in [cur] + list(cur.parents):
        models_dir = parent / "MODELS"
        if models_dir.is_dir():
            try:
                resolved_models = models_dir.resolve()
                if resolved_models != parent.resolve() and resolved_models.name == "MODELS":
                    scene_path.resolve().relative_to(resolved_models)
                    return parent
            except ValueError:
                pass
    # Fallback: if scene is not under a MODELS/ folder (e.g. raw/models/MOUNTED_TURRET/MOUNTED_TURRET.SCENE.MBIN),
    # check any ancestor that has a MODELS/ subfolder with compiled geometry.
    for parent in [cur] + list(cur.parents):
        models_dir = parent / "MODELS"
        if models_dir.is_dir() and models_dir.resolve() != cur.resolve():
            if any(models_dir.rglob("*.GEOMETRY.MBIN.PC")):
                return parent
    return scene_path.resolve().parent


def _to_vpath(path: Path, mod_root: Path) -> str:
    try:
        return path.resolve().relative_to(mod_root.resolve()).as_posix()
    except ValueError:
        return path.name


class NmsSceneEditor:
    """In-place editor for compiled NMS `.SCENE.MBIN` + `.ENTITY.MBIN` + `.ANIM.MBIN` bundles."""

    def __init__(
        self,
        scene_path: str | Path,
        mod_root: Optional[str | Path] = None,
        registry: Optional[SchemaRegistry] = None,
    ) -> None:
        self.scene_path = Path(scene_path).resolve()
        if not self.scene_path.exists():
            raise FileNotFoundError(f"Scene MBIN not found: {self.scene_path}")
        self.mod_root = Path(mod_root).resolve() if mod_root else _infer_mod_root(self.scene_path)
        self.reg = registry or SchemaRegistry.load_or_extract()
        self.scene_doc = read_mbin(self.scene_path, self.reg)
        self.scene_vpath = _to_vpath(self.scene_path, self.mod_root)
        self.slug = self.scene_path.name.split(".")[0].upper()
        self.rel_dir = _to_vpath(self.scene_path.parent, self.mod_root)

        self.entity_path: Optional[Path] = self._find_primary_entity_path()
        self.entity_doc: Optional[MBINDocument] = (
            read_mbin(self.entity_path, self.reg)
            if (self.entity_path is not None and self.entity_path.exists())
            else None
        )

    def _find_primary_entity_path(self) -> Optional[Path]:
        found: list[str] = []

        def _walk(node: dict[str, Any]) -> None:
            for attr in node.get("Attributes", []):
                if attr.get("Name") == "ATTACHMENT" and attr.get("Value"):
                    found.append(str(attr["Value"]))
            for ch in node.get("Children", []):
                _walk(ch)

        _walk(self.scene_doc.data)
        existing: list[Path] = []
        for vpath in found:
            cand = self.mod_root / vpath.replace("\\", "/")
            if cand.exists():
                existing.append(cand)
        for cand in existing:
            try:
                doc = read_mbin(cand, self.reg)
                if any(isinstance(c, dict) and c.get("__template__") == "cTkAnimationComponentData" for c in doc.data.get("Components", [])):
                    return cand
            except Exception:
                pass
        if existing:
            return existing[0]
        default_ent = self.scene_path.parent / "ENTITIES" / f"{self.slug}_PHYSICS.ENTITY.MBIN"
        return default_ent

    def _ensure_entity_doc(self) -> MBINDocument:
        if self.entity_doc is not None:
            return self.entity_doc
        att_schema = self.reg.get_by_name("cTkAttachmentData")
        assert att_schema is not None, "cTkAttachmentData schema missing"
        if self.entity_path is None:
            self.entity_path = self.scene_path.parent / "ENTITIES" / f"{self.slug}_PHYSICS.ENTITY.MBIN"
        self.entity_path.parent.mkdir(parents=True, exist_ok=True)
        ent_vpath = _to_vpath(self.entity_path, self.mod_root).replace("/", "\\")

        # Attach to PhysicsRoot or root scene node
        phys_node = self._find_node("PhysicsRoot")
        if phys_node is not None:
            attrs = phys_node.setdefault("Attributes", [])
            if not any(a.get("Name") == "ATTACHMENT" for a in attrs):
                attrs.append({"Name": "ATTACHMENT", "Value": ent_vpath})
        else:
            self.scene_doc.data.setdefault("Children", []).append({
                "Name": "PhysicsRoot",
                "NameHash": _nms_jenkins_hash("PhysicsRoot"),
                "Type": "LOCATOR",
                "Transform": {
                    "TransX": 0.0, "TransY": 0.0, "TransZ": 0.0,
                    "RotX": 0.0, "RotY": 0.0, "RotZ": 0.0,
                    "ScaleX": 1.0, "ScaleY": 1.0, "ScaleZ": 1.0,
                },
                "PlatformExclusion": 0,
                "Attributes": [{"Name": "ATTACHMENT", "Value": ent_vpath}],
                "Children": [],
            })

        self.entity_doc = MBINDocument(
            template_name="cTkAttachmentData",
            header=MBINHeader(magic=MBIN_MAGIC_V3300, name_hash=att_schema.name_hash, guid=att_schema.guid),
            data={
                "AdditionalData": False,
                "Components": [],
                "LodDistances": [0.0, 50.0, 80.0, 150.0, 500.0],
            },
        )
        return self.entity_doc

    def _find_node(self, name: str, root: Optional[dict[str, Any]] = None) -> Optional[dict[str, Any]]:
        cur = root or self.scene_doc.data
        if cur.get("Name") == name:
            return cur
        for ch in cur.get("Children", []):
            res = self._find_node(name, ch)
            if res is not None:
                return res
        return None

    def get_bone_positions(self) -> dict[str, Vec3]:
        bones: dict[str, Vec3] = {}

        def _walk(node: dict[str, Any]) -> None:
            if node.get("Type") == "JOINT":
                t = node.get("Transform", {})
                bones[node["Name"]] = (
                    float(t.get("TransX", 0.0)),
                    float(t.get("TransY", 0.0)),
                    float(t.get("TransZ", 0.0)),
                )
            for ch in node.get("Children", []):
                _walk(ch)

        _walk(self.scene_doc.data)
        return bones

    def get_bone_rotations(self) -> dict[str, Vec3]:
        rots: dict[str, Vec3] = {}

        def _walk(node: dict[str, Any]) -> None:
            if node.get("Type") in ("JOINT", "MESH", "LOCATOR"):
                t = node.get("Transform", {})
                rots[node["Name"]] = (
                    float(t.get("RotX", 0.0)),
                    float(t.get("RotY", 0.0)),
                    float(t.get("RotZ", 0.0)),
                )
            for ch in node.get("Children", []):
                _walk(ch)

        _walk(self.scene_doc.data)
        return rots

    def update_node_transform(
        self,
        node_name: str,
        *,
        pos: Optional[Vec3] = None,
        rot_deg: Optional[Vec3] = None,
        scale: Optional[Vec3] = None,
    ) -> bool:
        node = self._find_node(node_name)
        if node is None:
            return False
        tr = node.setdefault("Transform", {})
        if pos is not None:
            tr["TransX"], tr["TransY"], tr["TransZ"] = float(pos[0]), float(pos[1]), float(pos[2])
        if rot_deg is not None:
            tr["RotX"], tr["RotY"], tr["RotZ"] = float(rot_deg[0]), float(rot_deg[1]), float(rot_deg[2])
        if scale is not None:
            tr["ScaleX"], tr["ScaleY"], tr["ScaleZ"] = float(scale[0]), float(scale[1]), float(scale[2])
        return True

    def add_locator(
        self,
        name: str,
        *,
        parent: Optional[str] = None,
        pos: Vec3 = (0.0, 0.0, 0.0),
        rot_deg: Vec3 = (0.0, 0.0, 0.0),
        scale: Vec3 = (1.0, 1.0, 1.0),
    ) -> dict[str, Any]:
        parent_node = self._find_node(parent) if parent else self.scene_doc.data
        if parent_node is None:
            parent_node = self.scene_doc.data
        existing = self._find_node(name)
        if existing is not None:
            self.update_node_transform(name, pos=pos, rot_deg=rot_deg, scale=scale)
            return existing
        loc = {
            "Name": name,
            "NameHash": _nms_jenkins_hash(name),
            "Type": "LOCATOR",
            "Transform": {
                "TransX": float(pos[0]), "TransY": float(pos[1]), "TransZ": float(pos[2]),
                "RotX": float(rot_deg[0]), "RotY": float(rot_deg[1]), "RotZ": float(rot_deg[2]),
                "ScaleX": float(scale[0]), "ScaleY": float(scale[1]), "ScaleZ": float(scale[2]),
            },
            "PlatformExclusion": 0,
            "Attributes": [],
            "Children": [],
        }
        parent_node.setdefault("Children", []).append(loc)
        return loc

    def add_light(
        self,
        name: str,
        *,
        parent: Optional[str] = None,
        pos: Vec3 = (0.0, 1.0, 0.0),
        color: Vec3 = (1.0, 0.85, 0.55),
        intensity: float = 3.0,
        radius: float = 8.0,
    ) -> dict[str, Any]:
        parent_node = self._find_node(parent) if parent else self.scene_doc.data
        if parent_node is None:
            parent_node = self.scene_doc.data
        existing = self._find_node(name)
        if existing is not None:
            self.update_node_transform(name, pos=pos)
            return existing
        light = {
            "Name": name,
            "NameHash": _nms_jenkins_hash(name),
            "Type": "LIGHT",
            "Transform": {
                "TransX": float(pos[0]), "TransY": float(pos[1]), "TransZ": float(pos[2]),
                "RotX": 0.0, "RotY": 0.0, "RotZ": 0.0,
                "ScaleX": 1.0, "ScaleY": 1.0, "ScaleZ": 1.0,
            },
            "PlatformExclusion": 0,
            "Attributes": [
                {"Name": "FOV", "Value": "360.000000"},
                {"Name": "FALLOFF", "Value": "2.000000"},
                {"Name": "INTENSITY", "Value": f"{intensity:.6f}"},
                {"Name": "RADIUS", "Value": f"{radius:.6f}"},
                {"Name": "COL_R", "Value": f"{color[0]:.6f}"},
                {"Name": "COL_G", "Value": f"{color[1]:.6f}"},
                {"Name": "COL_B", "Value": f"{color[2]:.6f}"},
                {"Name": "COOKIE_IDX", "Value": "-1"},
                {"Name": "VOLUMETRIC", "Value": "0.000000"},
                {"Name": "LIGHTLAYERS", "Value": "3"},
            ],
            "Children": [],
        }
        parent_node.setdefault("Children", []).append(light)
        return light

    def _upsert_anim_entry(
        self,
        anim_name: str,
        anim_vpath: str,
        frame_count: int,
        anim_type: str = "Loop",
        speed: float = 1.0,
    ) -> None:
        ent = self._ensure_entity_doc()
        comps = ent.data.setdefault("Components", [])
        anim_comp = next((c for c in comps if isinstance(c, dict) and c.get("__template__") == "cTkAnimationComponentData"), None)
        if anim_comp is None:
            anim_comp = build_animation_component_dict(
                idle_filename=anim_vpath,
                idle_frame_count=frame_count,
                idle_name=anim_name,
                idle_anim_type=anim_type,
                idle_speed=speed,
            )
            comps.append(anim_comp)
            return

        if anim_name == "IDLE" or anim_comp.get("Idle", {}).get("Anim") == anim_name:
            anim_comp["Idle"]["Anim"] = anim_name
            anim_comp["Idle"]["Filename"] = anim_vpath.replace("\\", "/")
            anim_comp["Idle"]["FrameEnd"] = int(frame_count)
            anim_comp["Idle"]["AnimType"] = anim_type
            anim_comp["Idle"]["Speed"] = float(speed)
            anim_comp["Idle"]["Active"] = True
            anim_comp["Idle"]["Has30HzFrames"] = True
            return

        anims = anim_comp.setdefault("Anims", [])
        for entry in anims:
            if entry.get("Anim") == anim_name:
                entry["Filename"] = anim_vpath.replace("\\", "/")
                entry["FrameEnd"] = int(frame_count)
                entry["AnimType"] = anim_type
                entry["Speed"] = float(speed)
                entry["Active"] = True
                entry["Has30HzFrames"] = True
                return

        template_entry = dict(anim_comp["Idle"])
        template_entry.update({
            "Anim": anim_name,
            "Filename": anim_vpath.replace("\\", "/"),
            "AnimType": anim_type,
            "FrameStart": 0,
            "FrameEnd": int(frame_count),
            "Speed": float(speed),
            "Active": True,
            "Has30HzFrames": True,
        })
        anims.append(template_entry)

    def attach_animation_clip(self, clip: AnimClip) -> Path:
        cname = clip.name.upper()
        anim_abs = self.scene_path.parent / "ANIMS" / f"{self.slug}_{cname}.ANIM.MBIN"
        anim_abs.parent.mkdir(parents=True, exist_ok=True)
        compile_anim_mbin(clip, anim_abs, self.reg)
        anim_vpath = _to_vpath(anim_abs, self.mod_root)
        self._upsert_anim_entry(
            cname,
            anim_vpath,
            clip.frame_count,
            anim_type=getattr(clip, "anim_type", "Loop"),
            speed=getattr(clip, "speed", 1.0),
        )
        return anim_abs

    def attach_animations_from_file(
        self,
        anim_source: str | Path,
        *,
        anim_name: Optional[str] = None,
        anim_type: str = "Loop",
        speed: float = 1.0,
    ) -> list[Path]:
        src = Path(anim_source)
        if not src.exists():
            raise FileNotFoundError(f"Animation source not found: {src}")
        suf = src.suffix.lower()
        out_paths: list[Path] = []
        if src.name.upper().endswith(".ANIM.MBIN"):
            ad = read_mbin(src, self.reg).data
            fc = int(ad.get("FrameCount", 90))
            cname = (anim_name or src.name.split(".")[0]).upper()
            dst = self.scene_path.parent / "ANIMS" / f"{self.slug}_{cname}.ANIM.MBIN"
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            self._upsert_anim_entry(cname, _to_vpath(dst, self.mod_root), fc, anim_type=anim_type, speed=speed)
            out_paths.append(dst)
            return out_paths

        from toolchain.platform.model_converter import extract_fbx_animations, extract_gltf_animations
        clips = extract_gltf_animations(src) if suf in (".glb", ".gltf") else (extract_fbx_animations(src) if suf == ".fbx" else [])
        scene_bones = list(self.get_bone_positions().keys()) or self._get_animatable_node_positions().keys()
        for idx, clip in enumerate(clips):
            if anim_name and idx == 0:
                clip.name = anim_name.upper()
            clip.anim_type = anim_type
            clip.speed = float(speed)
            self._retarget_clip_bones(clip, list(scene_bones))
            out_paths.append(self.attach_animation_clip(clip))
        return out_paths

    @staticmethod
    def _normalize_bone_key(name: str) -> str:
        s = name.strip()
        for sep in (":", "|", "/"):
            if sep in s:
                s = s.split(sep)[-1]
        low = s.lower()
        for suf in ("_jnt", "_bone", "jnt", "bone"):
            if low.endswith(suf) and len(low) > len(suf):
                low = low[: -len(suf)]
                break
        return "".join(ch for ch in low if ch.isalnum())

    def _retarget_clip_bones(self, clip: AnimClip, target_bones: list[str]) -> int:
        if not target_bones:
            return 0
        exact = {b: b for b in target_bones}
        lower = {b.lower(): b for b in target_bones}
        norm = {self._normalize_bone_key(b): b for b in target_bones}
        mapped = 0
        for tr in getattr(clip, "tracks", []):
            bn = getattr(tr, "node_name", "")
            if bn in exact:
                mapped += 1
                continue
            cand = lower.get(bn.lower()) or norm.get(self._normalize_bone_key(bn))
            if cand:
                tr.node_name = cand
                mapped += 1
        return mapped

    def _get_animatable_node_positions(self) -> dict[str, Vec3]:
        nodes: dict[str, Vec3] = {}

        def _walk(node: dict[str, Any]) -> None:
            ntype = str(node.get("Type", ""))
            name = str(node.get("Name", ""))
            if name and ntype in ("JOINT", "MESH", "LOCATOR") and name.lower() != "physicsroot":
                t = node.get("Transform", {})
                nodes[name] = (
                    float(t.get("TransX", 0.0)),
                    float(t.get("TransY", 0.0)),
                    float(t.get("TransZ", 0.0)),
                )
            for ch in node.get("Children", []):
                _walk(ch)

        _walk(self.scene_doc.data)
        return nodes

    def auto_rig(self) -> dict[str, Any]:
        """Create a minimal valid JOINT rig (ROOT_JNT) for static models that lack JOINT nodes."""
        existing = self.get_bone_positions()
        if existing:
            return {"ok": True, "created": 0, "joints": list(existing.keys())}

        root_children = self.scene_doc.data.setdefault("Children", [])
        mesh_children = [
            c for c in root_children
            if isinstance(c, dict) and c.get("Type") == "MESH"
            and not str(c.get("Name", "")).upper().endswith(("LOD1", "LOD2", "LOD3", "LOD4"))
        ]
        # Remove top-level LOD0 meshes so they can be parented under ROOT_JNT
        remaining = [c for c in root_children if c not in mesh_children]
        root_jnt = {
            "Name": "ROOT_JNT",
            "NameHash": _nms_jenkins_hash("ROOT_JNT"),
            "Type": "JOINT",
            "Transform": {
                "TransX": 0.0, "TransY": 0.0, "TransZ": 0.0,
                "RotX": 0.0, "RotY": 0.0, "RotZ": 0.0,
                "ScaleX": 1.0, "ScaleY": 1.0, "ScaleZ": 1.0,
            },
            "PlatformExclusion": 0,
            "Attributes": [{"Name": "JOINTINDEX", "Value": "0"}],
            "Children": mesh_children,
        }
        remaining.insert(0, root_jnt)
        self.scene_doc.data["Children"] = remaining

        # Ensure .GEOMETRY.MBIN.PC has N+1 JointBindings/Extents/Mirror arrays
        geom_vpath = next(
            (str(a.get("Value", "")) for a in self.scene_doc.data.get("Attributes", []) if a.get("Name") == "GEOMETRY"),
            "",
        )
        if geom_vpath:
            geom_pc = self.mod_root / (geom_vpath.replace("\\", "/") + ".PC")
            if geom_pc.exists():
                gdoc = read_mbin(geom_pc, self.reg)
                gd = gdoc.data
                if len(gd.get("JointBindings", [])) < 1:
                    gd["JointBindings"] = [{
                        "InvBindMatrix": [1.0, 0.0, 0.0, 0.0,  0.0, 1.0, 0.0, 0.0,  0.0, 0.0, 1.0, 0.0,  0.0, 0.0, 0.0, 1.0],
                        "BindTranslate": [0.0, 0.0, 0.0],
                        "BindRotate": [0.0, 0.0, 0.0, 1.0],
                        "BindScale": [1.0, 1.0, 1.0],
                    }]
                if len(gd.get("JointExtents", [])) < 1:
                    gd["JointExtents"] = [{"JointExtentMin": [0.0, 0.0, 0.0], "JointExtentMax": [0.0, 0.0, 0.0]}]
                if len(gd.get("JointMirrorPairs", [])) < 1:
                    gd["JointMirrorPairs"] = [0]
                if len(gd.get("JointMirrorAxes", [])) < 1:
                    gd["JointMirrorAxes"] = [{"MirrorAxisMode": 0, "RotAdjustX": 0, "RotAdjustY": 0, "RotAdjustZ": 0, "MirrorNormal": [1.0, 0.0, 0.0], "RotAxis": [0.0, 0.0, 0.0]}]
                write_mbin(gdoc, geom_pc, self.reg)

        return {"ok": True, "created": 1, "joints": ["ROOT_JNT"]}

    def delete_animation_clip(self, anim_name: str) -> bool:
        if self.entity_doc is None:
            return False
        target = anim_name.strip().upper()
        removed = False
        for comp in self.entity_doc.data.get("Components", []):
            if not (isinstance(comp, dict) and comp.get("__template__") == "cTkAnimationComponentData"):
                continue
            anims = comp.get("Anims", [])
            new_anims = [a for a in anims if str(a.get("Anim", "")).upper() != target]
            if len(new_anims) != len(anims):
                comp["Anims"] = new_anims
                removed = True
            idle = comp.get("Idle", {})
            if isinstance(idle, dict) and str(idle.get("Anim", "")).upper() == target:
                if comp.get("Anims"):
                    comp["Idle"] = comp["Anims"].pop(0)
                else:
                    idle["Anim"] = ""
                    idle["Filename"] = ""
                removed = True
        return removed

    def attach_animations_from_specs(self, anim_specs: list[dict[str, Any]]) -> list[Path]:
        from toolchain.platform.model_converter import build_anim_clips_from_specs
        from toolchain.platform.procedural_3d import BoneSpec, ProceduralModel

        dummy = ProceduralModel(self.slug)
        positions = self.get_bone_positions()
        if not positions:
            positions = self._get_animatable_node_positions()
        else:
            # Also include MESH/LOCATOR nodes as fallback targets if referenced in specs
            for k, v in self._get_animatable_node_positions().items():
                positions.setdefault(k, v)
        for bname, bpos in positions.items():
            dummy.bones.append(BoneSpec(name=bname, parent=None, pos=bpos))
        rotations = self.get_bone_rotations()
        clips = build_anim_clips_from_specs(dummy, anim_specs, bones_rot=rotations)
        return [self.attach_animation_clip(c) for c in clips]

    def generate_luau_bindings(self) -> str:
        info = self.inspect()
        anims = [a["name"] for a in info["animations"]]
        locs = [n["name"] for n in info["nodes"] if n["type"] == "LOCATOR" and n["name"] != "PhysicsRoot"]
        joints = [n["name"] for n in info["nodes"] if n["type"] == "JOINT"]
        anim_comment = ", ".join(anims) if anims else "none"
        loc_comment = ", ".join(locs) if locs else "none"
        joint_comment = ", ".join(joints) if joints else "none"
        return (
            f"-- Orion Scene Integration: {self.slug}\n"
            f"-- Joints: {joint_comment}\n"
            f"-- Locators: {loc_comment}\n"
            f"-- Animations: {anim_comment}\n"
            f"local orion = require(\"@orion/v1\")\n"
            f"local SCENE_VPATH = \"{self.scene_vpath.replace(chr(92), '/')}\"\n\n"
            f"local p = orion.player.get()\n"
            f"local spawnId = orion.world.spawnScene(SCENE_VPATH, p.x + 4, p.y, p.z + 4, 0, 0, 0, 1.0)\n"
        )

    def inspect(self) -> dict[str, Any]:
        nodes: list[dict[str, Any]] = []

        def _walk(node: dict[str, Any], parent_name: str) -> None:
            t = node.get("Transform", {})
            attrs = {a.get("Name"): a.get("Value") for a in node.get("Attributes", [])}
            nodes.append({
                "name": node.get("Name", ""),
                "type": node.get("Type", ""),
                "parent": parent_name,
                "pos": [round(float(t.get("TransX", 0.0)), 4), round(float(t.get("TransY", 0.0)), 4), round(float(t.get("TransZ", 0.0)), 4)],
                "rot": [round(float(t.get("RotX", 0.0)), 4), round(float(t.get("RotY", 0.0)), 4), round(float(t.get("RotZ", 0.0)), 4)],
                "scale": [round(float(t.get("ScaleX", 1.0)), 4), round(float(t.get("ScaleY", 1.0)), 4), round(float(t.get("ScaleZ", 1.0)), 4)],
                "attachment": attrs.get("ATTACHMENT", ""),
                "material": attrs.get("MATERIAL", ""),
            })
            for ch in node.get("Children", []):
                _walk(ch, node.get("Name", ""))

        _walk(self.scene_doc.data, "")

        components: list[str] = []
        animations: list[dict[str, Any]] = []
        seen_anim_files: set[str] = set()
        if self.entity_doc is not None:
            for c in self.entity_doc.data.get("Components", []):
                if not isinstance(c, dict):
                    continue
                tpl = c.get("__template__", "")
                if tpl:
                    components.append(tpl)
                if tpl == "cTkAnimationComponentData":
                    idle = c.get("Idle", {})
                    if idle.get("Anim"):
                        fn = str(idle.get("Filename", ""))
                        if fn:
                            seen_anim_files.add((self.mod_root / fn.replace("\\", "/")).resolve().as_posix().lower())
                        animations.append({
                            "slot": "Idle",
                            "name": idle.get("Anim", ""),
                            "filename": fn,
                            "frame_count": idle.get("FrameEnd", 0),
                            "anim_type": idle.get("AnimType", "Loop"),
                            "speed": idle.get("Speed", 1.0),
                            "linked": True,
                        })
                    for a in c.get("Anims", []):
                        if a.get("Anim"):
                            fn = str(a.get("Filename", ""))
                            if fn:
                                seen_anim_files.add((self.mod_root / fn.replace("\\", "/")).resolve().as_posix().lower())
                            animations.append({
                                "slot": "Anims",
                                "name": a.get("Anim", ""),
                                "filename": fn,
                                "frame_count": a.get("FrameEnd", 0),
                                "anim_type": a.get("AnimType", "Loop"),
                                "speed": a.get("Speed", 1.0),
                                "linked": True,
                            })

        # Discover unlinked .ANIM.MBIN files in ANIMS/ or alongside scene
        for adir in (self.scene_path.parent / "ANIMS", self.scene_path.parent):
            if not adir.is_dir():
                continue
            for ap in sorted(adir.glob("*.ANIM.MBIN")):
                if ap.resolve().as_posix().lower() in seen_anim_files:
                    continue
                try:
                    adoc = read_mbin(ap, self.reg).data
                    cname = ap.name[: -len(".ANIM.MBIN")].upper()
                    prefix = f"{self.slug}_"
                    if cname.startswith(prefix) and len(cname) > len(prefix):
                        cname = cname[len(prefix):]
                    animations.append({
                        "slot": "Unlinked",
                        "name": cname,
                        "filename": _to_vpath(ap, self.mod_root),
                        "frame_count": int(adoc.get("FrameCount", 60)),
                        "anim_type": "Loop",
                        "speed": 1.0,
                        "linked": False,
                    })
                except Exception:
                    pass

        return {
            "scene_path": str(self.scene_path),
            "scene_vpath": self.scene_vpath,
            "entity_path": str(self.entity_path) if self.entity_path else "",
            "nodes": nodes,
            "joints": [n["name"] for n in nodes if n["type"] == "JOINT"],
            "locators": [n["name"] for n in nodes if n["type"] == "LOCATOR"],
            "lights": [n["name"] for n in nodes if n["type"] == "LIGHT"],
            "components": components,
            "animations": animations,
        }

    def save(self, validate: bool = True) -> dict[str, Any]:
        write_mbin(self.scene_doc, self.scene_path, self.reg)
        if self.entity_doc is not None and self.entity_path is not None:
            write_mbin(self.entity_doc, self.entity_path, self.reg)

        passed = True
        issues: list[str] = []
        if validate:
            from toolchain.platform.nms_previewer import inspect_nms_scene
            insp = inspect_nms_scene(self.scene_path, self.mod_root, registry=self.reg)
            passed = insp.passed
            issues = [f"[{i.severity}] {i.code}: {i.message}" for i in insp.issues if i.severity == "ERROR"]

        res = self.inspect()
        res["preflight_passed"] = passed
        res["errors"] = issues
        res["luau_snippet"] = self.generate_luau_bindings()
        return res
