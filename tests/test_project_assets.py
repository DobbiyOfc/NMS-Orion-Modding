"""Tests for ProjectAssetManager (Mod Workspace add -> modify -> incremental build -> loose/pak)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from toolchain.orion_pak import pack_directory
from toolchain.platform.project_assets import ProjectAssetManager


def _make_fake_game_dir(tmp_path: Path) -> Path:
    game_dir = tmp_path / "NMS"
    pcbanks = game_dir / "GAMEDATA" / "PCBANKS"
    pcbanks.mkdir(parents=True)

    staging = tmp_path / "pak_staging"
    (staging / "TEXTURES").mkdir(parents=True)
    (staging / "SHADERS").mkdir(parents=True)
    (staging / "TEXTURES" / "ICON.DDS").write_bytes(b"DDS_ORIGINAL_BYTES")
    (staging / "SHADERS" / "FLASH.GLSL").write_text("// original shader\n", encoding="utf-8")

    pack_directory(staging, pcbanks / "NMSARC.Test.pak", compress=True)
    return game_dir


class TestProjectAssets(unittest.TestCase):
    def test_candidate_vpaths_expand_geometry_and_filter(self) -> None:
        from toolchain.platform.project_assets import _candidate_vpaths

        self.assertEqual(
            _candidate_vpaths("MODELS/X/SHIP.GEOMETRY.MBIN"),
            ["models/x/ship.geometry.mbin.pc", "models/x/ship.geometry.data.mbin.pc"],
        )
        self.assertEqual(_candidate_vpaths("TEXTURES/A/B.DDS"), ["textures/a/b.dds"])
        self.assertEqual(_candidate_vpaths("just a name"), [])
        self.assertEqual(_candidate_vpaths("models/x/readme.txt"), [])

    def test_add_modify_and_incremental_build(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            game_dir = _make_fake_game_dir(tmp_path)
            proj_dir = tmp_path / "BetterJetpack"
            proj_dir.mkdir()
            (proj_dir / "orion_mod.json").write_text(
                json.dumps({"id": "better_jetpack", "name": "BetterJetpack"}), encoding="utf-8"
            )

            mgr = ProjectAssetManager(proj_dir, game_dir=game_dir)
            add_res = mgr.add_assets(["TEXTURES/ICON.DDS", "SHADERS/FLASH.GLSL"])
            self.assertTrue(add_res["ok"])
            self.assertEqual(add_res["added_count"], 2)
            self.assertTrue((proj_dir / "assets" / "source" / "textures" / "icon.dds").is_file())
            self.assertTrue((proj_dir / "assets" / "workspace" / "shaders" / "flash.glsl").is_file())

            st0 = mgr.status()
            self.assertEqual(st0["counts"]["total"], 2)
            self.assertEqual(st0["counts"]["modified"], 0)

            b0 = mgr.build(package_mode="loose")
            self.assertTrue(b0["ok"])
            self.assertEqual(b0["compiled_count"], 0)
            self.assertEqual(b0["skipped_unmodified_count"], 2)

            ws_shader = proj_dir / "assets" / "workspace" / "shaders" / "flash.glsl"
            ws_shader.write_text("// modified flash shader\n", encoding="utf-8")

            st1 = mgr.status()
            self.assertEqual(st1["counts"]["modified"], 1)

            b1 = mgr.build(package_mode="both", install=True)
            self.assertTrue(b1["ok"])
            self.assertEqual(b1["compiled_count"], 1)
            self.assertEqual(b1["compiled"], ["shaders/flash.glsl"])
            self.assertEqual(b1["skipped_unmodified_count"], 1)
            self.assertTrue((proj_dir / "dist" / "Loose" / "BetterJetpack" / "shaders" / "flash.glsl").is_file())
            self.assertFalse((proj_dir / "dist" / "Loose" / "BetterJetpack" / "textures" / "icon.dds").exists())
            self.assertTrue(Path(b1["pak_path"]).is_file())
            self.assertTrue((game_dir / "GAMEDATA" / "MODS" / "BetterJetpack" / "shaders" / "flash.glsl").is_file())


if __name__ == "__main__":
    unittest.main()
