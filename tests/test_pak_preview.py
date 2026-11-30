"""Integration tests for PCBANKS asset extraction and 3D/Animation preview export."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from toolchain.platform.pak_preview import export_pak_preview
from toolchain.ui_tokens.config import detect_nms_game_dir

NMS_DIR = detect_nms_game_dir()
PCBANKS = (NMS_DIR / "GAMEDATA" / "PCBANKS") if NMS_DIR else None


@unittest.skipIf(PCBANKS is None or not PCBANKS.exists(), "NMS PCBANKS not installed")
class TestPakPreview(unittest.TestCase):
    def test_anim_preview_auto_locates_model_and_exports_frames(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            res = export_pak_preview(
                "models/planets/biomes/common/buildings/monuments/animation/monument_open.anim.mbin",
                Path(td),
                game_dir=NMS_DIR,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["mode"], "3D")
            self.assertGreater(res["vertex_count"], 100)
            self.assertGreater(res["triangle_count"], 100)
            self.assertGreater(res["frame_count"], 1)
            mesh_json = Path(res["mesh_json_path"])
            self.assertTrue(mesh_json.exists())
            data = json.loads(mesh_json.read_text(encoding="utf-8"))
            self.assertEqual(len(data["frames"]), res["frame_count"])

    def test_mbin_preview_decompiles_to_mxml(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            res = export_pak_preview(
                "metadata/reality/tables/nms_reality_gcproducttable.mbin",
                Path(td),
                game_dir=NMS_DIR,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["mode"], "MBIN")
            mxml_path = Path(res["mxml_path"])
            self.assertTrue(mxml_path.exists())
            self.assertIn("cGcProductTable", mxml_path.read_text(encoding="utf-8")[:512])


if __name__ == "__main__":
    unittest.main(verbosity=2)
