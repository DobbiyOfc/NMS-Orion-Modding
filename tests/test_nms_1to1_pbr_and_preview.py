"""End-to-end tests for 1:1 NMS PBR (DXT1 + ATI2), universal auto-compiler, and 1:1 binary previewer."""

from __future__ import annotations

import struct
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from toolchain.platform.anim_compiler import AnimBuilder
from toolchain.platform.nms_previewer import (
    decode_dds_file,
    evaluate_anim_pose,
    inspect_nms_scene,
    render_nms_anim_gif,
    render_nms_inspection_sheet,
)
from toolchain.platform.procedural_3d import (
    ProceduralModel,
    compile_pbr_textures_for_nms,
    compile_to_nms,
    save_image_as_ati2_dds,
    save_image_as_bc1_dds,
)
from toolchain.mbin import SchemaRegistry, read_mbin, write_mbin


class TestNMS1to1PBRAndPreview(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.reg = SchemaRegistry.load_or_extract()

    def test_dxt1_and_ati2_vanilla_header_parity_and_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            diff_p = root / "test_diff.dds"
            norm_p = root / "test_norm.dds"
            mask_p = root / "test_mask.dds"

            save_image_as_bc1_dds(Image.new("RGB", (64, 64), (210, 110, 40)), diff_p, size=64)
            save_image_as_ati2_dds(Image.new("L", (64, 64), 128), Image.new("L", (64, 64), 140), norm_p, size=64, is_normal=True)
            save_image_as_ati2_dds(Image.new("L", (64, 64), 90), Image.new("L", (64, 64), 200), mask_p, size=64, is_normal=False)

            d_dec = decode_dds_file(diff_p)
            n_dec = decode_dds_file(norm_p)
            m_dec = decode_dds_file(mask_p)

            # Exact 128-byte legacy headers (NO DX10!), full mip chains (64 -> 1 = 7 mips)
            self.assertEqual(d_dec.fourcc, "DXT1")
            self.assertIsNone(d_dec.dxgi_format)
            self.assertEqual(d_dec.mip_count, 7)
            self.assertEqual(d_dec.flags, 0xA1007)
            self.assertEqual(d_dec.caps, 0x401008)

            self.assertEqual(n_dec.fourcc, "ATI2")
            self.assertEqual(n_dec.pf_flags, 0x80000004)
            self.assertEqual(n_dec.mip_count, 7)

            self.assertEqual(m_dec.fourcc, "ATI2")
            self.assertEqual(m_dec.pf_flags, 0x4)
            self.assertEqual(m_dec.mip_count, 7)

            # Color roundtrip sanity
            r, g, b = d_dec.image.getpixel((32, 32))
            self.assertGreater(r, 180)
            self.assertLess(b, 70)

    def test_universal_pbr_pipeline_rigged_anim_and_1to1_preview_validator(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tex_dir = root / "src_textures"
            tex_dir.mkdir()
            Image.new("RGB", (64, 64), (220, 120, 35)).save(tex_dir / "hull_BaseColor.png")
            Image.new("RGB", (64, 64), (128, 128, 255)).save(tex_dir / "hull_Normal.png")
            Image.new("L", (64, 64), 100).save(tex_dir / "hull_Roughness.png")
            Image.new("L", (64, 64), 180).save(tex_dir / "hull_Metallic.png")
            Image.new("L", (64, 64), 220).save(tex_dir / "hull_AO.png")
            Image.new("RGB", (64, 64), (0, 40, 80)).save(tex_dir / "hull_Emissive.png")

            mod_root = root / "MOD"
            mdl = ProceduralModel("TEST_BOT")
            mdl.add_bone("J_Root", None, (0.0, 0.0, 0.0))
            mdl.add_bone("J_Head", "J_Root", (0.0, 1.0, 0.0))
            mdl.part("HULL_BODY", (1.0, 1.0, 1.0, 1.0), parent_bone="J_Root").add_box((0.0, 0.5, 0.0), (0.8, 1.0, 0.8))
            mdl.part("HULL_HEAD", (1.0, 1.0, 1.0, 1.0), parent_bone="J_Head").add_box((0.0, 1.25, 0.0), (0.5, 0.5, 0.5))

            submesh_tex = compile_pbr_textures_for_nms(
                mdl, mod_root, "TEXTURES/ORION/TEST_BOT", textures_dir=tex_dir, size=64
            )
            self.assertEqual(set(submesh_tex.keys()), {"HULL_BODY", "HULL_HEAD"})

            bpos = {b.name: b.pos for b in mdl.bones}
            idle = AnimBuilder("IDLE", frames=30, bones_pos=bpos).spin("J_Head", axis="Y", turns=1.0).build()
            files = compile_to_nms(
                mdl, mod_root, "MODELS/ORION/TEST_BOT", registry=self.reg, anim_clips=[idle], submesh_textures=submesh_tex
            )

            # 1. Valid compiled binaries must PASS 1:1 preflight!
            insp = inspect_nms_scene(files["scene"], mod_root, registry=self.reg)
            self.assertTrue(insp.passed, [i for i in insp.issues if i.severity == "ERROR"])
            self.assertEqual(len(insp.meshes), 2)
            self.assertEqual(len(insp.joints), 2)
            self.assertIn("IDLE", insp.anim_metadata)

            # 2. Verify real .ANIM.MBIN bone pose changes between frame 0 and frame 15 (180° Y spin)
            pose0 = evaluate_anim_pose(insp, "IDLE", 0)
            pose15 = evaluate_anim_pose(insp, "IDLE", 15)
            self.assertNotAlmostEqual(pose0["J_Head"][1][1], pose15["J_Head"][1][1], places=2)

            # 3. Render both 4-panel PNG sheet and animated GIF directly from compiled binaries
            out_png = render_nms_inspection_sheet(insp, root / "preview.png", anim_name="IDLE", anim_frame=7)
            out_gif = render_nms_anim_gif(insp, root / "preview.gif", anim_name="IDLE", num_frames=4, width=160, height=160)
            self.assertTrue(out_png.exists() and out_png.stat().st_size > 1000)
            self.assertTrue(out_gif.exists() and out_gif.stat().st_size > 500)

            # 4. Negative check: break gLightLayers on material -> preflight MUST catch it and FAIL!
            mat_path = files["mat_HULL_BODY"]
            mdoc = read_mbin(mat_path, self.reg)
            mdoc.data["Uniforms_UInt"] = []
            write_mbin(mdoc, mat_path, self.reg)
            insp_bad = inspect_nms_scene(files["scene"], mod_root, registry=self.reg)
            self.assertFalse(insp_bad.passed)
            self.assertTrue(any(i.code == "NO_LIGHT_LAYERS" for i in insp_bad.issues))


if __name__ == "__main__":
    unittest.main()

