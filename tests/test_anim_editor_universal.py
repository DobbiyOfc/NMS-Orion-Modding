"""Tests for the universal Animation Editor backend (LBS skinning, rigid/static nodes, presets, retargeting, track extraction)."""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from toolchain.platform.anim_compiler import (
    AnimBuilder,
    AnimClip,
    AnimNodeTrack,
    build_anim_metadata_dict,
    extract_anim_clip_tracks,
)
from toolchain.platform.model_converter import build_anim_clips_from_specs
from toolchain.platform.nms_previewer import (
    LoadedMesh,
    LoadedNodeInfo,
    NMSSceneInspection,
    bake_scene_animation_frames,
)
from toolchain.platform.nms_scene_editor import NmsSceneEditor
from toolchain.platform.procedural_3d import BoneSpec, ProceduralModel


class TestAnimationEditorUniversal(unittest.TestCase):
    def test_bake_skinned_lbs_and_joint_frames(self) -> None:
        clip = AnimBuilder("SPIN", frames=10, bones_pos={"ROOT_JNT": (0.0, 0.0, 0.0), "ARM_JNT": (0.0, 1.0, 0.0)}).spin(
            "ARM_JNT", axis="Y", turns=1.0
        ).build()
        meta = build_anim_metadata_dict(clip)

        root_j = LoadedNodeInfo("ROOT_JNT", "JOINT", (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), None, joint_index=0)
        arm_j = LoadedNodeInfo("ARM_JNT", "JOINT", (0.0, 1.0, 0.0), (0.0, 0.0, 0.0), "ROOT_JNT", joint_index=1, local_pos=(0.0, 1.0, 0.0))

        # Identity inv_bind for ROOT_JNT; ARM_JNT inv_bind translates by (0, -1, 0)
        ident = (1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0)
        arm_inv = (1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, -1.0, 0.0, 1.0)

        mesh = LoadedMesh(
            name="SkinnedBody",
            mesh_hash=1,
            material_vpath="",
            material=None,
            parent_bone=None,
            vertices=[(1.0, 1.0, 0.0)],
            normals=[(0.0, 1.0, 0.0)],
            uvs=[(0.0, 0.0)],
            indices=[0],
            skin_indices=[(1, 0, 0, 0)],
            skin_weights=[(1.0, 0.0, 0.0, 0.0)],
        )
        insp = NMSSceneInspection(
            scene_path=Path("dummy.SCENE.MBIN"),
            mod_root=Path("."),
            meshes=[mesh],
            joints=[root_j, arm_j],
            locators=[],
            collisions=[],
            materials={},
            issues=[],
            anim_metadata={"SPIN": meta},
            joint_inv_bind={0: ident, 1: arm_inv},
            all_nodes=[root_j, arm_j],
        )

        frames, joint_frames, sampled, fps = bake_scene_animation_frames(insp, "SPIN", max_frames=10)
        self.assertEqual(fps, 30.0)
        self.assertEqual(len(frames), 10)
        self.assertEqual(len(joint_frames), 10)
        self.assertEqual(sampled, list(range(10)))
        # Vertex at (1, 1, 0) skinned to ARM_JNT should move away from X=1.0 during 360-degree Y spin
        xs = [f[0] for f in frames]
        self.assertLess(min(xs), -0.5)

    def test_bake_static_mesh_node_without_joints(self) -> None:
        clip = AnimBuilder("TURN", frames=8, bones_pos={"PROP_MESH": (0.0, 0.0, 0.0)}).spin("PROP_MESH", axis="Y", turns=1.0).build()
        meta = build_anim_metadata_dict(clip)

        mesh_node = LoadedNodeInfo("PROP_MESH", "MESH", (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), None)
        mesh = LoadedMesh(
            name="PROP_MESH",
            mesh_hash=2,
            material_vpath="",
            material=None,
            parent_bone=None,
            vertices=[(1.0, 0.0, 0.0)],
            normals=[(0.0, 1.0, 0.0)],
            uvs=[(0.0, 0.0)],
            indices=[0],
        )
        insp = NMSSceneInspection(
            scene_path=Path("static.SCENE.MBIN"),
            mod_root=Path("."),
            meshes=[mesh],
            joints=[],
            locators=[],
            collisions=[],
            materials={},
            issues=[],
            anim_metadata={"TURN": meta},
            all_nodes=[mesh_node],
        )
        frames, _, _, _ = bake_scene_animation_frames(insp, "TURN", max_frames=8)
        self.assertEqual(len(frames), 8)
        xs = [f[0] for f in frames]
        self.assertLess(min(xs), -0.5)

    def test_presets_and_recoil_modes(self) -> None:
        m = ProceduralModel("TURRET")
        m.bones.append(BoneSpec("RADAR_JNT", None, (0.0, 1.0, 0.0)))
        m.bones.append(BoneSpec("BARREL_JNT", None, (0.0, 0.5, 0.2)))
        m.bones.append(BoneSpec("ROOT_JNT", None, (0.0, 0.0, 0.0)))

        clips = build_anim_clips_from_specs(
            m,
            [
                {"clip": "IDLE", "bone": "RADAR_JNT", "mode": "radar_spin" if False else "spin_y", "amplitude": 360.0, "frames": 30},
                {"clip": "FIRE", "bone": "BARREL_JNT", "mode": "recoil_z", "amplitude": 0.25, "frames": 12},
                {"clip": "HOVER", "bone": "ROOT_JNT", "mode": "bob_y", "amplitude": 0.2, "frames": 20},
                {
                    "clip": "KEYED",
                    "bone": "ROOT_JNT",
                    "mode": "keyframes",
                    "frames": 10,
                    "keyframes": [
                        {"frame": 0, "rot_deg": [0, 0, 0], "pos": [0, 0, 0], "scale": [1, 1, 1]},
                        {"frame": 9, "rot_deg": [0, 90, 0], "pos": [0, 1, 0], "scale": [2, 2, 2]},
                    ],
                },
            ],
        )
        by_name = {c.name: c for c in clips}
        self.assertIn("IDLE", by_name)
        self.assertIn("FIRE", by_name)
        self.assertIn("HOVER", by_name)
        self.assertIn("KEYED", by_name)
        # Check recoil_z actually moved Z negatively
        fire_z = [t[2] for t in by_name["FIRE"].tracks[0].translations]
        self.assertLess(min(fire_z), 0.1)

    def test_extract_anim_clip_tracks_roundtrip(self) -> None:
        clip = AnimBuilder("DEPLOY", frames=20, bones_pos={"ARM_JNT": (0.0, 0.0, 0.0)}).keyframes(
            "ARM_JNT",
            [
                {"frame": 0, "rot_deg": [0, 0, 0]},
                {"frame": 10, "rot_deg": [0, 45, 0]},
                {"frame": 19, "rot_deg": [0, 0, 0]},
            ],
        ).build()
        meta = build_anim_metadata_dict(clip)
        tracks = extract_anim_clip_tracks(meta, max_keys=5)
        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0]["bone"], "ARM_JNT")
        self.assertGreaterEqual(len(tracks[0]["keyframes"]), 3)

    def test_fuzzy_bone_retargeting(self) -> None:
        clip = AnimClip(
            name="WALK",
            frame_count=10,
            tracks=[
                AnimNodeTrack("mixamorig:Hips"),
                AnimNodeTrack("Armature|Head_JNT"),
            ],
        )
        ed = NmsSceneEditor.__new__(NmsSceneEditor)
        mapped = ed._retarget_clip_bones(clip, ["HIPS_JNT", "Head"])
        self.assertEqual(mapped, 2)
        self.assertEqual(clip.tracks[0].node_name, "HIPS_JNT")
        self.assertEqual(clip.tracks[1].node_name, "Head")


if __name__ == "__main__":
    unittest.main()
