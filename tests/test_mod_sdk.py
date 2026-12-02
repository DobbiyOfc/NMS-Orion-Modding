"""End-to-end tests for Orion Modular Mod SDK (`mod_sdk.py`) and Universal 3D Converter (`model_converter.py`)."""

from __future__ import annotations

import json
import shutil
import struct
import tempfile
import unittest
from pathlib import Path

from toolchain.platform.mod_sdk import (
    OrionModBuilder,
    BuildableModelSpec,
    ItemSpec,
    RecipeIngredient,
    TechSpec,
)
from toolchain.platform.procedural_3d import ProceduralModel
from toolchain.mbin import SchemaRegistry, read_mbin
from toolchain.ui_tokens.config import detect_nms_game_dir

NMS_DIR = detect_nms_game_dir()
PCBANKS = (NMS_DIR / "GAMEDATA" / "PCBANKS") if NMS_DIR else None
_SKIP_NO_PCBANKS = unittest.skipIf(PCBANKS is None or not PCBANKS.exists(), "NMS PCBANKS not installed")


def _write_mini_glb(path: Path) -> Path:
    pos_b = struct.pack("<9f", 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.5, 1.0, 0.0)
    idx_b = struct.pack("<3H", 0, 1, 2) + b"\x00\x00"
    bin_chunk = pos_b + idx_b
    gltf = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(bin_chunk)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(pos_b)},
            {"buffer": 0, "byteOffset": len(pos_b), "byteLength": 6},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"},
            {"bufferView": 1, "componentType": 5123, "count": 3, "type": "SCALAR"},
        ],
        "materials": [{"name": "BLUE_PBR", "pbrMetallicRoughness": {"baseColorFactor": [0.1, 0.4, 0.9, 1.0]}}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "material": 0}]}],
        "nodes": [{"mesh": 0}],
        "scenes": [{"nodes": [0]}],
    }
    jb = json.dumps(gltf).encode("utf-8")
    jb += b" " * ((4 - len(jb) % 4) % 4)
    bin_chunk += b"\x00" * ((4 - len(bin_chunk) % 4) % 4)
    total = 12 + 8 + len(jb) + 8 + len(bin_chunk)
    path.write_bytes(
        struct.pack("<4sII", b"glTF", 2, total)
        + struct.pack("<II", len(jb), 0x4E4F534A)
        + jb
        + struct.pack("<II", len(bin_chunk), 0x004E4942)
        + bin_chunk
    )
    return path


class TestOrionModSDK(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.reg = SchemaRegistry.load_or_extract()
        cls.tmp = Path(tempfile.mkdtemp(prefix="orion_sdk_test_"))

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @_SKIP_NO_PCBANKS
    def test_01_python_builder_item_tech_and_3d_model(self) -> None:
        pm = ProceduralModel("SDK_CUBE")
        pm.part("BODY", (0.2, 0.7, 0.95, 1.0)).add_box((0.0, 0.5, 0.0), (0.8, 1.0, 0.8))

        out_dir = self.tmp / "py_mod"
        builder = OrionModBuilder("TestPyMod", out_mod_dir=out_dir, registry=self.reg)
        builder.add_item(ItemSpec(
            id="SDK_CRYSTAL",
            name_pt="CRISTAL SDK",
            desc_pt="Cristal de teste.",
            base_value=25000,
            recipe=[RecipeIngredient("CARBON", 15)],
        ))
        builder.add_technology(TechSpec(
            id="SDK_VISOR",
            name_pt="VISOR SDK",
            desc_pt="Tecnologia de teste.",
        ))
        builder.add_buildable_model(BuildableModelSpec(
            id="SDK_CUBE",
            source=pm,
            name_pt="CUBO 3D SDK",
            height=1.0,
        ))
        rep = builder.build()

        self.assertEqual(rep["items"], ["SDK_CRYSTAL"])
        self.assertEqual(rep["technologies"], ["SDK_VISOR"])
        self.assertEqual(len(rep["models"]), 1)
        self.assertTrue((out_dir / "MODELS/ORION/TESTPYMOD/SDK_CUBE/SDK_CUBE.SCENE.MBIN").exists())
        self.assertTrue((out_dir / "MODELS/ORION/TESTPYMOD/SDK_CUBE/SDK_CUBE.GEOMETRY.MBIN.PC").exists())
        self.assertTrue((out_dir / "MODELS/ORION/TESTPYMOD/SDK_CUBE/ENTITIES/SDK_CUBE_PHYSICS.ENTITY.MBIN").exists())
        self.assertTrue((out_dir / "TEXTURES/UI/FRONTEND/ICONS/ORION/TESTPYMOD_SDK_CUBE.DDS").exists())

        # Verify scene has COLLISION node & Jenkins hash
        sc = read_mbin(out_dir / "MODELS/ORION/TESTPYMOD/SDK_CUBE/SDK_CUBE.SCENE.MBIN", self.reg).data
        has_phys = any(ch["Name"] == "PhysicsRoot" for ch in sc["Children"])
        self.assertTrue(has_phys, "Missing PhysicsRoot / COLLISION node")

    @_SKIP_NO_PCBANKS
    def test_02_declarative_json_manifest_with_glb(self) -> None:
        glb = _write_mini_glb(self.tmp / "sample.glb")
        manifest = self.tmp / "orion_mod.json"
        manifest.write_text(json.dumps({
            "mod_name": "TestJsonMod",
            "items": [
                {"id": "JSON_ORE", "name_pt": "MINÉRIO JSON", "base_value": 5000}
            ],
            "models": [
                {"id": "JSON_GLB", "source": str(glb), "name_pt": "MODELO GLB JSON", "height": 1.5}
            ],
        }), encoding="utf-8")

        builder = OrionModBuilder.from_manifest(manifest, out_mod_dir=self.tmp / "json_mod", registry=self.reg)
        rep = builder.build()
        self.assertEqual(rep["items"], ["JSON_ORE"])
        self.assertEqual(len(rep["models"]), 1)
        self.assertEqual(rep["models"][0]["triangles"], 1)
        self.assertTrue((self.tmp / "json_mod/MODELS/ORION/TESTJSONMOD/JSON_GLB/JSON_GLB.GEOMETRY.MBIN.PC").exists())

    @_SKIP_NO_PCBANKS
    def test_03_anim_builder_joints_and_declarative_json_animations(self) -> None:
        from toolchain.platform.anim_compiler import (
            AnimBuilder,
            euler_deg_to_quat,
            pack_nms_anim_quat,
            unpack_nms_anim_quat,
        )

        # 1. Verify quaternion pack/unpack round-trip precision
        q_in = euler_deg_to_quat(15.0, -42.0, 8.0)
        q_out = unpack_nms_anim_quat(*pack_nms_anim_quat(q_in))
        dot = abs(sum(a * b for a, b in zip(q_in, q_out)))
        self.assertGreater(dot, 0.9999)

        # 2. Verify AnimBuilder + N+1 JointBindings + .ANIM.MBIN + cTkAnimationComponentData
        pm = ProceduralModel("ANIM_DRONE")
        pm.add_bone("ROOT_JNT", None, (0.0, 0.0, 0.0))
        pm.add_bone("HEAD_JNT", "ROOT_JNT", (0.0, 0.8, 0.0))
        pm.part("BODY", (0.8, 0.8, 0.9, 1.0), parent_bone="ROOT_JNT").add_box((0, 0.4, 0), (0.5, 0.8, 0.5))
        pm.part("HEAD", (0.2, 0.8, 1.0, 1.0), parent_bone="HEAD_JNT").add_sphere((0, 0.95, 0), (0.2, 0.2, 0.2))

        bpos = {b.name: b.pos for b in pm.bones}
        clip = (
            AnimBuilder("IDLE", frames=60, bones_pos=bpos)
            .oscillate_rot("HEAD_JNT", yaw_deg=35.0)
            .oscillate_pos("ROOT_JNT", dy=0.10)
            .build()
        )
        out_dir = self.tmp / "anim_mod"
        builder = OrionModBuilder("TestAnimMod", out_mod_dir=out_dir, registry=self.reg)
        builder.add_buildable_model(BuildableModelSpec(
            id="ANIM_DRONE",
            source=pm,
            name_pt="DRONE ANIMADO",
            anim_clips=[clip],
        ))
        builder.build()

        geom = read_mbin(out_dir / "MODELS/ORION/TESTANIMMOD/ANIM_DRONE/ANIM_DRONE.GEOMETRY.MBIN.PC", self.reg).data
        # Critical NMS rule: 2 JOINTs -> 3 (N+1) JointBindings/Extents/MirrorPairs/MirrorAxes
        self.assertEqual(len(geom["JointBindings"]), 3)
        self.assertEqual(len(geom["JointExtents"]), 3)
        self.assertEqual(len(geom["JointMirrorPairs"]), 3)
        self.assertEqual(len(geom["JointMirrorAxes"]), 3)

        anim_p = out_dir / "MODELS/ORION/TESTANIMMOD/ANIM_DRONE/ANIMS/ANIM_DRONE_IDLE.ANIM.MBIN"
        self.assertTrue(anim_p.exists())
        anim_d = read_mbin(anim_p, self.reg).data
        self.assertEqual(anim_d["FrameCount"], 60)
        self.assertEqual(anim_d["NodeCount"], 2)

        ent_d = read_mbin(out_dir / "MODELS/ORION/TESTANIMMOD/ANIM_DRONE/ENTITIES/ANIM_DRONE_PHYSICS.ENTITY.MBIN", self.reg).data
        tpls = [c["__template__"] for c in ent_d["Components"]]
        self.assertIn("cTkStaticPhysicsComponentData", tpls)
        self.assertIn("cTkAnimationComponentData", tpls)

    def test_04_auto_icon_generator_presets_and_dds_readback(self) -> None:
        from PIL import Image
        from toolchain.platform.icon_generator import generate_nms_icon, infer_icon_preset

        self.assertEqual(infer_icon_preset("CRISTAL KYBER"), "crystal")
        self.assertEqual(infer_icon_preset("SCANNER QUÂNTICO"), "scanner")
        self.assertEqual(infer_icon_preset("CÉLULA DE DOBRA"), "fuel")
        self.assertEqual(infer_icon_preset("DROIDE SENTINELA"), "droid")

        out_dds = self.tmp / "kyber_icon.dds"
        out_png = self.tmp / "kyber_icon.png"
        generate_nms_icon(out_dds, preset="auto", tier="legendary", hint_text="CRISTAL KYBER", also_save_png=out_png)
        self.assertTrue(out_dds.exists() and out_png.exists())
        with Image.open(out_dds) as im:
            self.assertEqual(im.size, (256, 256))

    @_SKIP_NO_PCBANKS
    def test_05_turret_role_automation_bone_map_and_anim_specs(self) -> None:
        from toolchain.platform.model_converter import convert_to_nms_mod
        from toolchain.platform.nms_previewer import inspect_nms_scene

        pm = ProceduralModel("TURRET_TEST")
        pm.part("BASE_LOW", (0.5, 0.5, 0.5, 1.0)).add_box((0.0, 0.25, 0.0), (1.0, 0.5, 1.0))
        pm.part("BODY_LOW", (0.8, 0.4, 0.1, 1.0)).add_box((0.0, 0.75, 0.0), (0.6, 0.5, 0.6))
        pm.part("GUNS_LOW", (0.2, 0.2, 0.25, 1.0)).add_box((0.5, 0.85, 0.0), (0.9, 0.2, 0.5))
        pm.part("RADAR_LOW", (0.9, 0.6, 0.2, 1.0)).add_box((-0.2, 1.2, 0.0), (0.3, 0.2, 0.3))

        out_dir = self.tmp / "turret_auto_mod"
        builder = OrionModBuilder("AutoTurretMod", out_mod_dir=out_dir, registry=self.reg)
        builder.add_buildable_model(BuildableModelSpec(
            id="AUTO_TURRET",
            source=pm,
            name_pt="TORRETA AUTO",
            role="turret",
            bone_map={
                "BASE_LOW": "J_Root",
                "BODY_LOW": "JointBase",
                "GUNS_LOW": "JointBarrel",
                "RADAR_LOW": "JNT_radar",
            },
        ))
        builder.build(validate_1to1=True)

        scene_p = out_dir / "MODELS/ORION/AUTOTURRETMOD/AUTO_TURRET/AUTO_TURRET.SCENE.MBIN"
        ent_p = out_dir / "MODELS/ORION/AUTOTURRETMOD/AUTO_TURRET/ENTITIES/AUTO_TURRET_PHYSICS.ENTITY.MBIN"
        objs_p = out_dir / "metadata/reality/tables/basebuildingobjectstable.mbin"
        parts_p = out_dir / "metadata/reality/tables/basebuildingpartstable.mbin"

        insp = inspect_nms_scene(scene_p, out_dir, registry=self.reg)
        self.assertTrue(insp.passed, [i.message for i in insp.issues if i.severity == "ERROR"])
        self.assertGreaterEqual(len(insp.joints), 5)

        ent_d = read_mbin(ent_p, self.reg).data
        tpls = [c["__template__"] for c in ent_d["Components"] if isinstance(c, dict)]
        self.assertIn("cGcTurretComponentData", tpls)
        self.assertIn("cGcBaseDefenceComponentData", tpls)
        self.assertIn("cGcAntagonistComponentData", tpls)
        self.assertIn("cTkAnimationComponentData", tpls)
        self.assertNotIn("cTkSketchComponentData", tpls)

        objs_d = read_mbin(objs_p, self.reg).data
        my_obj = next(o for o in objs_d["Objects"] if o["ID"] == "AUTO_TURRET")
        self.assertEqual(my_obj["LinkGridData"]["Rate"], 10)
        self.assertTrue(my_obj["BuildableOnPlanetBase"])
        self.assertFalse(my_obj["BuildableOnPlanet"])

        parts_d = read_mbin(parts_p, self.reg).data
        my_part = next(p for p in parts_d["Parts"] if p["ID"] == "_AUTO_TURRET")
        self.assertEqual(my_part["StyleModels"][0]["Inactive"]["Filename"], "")

        # Verify convert_to_nms_mod with anim_specs and bone_map on GLB
        glb = _write_mini_glb(self.tmp / "rig_sample.glb")
        conv_out = self.tmp / "conv_anim_mod"
        prev_png = self.tmp / "conv_anim_preview.png"
        res = convert_to_nms_mod(
            glb,
            "RIG_GLB",
            conv_out,
            bone_map={"BLUE_PBR": "SPIN_JNT"},
            anim_specs=[{"clip": "IDLE", "bone": "SPIN_JNT", "mode": "spin_y", "amplitude": 1.0, "frames": 30}],
            preview_out=prev_png,
        )
        self.assertTrue(res["preflight_passed"])
        self.assertTrue(prev_png.exists())
        self.assertIn("SPIN_JNT", res["bones"])

    @_SKIP_NO_PCBANKS
    def test_06_generic_custom_skeleton_and_multi_bone_animations(self) -> None:
        from toolchain.platform.anim_compiler import AnimBuilder
        from toolchain.platform.nms_previewer import evaluate_anim_pose, inspect_nms_scene

        pm = ProceduralModel("ORION_BEACON")
        pm.part("PEDESTAL", (0.3, 0.35, 0.4, 1.0)).add_box((0.0, 0.25, 0.0), (0.8, 0.5, 0.8))
        pm.part("CRYSTAL_CORE", (0.2, 0.9, 1.0, 1.0), emissive=True).add_box((0.0, 1.0, 0.0), (0.35, 0.6, 0.35))
        pm.part("ORBIT_RING", (0.95, 0.7, 0.2, 1.0)).add_box((0.0, 1.0, 0.0), (0.9, 0.08, 0.9))

        skeleton = [
            {"name": "ROOT_JNT", "parent": None, "pos": [0.0, 0.0, 0.0]},
            {"name": "CORE_JNT", "parent": "ROOT_JNT", "pos": [0.0, 1.0, 0.0]},
            {"name": "RING_JNT", "parent": "CORE_JNT", "pos": [0.0, 0.0, 0.0]},
        ]
        bone_map = {
            "PEDESTAL": "ROOT_JNT",
            "CRYSTAL_CORE": "CORE_JNT",
            "ORBIT_RING": "RING_JNT",
        }
        clip = (
            AnimBuilder("IDLE", frames=60, bones_pos={"ROOT_JNT": (0, 0, 0), "CORE_JNT": (0, 1, 0), "RING_JNT": (0, 0, 0)})
            .oscillate_pos("CORE_JNT", dy=0.15)
            .spin("RING_JNT", axis="Y", turns=1.0)
            .build()
        )

        out_dir = self.tmp / "generic_beacon_mod"
        builder = OrionModBuilder("GenericBeaconMod", out_mod_dir=out_dir, registry=self.reg)
        builder.add_buildable_model(BuildableModelSpec(
            id="ORION_BEACON",
            source=pm,
            name_pt="FAROL ORION",
            role="prop",
            skeleton=skeleton,
            bone_map=bone_map,
            anim_clips=[clip],
        ))
        builder.build(validate_1to1=True)

        scene_p = out_dir / "MODELS/ORION/GENERICBEACONMOD/ORION_BEACON/ORION_BEACON.SCENE.MBIN"
        insp = inspect_nms_scene(scene_p, out_dir, registry=self.reg)
        self.assertTrue(insp.passed, [i.message for i in insp.issues if i.severity == "ERROR"])
        self.assertEqual(len(insp.joints), 3)
        p0 = evaluate_anim_pose(insp, "IDLE", 0)
        p30 = evaluate_anim_pose(insp, "IDLE", 30)
        self.assertNotAlmostEqual(p0["RING_JNT"][1][1], p30["RING_JNT"][1][1], places=2)

    @_SKIP_NO_PCBANKS
    def test_07_real_fbx_keyframe_animation_extraction_and_multiclip_anim_types(self) -> None:
        from toolchain.platform.model_converter import convert_to_nms_mod, extract_fbx_animations
        from toolchain.platform.nms_previewer import evaluate_anim_pose, inspect_nms_scene

        # Write a real ASCII FBX 7.4 with LimbNode bone + Mesh + AnimationStack/Layer/CurveNode/Curve
        fbx_p = self.tmp / "anim_cube.fbx"
        fbx_p.write_text("""FBXHeaderExtension:  {
    FBXHeaderVersion: 1003
    FBXVersion: 7400
}
GlobalSettings:  {
    Properties70:  {
        P: "UpAxis", "int", "Integer", "",1
        P: "UpAxisSign", "int", "Integer", "",1
    }
}
Objects:  {
    Geometry: 100, "Geometry::CubeGeom", "Mesh" {
        Vertices: *24 {
            a: -0.5,0,-0.5, 0.5,0,-0.5, 0.5,1,-0.5, -0.5,1,-0.5, -0.5,0,0.5, 0.5,0,0.5, 0.5,1,0.5, -0.5,1,0.5
        }
        PolygonVertexIndex: *24 {
            a: 0,1,2,-4, 4,5,6,-8, 0,1,5,-5, 2,3,7,-7, 0,3,7,-5, 1,2,6,-6
        }
    }
    Model: 200, "Model::ARM_JNT", "LimbNode" {
        Properties70:  {
            P: "Lcl Translation", "Lcl Translation", "", "A",0,0,0
        }
    }
    Model: 201, "Model::CubeMesh", "Mesh" {
    }
    AnimationStack: 300, "AnimStack::DEPLOY", "" {
    }
    AnimationLayer: 301, "AnimLayer::BaseLayer", "" {
    }
    AnimationCurveNode: 302, "AnimationCurveNode::R", "" {
    }
    AnimationCurve: 303, "AnimationCurve::", "" {
        KeyTime: *2 {
            a: 0,46186158000
        }
        KeyValueFloat: *2 {
            a: 0,90
        }
    }
}
Connections:  {
    C: "OO",100,201
    C: "OO",201,200
    C: "OO",301,300
    C: "OO",302,301
    C: "OP",302,200, "Lcl Rotation"
    C: "OP",303,302, "d|Y"
}
""", encoding="utf-8")

        clips = extract_fbx_animations(fbx_p)
        self.assertEqual(len(clips), 1)
        self.assertEqual(clips[0].name, "DEPLOY")
        self.assertGreaterEqual(clips[0].frame_count, 30)

        out_dir = self.tmp / "fbx_anim_mod"
        res = convert_to_nms_mod(
            fbx_p,
            "FBX_ANIM_BOX",
            out_dir,
            auto_animate="auto",
        )
        self.assertTrue(res["preflight_passed"])
        scene_p = Path(res["scene"])
        insp = inspect_nms_scene(scene_p, out_dir, registry=self.reg)
        self.assertTrue(insp.passed, [i.message for i in insp.issues if i.severity == "ERROR"])
        p0 = evaluate_anim_pose(insp, "DEPLOY", 0)
        p15 = evaluate_anim_pose(insp, "DEPLOY", 15)
        self.assertNotAlmostEqual(p0["ARM_JNT"][1][1], p15["ARM_JNT"][1][1], places=2)

        # Also verify multi-clip keyframes + OneShot AnimType + Speed via anim_specs
        out_kf = self.tmp / "kf_multiclip_mod"
        res_kf = convert_to_nms_mod(
            fbx_p,
            "KF_MULTI",
            out_kf,
            anim_specs=[
                {
                    "clip": "IDLE",
                    "anim_type": "Loop",
                    "speed": 1.0,
                    "bone": "ARM_JNT",
                    "frames": 30,
                    "keyframes": [{"frame": 0, "rot_deg": [0, 0, 0]}, {"frame": 29, "rot_deg": [0, 20, 0]}],
                },
                {
                    "clip": "DEPLOY",
                    "anim_type": "OneShot",
                    "speed": 1.5,
                    "bone": "ARM_JNT",
                    "frames": 30,
                    "keyframes": [{"frame": 0, "rot_deg": [0, 0, 0]}, {"frame": 29, "rot_deg": [0, 90, 0]}],
                },
            ],
        )
        self.assertTrue(res_kf["preflight_passed"])
        ent_d = read_mbin(out_kf / "MODELS/ORION/KF_MULTI/KF_MULTI/ENTITIES/KF_MULTI_PHYSICS.ENTITY.MBIN", self.reg).data
        anim_comp = next(c for c in ent_d["Components"] if c.get("__template__") == "cTkAnimationComponentData")
        self.assertEqual(anim_comp["Idle"]["Anim"], "IDLE")
        self.assertEqual(anim_comp["Idle"]["AnimType"], "Loop")
        self.assertEqual(len(anim_comp["Anims"]), 1)
        self.assertEqual(anim_comp["Anims"][0]["Anim"], "DEPLOY")
        self.assertEqual(anim_comp["Anims"][0]["AnimType"], "OneShot")
        self.assertAlmostEqual(anim_comp["Anims"][0]["Speed"], 1.5, places=2)

    @_SKIP_NO_PCBANKS
    def test_08_post_convert_scene_editor_and_luau_integration(self) -> None:
        from toolchain.platform.nms_scene_editor import NmsSceneEditor

        # Start from an already-compiled scene (from test_03 / test_01 style)
        pm = ProceduralModel("ENGINE_PROP")
        pm.add_bone("ROOT_JNT", None, (0.0, 0.0, 0.0))
        pm.add_bone("HEAD_JNT", "ROOT_JNT", (0.0, 0.8, 0.0))
        pm.part("BODY", (0.6, 0.7, 0.8, 1.0), parent_bone="ROOT_JNT").add_box((0, 0.4, 0), (0.6, 0.8, 0.6))
        pm.part("HEAD", (0.2, 0.8, 1.0, 1.0), parent_bone="HEAD_JNT").add_box((0, 1.0, 0), (0.4, 0.4, 0.4))

        out_dir = self.tmp / "scene_editor_mod"
        builder = OrionModBuilder("SceneEditorMod", out_mod_dir=out_dir, registry=self.reg)
        builder.add_buildable_model(BuildableModelSpec(
            id="ENGINE_PROP",
            source=pm,
            name_pt="PROP ENGINE",
            auto_animate="idle",
        ))
        builder.build(validate_1to1=True)

        scene_p = out_dir / "MODELS/ORION/SCENEEDITORMOD/ENGINE_PROP/ENGINE_PROP.SCENE.MBIN"
        ed = NmsSceneEditor(scene_p, mod_root=out_dir, registry=self.reg)
        ed.add_locator("MUZZLE_CUSTOM", parent="HEAD_JNT", pos=(0.45, 0.2, 0.0), rot_deg=(0.0, 90.0, 0.0))
        ed.add_light("STATUS_LIGHT", parent="HEAD_JNT", pos=(0.0, 0.35, 0.0), color=(0.2, 0.9, 1.0))
        ed.attach_animations_from_specs([
            {
                "clip": "ALERT",
                "anim_type": "OneShot",
                "speed": 1.25,
                "bone": "HEAD_JNT",
                "frames": 45,
                "mode": "osc_yaw",
                "amplitude": 45.0,
            }
        ])
        rep = ed.save(validate=True)
        self.assertTrue(rep["preflight_passed"], rep.get("errors"))
        self.assertIn("MUZZLE_CUSTOM", rep["locators"])
        self.assertIn("STATUS_LIGHT", rep["lights"])
        self.assertTrue(any(a["name"] == "ALERT" and a["anim_type"] == "OneShot" for a in rep["animations"]))
        self.assertIn("orion.world.spawnScene", rep["luau_snippet"])
        self.assertIn("MUZZLE_CUSTOM", rep["luau_snippet"])
        self.assertIn("ALERT", rep["luau_snippet"])


if __name__ == "__main__":
    unittest.main()

